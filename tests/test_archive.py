# SPDX-License-Identifier: MPL-2.0
"""Container support and new-output guarantees. Local fixtures are generated or supplied explicitly."""
from __future__ import annotations
import hashlib
import io
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED

from keynote_lab.archive import Deck,fresh_output,write_new,guard_name,unique
from keynote_lab.bootstrap import local_seed
from keynote_lab.read import presentation,extract_assets
from keynote_lab.verify import graph,same_repack
from keynote_lab.wire import FormatError,encode_records

class ContainerTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    def control(self):
        try:
            return local_seed((1024,768))
        except FormatError as exc:
            if 'missing' in str(exc):
                self.skipTest('requires the local Standard seed')
            raise

    def test_zip_directory_and_nested_index(self):
        SEED=self.control()
        directory=self.root/'Nested.key'
        directory.mkdir()
        stream=io.BytesIO()
        outer={}
        with ZipFile(SEED) as source,ZipFile(stream,'w',compression=ZIP_DEFLATED) as target:
            for name in source.namelist():
                if name.endswith('/'):
                    continue
                if name.startswith('Index/'):
                    target.writestr(name,source.read(name))
                else:
                    outer[name]=source.read(name)
        outer['Index.zip']=stream.getvalue()
        packed=self.root/'Pak.key'
        with ZipFile(packed,'w') as target:
            for name,data in outer.items():
                dest=directory/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(data)
                target.writestr(name,data)
        for original,form in [(directory,'package+Index.zip'),(packed,'zip+Index.zip'),(SEED,'zip+Index')]:
            with self.subTest(form=form),Deck(original) as src:
                self.assertEqual(src.container,form)
                target=self.root/(form+'.key')
                result=src.save(target,reencode=True,validate=lambda d:same_repack(src,d))
                self.assertTrue(result['validated'])
                with Deck(target) as restored:
                    self.assertEqual(restored.container,'zip+Index')
                    self.assertEqual(presentation(src)['slides'],presentation(restored)['slides'])
        directory2=self.root/'Flat.key'
        directory2.mkdir()
        with Deck(SEED) as src:
            for name in src.source:
                dst=directory2/name
                dst.parent.mkdir(exist_ok=True,parents=True)
                dst.write_bytes(src.read(name))
        with Deck(directory2) as d:
            self.assertEqual(d.container,'package+Index')
            self.assertTrue(graph(d)['validated'])

    def test_guard_archive_names(self):
        for name in ('','../../s','/tmp/data','Index/./B','a//b','abc\\def','a:b','a\0b'):
            with self.assertRaises(FormatError):guard_name(name)
        for names in [['Data/example','data/Example'],['Data/é','Data/e\u0301']]:
            with self.assertRaises(FormatError):unique(names)
        for i,bad in enumerate(['../../../oops','/etc/test','Data\\test']):
            target=self.root/f'unsafe{i}.key'
            with ZipFile(target,'w') as z:z.writestr(bad,b'')
            with self.assertRaises(FormatError):Deck(target)
        self.assertFalse((self.root/'oops').exists())

    def test_ambiguous_and_linked_members(self):
        target=self.root/'bad.key'
        link=ZipInfo('Index/Document.iwa')
        link.create_system=3
        link.external_attr=(stat.S_IFLNK|0o777)<<16
        with ZipFile(target,'w') as z:z.writestr(link,b'file')
        with self.assertRaisesRegex(FormatError,'linked'):Deck(target)
        with ZipFile(target,'w') as z:
            z.writestr('Index/Document.iwa',b'')
            z.writestr('Index.zip',b'')
        with self.assertRaisesRegex(FormatError,'ambiguous'):Deck(target)
        with ZipFile(target,'w') as z:
            z.writestr('Index/Document.iwa',b'')
            z.writestr('index/document.iwa',b'')
        with self.assertRaisesRegex(FormatError,'duplicate'):Deck(target)
        linked=self.root/'link.key'
        linked.symlink_to(target)
        with self.assertRaises(FormatError):Deck(linked)
        package=self.root/'badpackage.key'
        package.mkdir()
        (package/'file').symlink_to(target)
        with self.assertRaisesRegex(FormatError,'symlink'):Deck(package)

    def test_encrypted_member_rejected(self):
        dest=self.root/'protected.key'
        with ZipFile(dest,'w') as z:z.writestr('Index/Document.iwa',b'')
        buf=bytearray(dest.read_bytes())
        for sig,offset in [(b'PK\x03\x04',6),(b'PK\x01\x02',8)]:
            buf[buf.index(sig)+offset]|=1
        dest.write_bytes(buf)
        with self.assertRaisesRegex(FormatError,'encrypted'):Deck(dest)

    def test_no_overwrite_even_if_target_appears_while_staging(self):
        target=self.root/'kept.key'
        with self.assertRaises(FileExistsError):
            with fresh_output(target) as temp:
                temp.write_bytes(b'staged')
                target.write_bytes(b'important')
        self.assertEqual(target.read_bytes(),b'important')
        with self.assertRaises(FileExistsError):write_new(target,b'a')
        link=self.root/'dangling.key'
        link.symlink_to(self.root/'unknown')
        with self.assertRaises(FileExistsError):write_new(link,b'x')
        self.assertFalse((self.root/'unknown').exists())
        package=self.root/'package.key'/'Data'
        package.mkdir(parents=True)
        with self.assertRaises(FormatError):write_new(package/'anything',b'X')
        with self.assertRaises(FormatError):extract_assets(None,{},package/'new')
        with self.assertRaises(RuntimeError):
            with fresh_output(self.root/'unfinished') as temp:
                temp.write_bytes(b'draft')
                raise RuntimeError("abort")
        self.assertFalse((self.root/'unfinished').exists())
        self.assertEqual(list(self.root.glob('.keynote-lab-*')),[])

    def test_no_output_on_invalid_record_or_failed_postcheck(self):
        SEED=self.control()
        with Deck(SEED) as source:
            dest=self.root/'broken.key'
            with self.assertRaises(FormatError):source.save(dest,{'Index/Document.iwa':b'\0\1'})
            self.assertFalse(dest.exists())
            def reject(d):
                raise FormatError('failed content check')
            with self.assertRaisesRegex(FormatError,'content check'):source.save(dest,validate=reject)
            self.assertFalse(dest.exists())
            with self.assertRaises(FormatError):source.save(self.root/'renamed.pdf')
            with self.assertRaises(FileExistsError):source.save(SEED)
            obj=source.objects[next(iter(source.nodes()))[0]]
            bad=obj.changed(obj.body,info=obj.infos[0].replace(5,[b'\x01\xff\xff\xff\xff\x01']))
            member=source.location[obj.oid]
            body=encode_records(bad if r.oid==obj.oid else r for r in source.components[member])
            with self.assertRaisesRegex(FormatError,'dangling'):source.save(dest,{member:body},validate=graph)
            self.assertFalse(dest.exists())
