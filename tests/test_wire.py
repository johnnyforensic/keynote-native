# SPDX-License-Identifier: MPL-2.0
"""Independent hand-assembled wire cases, malformed inputs and safe text rewriting."""
import random
import struct
import unittest
from keynote_lab.wire import (FormatError, Message, Record, field, ref, scalar, readvar,
                              uvar, unpacked, inflate, inflate_raw, literal_block, frame,
                              records, encode_records)
from keynote_lab.write import starts, text_units, plain_text, text_body

class WireTests(unittest.TestCase):
    def test_varints(self):
        for n in [0,1,127,128,150,255,16384,2**32,2**63,2**64-1]:
            enc=uvar(n)
            self.assertEqual(readvar(b'x'+enc+b'y',1),(n,1+len(enc)))
        self.assertEqual(uvar(150),b'\x96\x01')
        self.assertEqual(list(unpacked(b'\x01\x96\x01')),[1,150])
        self.assertEqual(list(unpacked(20)),[20])
        for n in [-1,2**64,None]:
            with self.assertRaises(FormatError):uvar(n)
        for raw in [b'',b'\x80',b'\xff'*10,b'\xff'*9+b'\x02']:
            with self.assertRaises(FormatError):readvar(raw)

    def test_arbitrary_unknown_fields_preserved(self):
        opaque=field(8484,b'\x00\xfe\x80')+field(8,4.25,5)+field(17,-0.5,1)
        raw=b'\x08\x81\x00'+field(2,'text')+opaque+field(2,'last')
        m=Message(raw)
        self.assertEqual(bytes(m),raw)
        self.assertEqual(m.get(1),1)
        self.assertEqual(m.string(2),'last')
        self.assertEqual(scalar(m.get(8)),4.25)
        self.assertEqual(scalar(m.get(17)),-.5)
        changed=m.replace(2,['a','b','c'])
        self.assertEqual(bytes(changed),b'\x08\x81\x00'+field(2,'a')+opaque+field(2,'b')+field(2,'c'))
        self.assertEqual(bytes(changed.replace(2,[])),b'\x08\x81\x00'+opaque)
        with self.assertRaises(FormatError):m.put(2,'one')

    def test_reference_paths(self):
        m=Message().within((40,7),lambda n:n.put(3,ref(123)))
        self.assertEqual(m.sub(40,7).rid(3),123)
        self.assertEqual(m.sub(40,7).refs(3),[123])
        self.assertEqual(m.sub(100,100).fields,[])
        with self.assertRaises(FormatError):field(0,3)
        with self.assertRaises(FormatError):field(4,b'ab',1)
        for bad in (b'\0',b'\x0b',b'\x0c',b'\x0a\x04abc',b'\x09',b'\x15\x02'):
            with self.assertRaises(FormatError):Message(bad)

    def test_snappy_literal_and_frames(self):
        rng=random.Random(1729)
        for n in (0,1,2,59,60,61,255,256,257,32767,32768,32769,65536,65537,180011):
            raw=rng.randbytes(n)
            self.assertEqual(inflate_raw(literal_block(raw)),raw)
            self.assertEqual(inflate(frame(raw)),raw)
        self.assertEqual(frame(b'abc'),b'\x00\x05\x00\x00\x03\x08abc')

    def test_all_copy_widths_and_overlap(self):
        # Start with 'ab'. Copy five bytes at distance two, crossing the copy start.
        for tag,width in [(5,1),(18,2),(19,4)]:
            raw=b'\x07\x04ab'+bytes([tag])+int(2).to_bytes(width,'little')
            self.assertEqual(inflate_raw(raw),b'abababa')
        head=bytes(range(256))+b'!'
        unit=literal_block(head)
        _,pos=readvar(unit)
        self.assertEqual(inflate_raw(uvar(261)+unit[pos:]+b'\x21\x01'),head+head[:4])

    def test_corrupt_blocks_and_limits(self):
        for b in [b'',b'\x01',b'\x02\0a',b'\x04\x01\x00',b'\x01\x02\x02\0',
                  b'\x01\xfc\0\0', b'\x00\0x',b'\x02\0x\x02\0\0']:
            with self.assertRaises(FormatError):inflate_raw(b)
        for b in (b'\x01\0\0\0',b'\0\0',frame(b'hello')[:-1]):
            with self.assertRaises(FormatError):inflate(b)
        with self.assertRaises(FormatError):inflate(frame(b'foo')+frame(b'bar'),5)
        with self.assertRaises(FormatError):inflate_raw(uvar(9*1024**2))

    def test_envelopes_with_multiple_messages(self):
        info=field(1,2001)+field(3,2)+field(5,b'\x01\x02')
        h=Message(ref(9)+field(2,info)+field(2,field(1,1000)+field(3,3))+field(196,1))
        r=Record(h,(b'\x08\x02',b'abc'))
        parsed=list(records(inflate(encode_records([r,r]))))
        self.assertEqual([x.encode() for x in parsed],[r.encode()]*2)
        self.assertEqual(parsed[0].infos[0].packed(5),[1,2])
        self.assertEqual(parsed[0].payloads,r.payloads)
        with self.assertRaises(FormatError):r.changed(Message())
        with self.assertRaises(FormatError):list(records(r.encode()[:-1]))
        with self.assertRaises(FormatError):list(records(b'\x02\x08\x01'))
        with self.assertRaises(FormatError):list(records(b'\x02\x12\x00'))

    def test_changed_payload_length(self):
        r=Record(Message(ref(5)+field(2,field(1,5)+field(3,0))), (b'',))
        updated=r.changed(Message(field(3,'a'*320)),oid=128)
        new=next(records(updated.encode()))
        self.assertEqual(new.oid,128)
        self.assertEqual(new.body.string(3),'a'*320)
        self.assertEqual(new.infos[0].get(3),len(new.payloads[0]))

class TextTests(unittest.TestCase):
    def test_utf16_indices(self):
        t='🌊A\n北岸\n\ncafé\n'
        self.assertEqual(starts(t),[0,4,7,8,13])
        self.assertEqual(text_units('🌊'),2)
        base=Message(field(3,'test')+field(5,field(1,ref(0)+field(2,ref(11)))))
        m=text_body(base,t)
        self.assertEqual(m.string(3),t)
        self.assertEqual([Message(x).get(1)for x in m.sub(5).all(1)],starts(t))
        self.assertEqual(Message(m.sub(5).all(1)[0]).rid(2),11)
        self.assertEqual(text_body(m,'').all(3),[])

    def test_reject_non_plain_storage(self):
        for value in ['\ufffc','\u2028','\u2029','a\rb','\0','\ud800','x'*100001,None,1]:
            with self.assertRaises(FormatError):plain_text(value)
        for body in [field(3,'\ufffc'),field(3,'A')+field(3,'B'),field(11,ref(4)),
                     field(400,7),field(8,field(1,ref(0))+field(1,ref(4))),
                     field(5,field(1,ref(1))),field(4,1),
                     field(3,'A\nB')+field(5,field(1,ref(0))+field(1,ref(2)+field(2,ref(7))))]:
            with self.assertRaises(FormatError):text_body(Message(body),'value')
