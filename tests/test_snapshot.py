# SPDX-License-Identifier: MPL-2.0
"""Copy only explicitly supplied files and packages and detect post-capture changes."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from keynote_lab.snapshot import duplicate,fingerprint,snapshot
from keynote_lab.wire import FormatError
ROOT=Path(__file__).resolve().parents[1]

class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.capture=self.root/'Intake'
        self.file=self.root/'Untouched original.key'
        self.file.write_bytes(b'byte-preserving capture example\n')
        self.pkg=self.root/'Folder.key'
        self.pkg.mkdir()
        for folder in ('Data','empty'):
            (self.pkg/folder).mkdir()
        (self.pkg/'Data/illustration.png').write_bytes(b'example binary payload\x00')
        (self.pkg/'Index.zip').write_bytes(self.file.read_bytes())
        (self.pkg/'.marker').write_bytes(b'hello')

    def test_explicit_cli_and_no_public_digest_or_path(self):
        before=self.file.read_bytes()
        checksum=hashlib.sha256(before).hexdigest()
        for args in ([],['--verify']):
            proc=subprocess.run([sys.executable,'-m','keynote_lab','snapshot',self.file,self.capture,*args],
                                cwd=ROOT,capture_output=True,text=True)
            self.assertEqual(proc.returncode,0,proc.stderr)
            response=json.loads(proc.stdout)
            self.assertEqual(response['created'],not args)
            self.assertTrue(response['sha256_matches'])
            self.assertNotIn(checksum,proc.stdout)
            self.assertNotIn(str(self.root),proc.stdout)
            self.assertNotIn(self.file.name,proc.stdout)
        self.assertEqual(before,(self.capture/'source.key').read_bytes())
        self.assertEqual(before,self.file.read_bytes())
        report=json.loads((self.capture/'manifest.json').read_text())
        self.assertEqual(report['original']['sha256'],checksum)
        self.assertEqual(report['original'],report['snapshot'])
        self.assertFalse(self.file.samefile(self.capture/'source.key'))
        for p in [self.capture,*self.capture.iterdir()]:
            self.assertEqual(stat.S_IMODE(p.stat().st_mode)&0o077,0)

    def test_package_including_empty_directory_and_hidden_file(self):
        result=snapshot(self.pkg,self.capture)
        self.assertEqual(result['package_entries'],5)
        stored=self.capture/'source.key'
        self.assertTrue((stored/'empty').is_dir())
        self.assertEqual((stored/'.marker').read_bytes(),b'hello')
        report=json.loads((self.capture/'manifest.json').read_text())
        self.assertEqual(report['original'],fingerprint(stored))
        expected=hashlib.sha256(json.dumps(report['original']['entries'],ensure_ascii=False,
                                            sort_keys=True,separators=(',',':')).encode()).hexdigest()
        self.assertEqual(report['snapshot']['sha256'],expected)
        self.assertTrue(snapshot(self.pkg,self.capture,verify=True)['verified'])
        (stored/'Data/illustration.png').write_bytes(b'not the original')
        with self.assertRaises(FormatError):
            snapshot(self.pkg,self.capture,verify=True)

    def test_rejects_links_reuse_and_nested_outputs(self):
        with self.assertRaises(FormatError):
            snapshot(self.file,self.pkg/'unexpected')
        existing=self.root/'unrelated'
        existing.mkdir()
        with self.assertRaises(FormatError):
            snapshot(self.file,existing)
        self.assertEqual(list(existing.iterdir()),[])
        (self.pkg/'Data/link').symlink_to(self.file)
        with self.assertRaises(FormatError):
            snapshot(self.pkg,self.capture)
        linked=self.root/'alias.key'
        linked.symlink_to(self.file)
        with self.assertRaises(FormatError):
            snapshot(linked,self.capture)
        self.capture.symlink_to(self.root/'missing')
        with self.assertRaises(FormatError):
            snapshot(self.file,self.capture)
        self.assertTrue(self.capture.is_symlink())

    def test_detects_source_and_manifest_changes(self):
        snapshot(self.file,self.capture)
        previous=self.file.read_bytes()
        self.file.write_bytes(b'updated locally')
        with self.assertRaises(FormatError):
            snapshot(self.file,self.capture,verify=True)
        self.file.write_bytes(previous)
        (self.capture/'manifest.json').write_text('{"source":"../../unrelated"}')
        with self.assertRaises(FormatError):
            snapshot(self.file,self.capture,verify=True)
        self.assertEqual((self.capture/'source.key').read_bytes(),previous)

    def test_source_that_changes_during_copy_is_never_published(self):
        def concurrent(source,destination,original):
            duplicate(source,destination,original)
            source.write_bytes(b'changed by the test')
        with patch('keynote_lab.snapshot.duplicate',concurrent),self.assertRaises(FormatError):
            snapshot(self.file,self.capture)
        self.assertFalse(self.capture.exists())
        self.assertFalse(list(self.root.glob('.keynote-copy-*')))
