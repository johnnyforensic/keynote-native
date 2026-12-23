# SPDX-License-Identifier: MPL-2.0
"""Controls are local. The absence of controls must never trigger a download."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from keynote_lab.__main__ import load
from keynote_lab.bootstrap import bootstrap, home, local_seed, open_seed, slot, status
from keynote_lab.create import create
from keynote_lab.table_writer import SETUP, validate_grid
from keynote_lab.wire import FormatError
from tools.demo import ROOT,build,load as recipe

class Isolated(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work=Path(tmp.name).resolve()
        env=patch.dict(os.environ,KEYNOTE_NATIVE_HOME=str(self.work/'seed folder'))
        env.start()
        self.addCleanup(env.stop)

    def test_missing(self):
        self.assertEqual(set(status().values()),{'missing'})
        dest=self.work/'Missing.key'
        with self.assertRaisesRegex(FormatError,'bootstrap'):
            create(recipe('one-slide'),dest)
        self.assertFalse(dest.exists())
        with self.assertRaisesRegex(FormatError,'bootstrap'):
            build(self.work/'out',['hd','4x3'])
        self.assertFalse((self.work/'out').exists())
        self.assertFalse(home().exists())

    def test_local_only(self):
        for bad in ['relative',str(ROOT/'examples'),str(self.work/'Other.key/data')]:
            with patch.dict(os.environ,KEYNOTE_NATIVE_HOME=bad):
                with self.assertRaises(FormatError):
                    home()
        with self.assertRaises(FormatError):
            slot([1400,900])
        with self.assertRaises(FormatError):
            bootstrap(self.work/'a folder.key')
        stub=self.work/'empty.key'
        with ZipFile(stub,'w') as z:
            z.writestr('not-a-document',b'wrong type')
        with self.assertRaises(FormatError):
            bootstrap(stub)
        self.assertFalse(home().exists())

    def test_seed_links_and_duplicates(self):
        folder=slot([1920,1080])
        folder.mkdir(parents=True)
        f=folder/('a'*64+'.key')
        f.symlink_to(self.work/'missing')
        with self.assertRaises(FormatError):
            local_seed([1920,1080])
        (folder/('b'*64+'.key')).write_bytes(b'')
        with self.assertRaises(FormatError):
            status()

    def test_invalid_json(self):
        path=self.work/'check.json'
        for content in ('{"a":1,"a":2}','{"k":NaN}','{"i":Infinity}'):
            path.write_text(content)
            with self.assertRaises(FormatError):
                load(path)

    def test_grid_instructions_match(self):
        text=(ROOT/'examples/setup.tsv').read_text().splitlines()
        self.assertEqual(text,['\t'.join(str(v).upper() if type(v) is bool else v for v in row) for row in SETUP])
        for variant in ['4x3','hd']:
            rows=recipe('table-'+variant)['slides'][0]['objects'][-1]['rows']
            validate_grid(rows)
            for bad in [rows[:-1],rows+[rows[1]],[[]]+rows[1:],[rows[0],[None]*4,*rows[2:]]]:
                with self.assertRaises(FormatError):
                    validate_grid(bad)

class LocalControls(unittest.TestCase):
    def test_pin_and_reject_nonempty(self):
        size=(1024,768)
        if not slot(size).is_dir():
            self.skipTest('register the Standard setup to test exact byte pinning')
        original=local_seed(size)
        with TemporaryDirectory() as td, patch.dict(os.environ,KEYNOTE_NATIVE_HOME=str(Path(td)/'cache')):
            self.assertTrue(bootstrap(original)['created'])
            self.assertFalse(bootstrap(original)['created'])
            derivative=Path(td)/'created.key'
            create(recipe('one-slide'),derivative)
            with self.assertRaises(FormatError):
                bootstrap(derivative)
            # Corrupt only our own throwaway cache. The caller's seed stays closed.
            with local_seed(size).open('ab') as f:
                f.write(b'changed')
            with self.assertRaisesRegex(FormatError,'checksum'):
                with open_seed(size):
                    pass
