# SPDX-License-Identifier: MPL-2.0
"""Exercise the portable install outside all real skill roots."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
import json
import install

class InstallTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.work=Path(td.name).resolve()
        self.root=self.work/'root with spaces'
        self.dest=self.root/install.NAME

    def test_roundtrip(self):
        run=install.run
        run('install',self.root)
        self.assertEqual(run('verify',self.root)['files'],len(install.FILES))
        env=dict(os.environ,KEYNOTE_NATIVE_HOME=str(self.work/'empty'))
        env.pop('PYTHONPATH',None)
        p=subprocess.run([sys.executable,'-E','-s','-B','-m','keynote_lab','status'],
                         env=env,cwd=self.dest,capture_output=True,check=True,text=True)
        self.assertEqual(set(json.loads(p.stdout).values()),{'missing'})
        with self.assertRaises(ValueError):
            run('install',self.root)
        wrong=self.dest/'mine.txt'
        wrong.write_text('preserve this')
        with self.assertRaises(ValueError):
            run('uninstall',self.root,self.root/'archive')
        archive=self.work/'Retired'
        run('uninstall',self.root,archive)
        self.assertFalse(self.dest.exists())
        self.assertEqual((archive/install.NAME/'mine.txt').read_text(),'preserve this')

    def test_protect_unmanaged(self):
        self.dest.mkdir(parents=True)
        marker=self.dest/'SKILL.md'
        marker.write_text('existing')
        for action in ('install','uninstall','verify'):
            with self.assertRaises(ValueError):
                install.run(action,self.root,self.work/'Archive')
        self.assertEqual(marker.read_text(),'existing')

    def test_disallow_link_and_changed_code(self):
        link=self.work/'other'
        self.root.mkdir()
        link.symlink_to(self.root)
        with self.assertRaises(ValueError):
            install.run('install',link)
        install.run('install',self.root)
        changed=self.dest/'keynote_lab/read.py'
        changed.write_text('changed')
        with self.assertRaises(ValueError):
            install.run('verify',self.root)
        with self.assertRaises(ValueError):
            install.run('uninstall',self.root,self.work/'kept')
        self.assertEqual(changed.read_text(),'changed')
