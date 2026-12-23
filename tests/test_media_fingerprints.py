# SPDX-License-Identifier: MPL-2.0
"""Synthetic coverage for duplicate native data IDs, never ships Apple theme bytes."""
from collections import Counter
from hashlib import sha1
import struct
import tempfile
from pathlib import Path
import unittest
import zlib

from keynote_lab.archive import Deck
from keynote_lab.bootstrap import open_seed,slot
from keynote_lab.create import Composer, create
from keynote_lab.read import presentation
from keynote_lab.verify import graph
from keynote_lab.wire import FormatError, Message

def image():
    # Deterministic 8x8 RGB image composed solely for this regression.
    def chunk(name,data):
        return struct.pack('>I',len(data))+name+data+struct.pack('>I',zlib.crc32(name+data))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',8,8,8,2,0,0,0))+
            chunk(b'IDAT',zlib.compress((b'\x00'+b'\xEF\x95\x6F'*8)*8))+chunk(b'IEND',b''))

def fingerprints(doc):
    return Counter(m.get(2) for m in map(Message,doc.body(2,11006).all(4)) if m.get(2))

class FingerprintTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.folder=Path(td.name)
        self.a=self.folder/'a.png';self.b=self.folder/'b.png'
        self.a.write_bytes(image());self.b.write_bytes(image())

    def duplicate_aliases(self,canvas):
        if not slot(canvas).is_dir():self.skipTest('local base control required')
        out=self.folder/'same.key'
        spec={'size':list(canvas),'slides':[
            {'background':{'asset':'first'},'objects':[
                {'type':'image','asset':'second','box':[40,40,160,160]},
                {'type':'image','asset':'first','box':[240,40,160,160]}]},
            {'objects':[{'type':'image','asset':'third','box':[40,40,160,160]}]}]}
        create(spec,out,{'first':self.a,'second':self.b,'third':self.b})
        with Deck(out) as d:
            m=presentation(d,hash_media=True)
            first,second=m['slides']
            ids=[first['background']['assets']['image']['id']]+[
                o['assets']['image']['id'] for p in (first,second) for o in p['objects']]
            self.assertEqual(len(ids),4)
            self.assertEqual(len(set(ids)),1)
            self.assertEqual(fingerprints(d)[sha1(image(),usedforsecurity=False).digest()],1)
            self.assertTrue(graph(d)['validated'])
            record=d.objects[2]; meta=record.body
            entry=next(m for m in map(Message,meta.all(4)) if m.get(2)==sha1(image(),usedforsecurity=False).digest())
            new_id=max(m.get(1) for m in map(Message,meta.all(4)))+1
            d.objects[2]=record.changed(meta.replace(4,meta.all(4)+[entry.put(1,new_id)]))
            with self.assertRaisesRegex(FormatError,'duplicate media content fingerprint'):
                graph(d)

    def test_aliases_standard(self): self.duplicate_aliases((1024,768))
    def test_aliases_wide(self): self.duplicate_aliases((1920,1080))

    def test_incompatible_roles(self):
        if not slot((1920,1080)).is_dir():self.skipTest('local Wide control required')
        with open_seed((1920,1080)) as value:
            d,b=value
            composer=Composer(d,(1920,1080),{'a':self.a,'b':self.b},b)
            composer.resource('a','image')
            with self.assertRaisesRegex(FormatError,'incompatible roles'):
                composer.resource('b','poster')
