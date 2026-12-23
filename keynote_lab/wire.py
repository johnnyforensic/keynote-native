# SPDX-License-Identifier: MPL-2.0
"""Small, strict Protobuf wire reader and IWA codec, independent of generated schemas.

Records keep every original field (including unknown extensions), order and raw bytes.
Only paths explicitly replaced by a caller are re-encoded. No network or dependencies.
"""
from __future__ import annotations
from dataclasses import dataclass
from struct import pack, unpack
from typing import Iterable

MAX_STREAM = 128 * 1024 * 1024
MAX_BLOCK = 8 * 1024 * 1024

class FormatError(ValueError):
    pass

def uvar(n: int) -> bytes:
    if not isinstance(n, int) or n < 0 or n >= 1 << 64:
        raise FormatError("expected uint64")
    out = bytearray()
    while n >= 128:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)
    return bytes(out)

def readvar(data: bytes, pos=0):
    n = 0
    for shift in range(0, 70, 7):
        if pos >= len(data):
            raise FormatError("truncated varint")
        x = data[pos]
        pos += 1
        if shift == 63 and x > 1:
            raise FormatError("uint64 overflow")
        n |= (x & 127) << shift
        if x < 128:
            return n, pos
    raise FormatError("invalid varint")

def unpacked(data):
    if isinstance(data, int):
        yield data
        return
    pos = 0
    while pos < len(data):
        item, pos = readvar(data, pos)
        yield item

def take(data, pos, size):
    if size < 0 or pos < 0 or pos + size > len(data):
        raise FormatError("truncated field")
    return data[pos:pos + size], pos + size

def field(num, value, wire=None):
    if not 0 < num < (1 << 29):
        raise FormatError("bad protobuf field number")
    if isinstance(value, str):
        value = value.encode("utf-8")
    if isinstance(value, Message):
        value = bytes(value)
    if wire is None:
        wire = 0 if isinstance(value, int) else 2
    key = uvar(num << 3 | wire)
    if wire == 0:
        return key + uvar(value)
    if wire == 2:
        return key + uvar(len(value)) + value
    if wire in (1, 5):
        size = 8 if wire == 1 else 4
        if isinstance(value, (int, float)):
            value = pack("<d" if size == 8 else "<f", value)
        if len(value) != size:
            raise FormatError("wrong fixed width")
        return key + value
    raise FormatError(f"unsupported wire {wire}")

def ref(identifier):
    return field(1, identifier)

def scalar(data):
    if data is None:
        return None
    if isinstance(data, int):
        return data
    if len(data) not in (4,8):
        raise FormatError("expected float")
    return unpack("<f" if len(data) == 4 else "<d", data)[0]

@dataclass(frozen=True, slots=True)
class Field:
    n: int
    wire: int
    value: int | bytes
    raw: bytes

class Message:
    __slots__ = ("raw","fields")
    def __init__(self, data=b""):
        if not isinstance(data,bytes):
            raise FormatError("expected message bytes")
        self.raw = data
        self.fields = []
        pos = 0
        while pos < len(data):
            start = pos
            key, pos = readvar(data,pos)
            n, wire = key >> 3, key & 7
            if not 0 < n < (1<<29):
                raise FormatError("invalid field number")
            if wire == 0:
                val, pos = readvar(data, pos)
            elif wire in (1,5):
                val, pos = take(data,pos,8 if wire == 1 else 4)
            elif wire == 2:
                size, pos = readvar(data,pos)
                val, pos = take(data,pos,size)
            else:
                raise FormatError(f"unsupported protobuf wire {wire}")
            self.fields.append(Field(n, wire, val, data[start:pos]))
            if len(self.fields) > 500000:
                raise FormatError("field limit exceeded")
    def __bytes__(self):
        return self.raw
    def all(self,n):
        return [x.value for x in self.fields if x.n == n]
    def get(self,n,default=None):
        return next((x.value for x in reversed(self.fields) if x.n == n),default)
    def sub(self,*path):
        m = self
        for n in path:
            m = Message(m.get(n,b""))
        return m
    def string(self,n,default=None):
        data = self.get(n)
        return data.decode("utf-8") if isinstance(data,bytes) else default
    def refs(self,n):
        return [Message(x).get(1) for x in self.all(n)]
    def rid(self,n):
        return self.sub(n).get(1)
    def packed(self,n):
        return [v for data in self.all(n) for v in unpacked(data)]
    def replace(self,n,values:Iterable,wire=None):
        """Replace a repeated field, leaving other raw fields byte-exact."""
        values = list(values)
        result = bytearray()
        i = 0
        last = max((j for j,f in enumerate(self.fields) if f.n == n), default=-1)
        for j, f in enumerate(self.fields):
            if f.n != n:
                result.extend(f.raw)
            elif i < len(values):
                result.extend(field(n,values[i],f.wire if wire is None else wire))
                i += 1
            if j == last:
                for v in values[i:]:
                    result.extend(field(n, v, f.wire if wire is None else wire))
                i = len(values)
        for v in values[i:]:
            result.extend(field(n,v,wire))
        return Message(bytes(result))
    def put(self,n,value,wire=None):
        if len(self.all(n))>1:
            raise FormatError(f"ambiguous repeated field {n}")
        return self.replace(n,[value],wire)
    def within(self,path,fn):
        if not path:
            return fn(self)
        n, *rest = path
        return self.put(n,self.sub(n).within(rest,fn))

def inflate_raw(data, limit=MAX_BLOCK):
    """Decode one raw Snappy block, including overlapping short backreferences."""
    size, pos = readvar(data)
    if size > min(MAX_BLOCK,limit):
        raise FormatError("Snappy output limit exceeded")
    result = bytearray()
    while pos < len(data):
        tag = data[pos]
        pos += 1
        kind = tag & 3
        if kind == 0:
            n = tag >> 2
            if n >= 60:
                code, pos = take(data,pos,n - 59)
                n = int.from_bytes(code, "little")
            n += 1
            if n > size - len(result):
                raise FormatError("too many literal bytes")
            literal, pos = take(data,pos,n)
            result.extend(literal)
        else:
            code, pos = take(data, pos, 1 << (kind-1))
            offset = int.from_bytes(code, "little")
            if kind == 1:
                offset |= (tag & 224) << 3
                n = 4 + ((tag>>2) & 7)
            else:
                n = 1 + (tag>>2)
            if not 0 < offset <= len(result) or n > size - len(result):
                raise FormatError("invalid Snappy copy")
            start = len(result)-offset
            segment = result[start:start+min(n, offset)]
            result.extend((segment*((n+offset-1)//offset))[:n])
    if size != len(result):
        raise FormatError("wrong Snappy uncompressed length")
    return bytes(result)

def inflate(data,limit=MAX_STREAM):
    pos = 0
    out = bytearray()
    while pos < len(data):
        header,pos = take(data,pos,4)
        if header[0]!=0:
            raise FormatError("unexpected IWA chunk tag, possibly encrypted")
        size = int.from_bytes(header[1:],"little")
        chunk,pos = take(data,pos,size)
        out.extend(inflate_raw(chunk,limit-len(out)))
    return bytes(out)

def literal_block(data):
    """A legal literal-only Snappy block. No compressor dependency."""
    n = len(data)
    if not n:
        return b"\x00"
    if n <= 60:
        code = bytes([(n-1)<<2])
    else:
        width = ((n-1).bit_length()+7)//8
        code = bytes([(59+width)<<2])+(n-1).to_bytes(width,"little")
    return uvar(n)+code+data

def frame(data):
    result = bytearray()
    for i in range(0,len(data),32768):
        block = literal_block(data[i:i+32768])
        result.extend(b"\0"+len(block).to_bytes(3,"little")+block)
    return bytes(result)

@dataclass(frozen=True, slots=True)
class Record:
    header: Message
    payloads: tuple[bytes, ...]
    @property
    def oid(self):
        return self.header.get(1)
    @property
    def infos(self):
        return [Message(x) for x in self.header.all(2)]
    @property
    def kind(self):
        return self.infos[0].get(1)
    @property
    def body(self):
        return Message(self.payloads[0])
    def changed(self,body,oid=None,info=None):
        if len(self.payloads)!=1:
            raise FormatError("multiple payloads are read-only")
        raw = bytes(body)
        info = self.infos[0] if info is None else info
        header = self.header.put(2,info.put(3,len(raw)))
        if oid is not None:
            header = header.put(1,oid)
        return Record(header,(raw,))
    def encode(self):
        header = bytes(self.header)
        return uvar(len(header))+header+b"".join(self.payloads)

def records(data):
    """Read concatenated ArchiveInfo and payloads from an inflated stream."""
    pos = 0
    while pos < len(data):
        size,pos = readvar(data,pos)
        raw,pos = take(data,pos,size)
        header = Message(raw)
        payloads = []
        for entry in header.all(2):
            info = Message(entry)
            if not isinstance(info.get(1),int) or not isinstance(info.get(3),int):
                raise FormatError("invalid MessageInfo")
            payload,pos = take(data,pos,info.get(3))
            payloads.append(payload)
        if not payloads:
            raise FormatError("missing MessageInfo")
        yield Record(header,tuple(payloads))

def encode_records(items):
    return frame(b"".join(r.encode() for r in items))
