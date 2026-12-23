# SPDX-License-Identifier: MPL-2.0
"""Read .key ZIPs and packages without extraction. All output must be new."""
from __future__ import annotations
from collections import Counter
from contextlib import contextmanager, ExitStack
import hashlib
import io
import os
from pathlib import Path
import stat
import tempfile
import sys
import unicodedata
from zipfile import ZipFile, ZipInfo, ZIP_STORED
from .wire import FormatError, Message, inflate, records, encode_records

MAX_MEMBERS = 30000
MAX_MEMBER = 256 * 1024 * 1024
MAX_PACKAGE = 1024 * 1024 * 1024
MAX_INDEX = 256 * 1024 * 1024

def guard_name(name):
    bits = name.rstrip('/').split('/')
    if (not name or any(v in ('','..','.') for v in bits)
            or '\\' in name or ':' in name or '\0' in name):
        raise FormatError('unsafe archive member name')
    return name

def unique(names):
    keys=set()
    for name in names:
        key=unicodedata.normalize("NFC",guard_name(name)).casefold()
        if key in keys:
            raise FormatError("ambiguous duplicate archive name")
        keys.add(key)

@contextmanager
def fresh_output(path):
    """Stage on the same filesystem. Atomic create, including race-safe no-clobber."""
    dest=Path(path).absolute()
    if dest.is_symlink() or dest.exists():
        raise FileExistsError(f"Choose a new output path: {dest}")
    if not dest.parent.is_dir():
        raise FileNotFoundError(dest.parent)
    if any(p.suffix.lower()=='.key' for p in dest.parent.resolve().parents) or dest.parent.resolve().suffix.lower()=='.key':
        raise FormatError("output may not be inside a Keynote package")
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".keynote-lab-") as d:
        stage=Path(d)/"complete"
        yield stage
        stage.chmod(0o600)
        os.link(stage,dest)

def write_new(path,data):
    with fresh_output(path) as stage:
        stage.write_bytes(data)

def _zip_index(z):
    members=z.infolist()
    if len(members)>MAX_MEMBERS or sum(i.file_size for i in members)>MAX_PACKAGE:
        raise FormatError("archive exceeds byte or member limit")
    unique(f.filename for f in members)
    for f in members:
        if f.flag_bits & 1:
            raise FormatError("encrypted ZIP not supported")
        if (stat.S_ISLNK(f.external_attr>>16) or f.file_size>MAX_MEMBER
                or f.orig_filename != f.filename):
            raise FormatError("invalid, linked or oversized member")
    return {f.filename:f for f in members if not f.is_dir()}

def _package_index(path):
    files={}
    total=0
    for item in path.rglob('*'):
        if item.is_symlink():
            raise FormatError('symlink in package')
        if item.is_dir():
            continue
        if not item.is_file():
            raise FormatError('unexpected package member')
        size=item.stat().st_size
        total+=size
        if size>MAX_MEMBER or total>MAX_PACKAGE or len(files)>=MAX_MEMBERS:
            raise FormatError("package exceeds size limit")
        files[item.relative_to(path).as_posix()]=item
    unique(files)
    return files

def lzfse_decode(data,limit):
    """Use the system Compression framework, when available, for Apple LZFSE frames."""
    if sys.platform!='darwin':
        return None
    from ctypes import CDLL, c_void_p, c_size_t, c_int, create_string_buffer
    fn=CDLL('/usr/lib/libcompression.dylib').compression_decode_buffer
    fn.argtypes=[c_void_p,c_size_t,c_void_p,c_size_t,c_void_p,c_int]
    fn.restype=c_size_t
    # libcompression returns the destination size for a truncated result.
    capacity=min(max(4096,len(data)*3),limit+1)
    while capacity>0:
        target=create_string_buffer(capacity)
        n=fn(target,capacity,data,len(data),None,0x801)
        if not n:
            raise FormatError("invalid LZFSE frame")
        if n<capacity:
            return target.raw[:n]
        if capacity==limit+1:
            break
        capacity=min(capacity*2,limit+1)
    raise FormatError("LZFSE expansion limit exceeded")

class Deck:
    """Use as a context manager. Read logical members from any supported layout."""
    def __init__(self,path):
        self.path=Path(path)
        self._stack=ExitStack()
        self.source={}
        self.components={}
        self.objects={}
        self.location={}
        self.opaque=[]
        self.lzfse=[]
        self.identical_streams=0
        self.inflated_bytes=0
        self.nested=False
        try:
            self._load()
        except BaseException:
            self.close()
            raise
    def __enter__(self):
        return self
    def __exit__(self,*args):
        self.close()
    def close(self):
        self._stack.close()
    def _add_zip(self,path):
        z=self._stack.enter_context(ZipFile(path))
        entries=_zip_index(z)
        for name,entry in entries.items():
            if name in self.source:
                raise FormatError('overlapping inner and outer archive')
            self.source[name]=(z,entry)
    def _load(self):
        path=self.path
        if path.is_symlink():
            raise FormatError('choose the actual document path')
        self.directory=path.is_dir()
        if self.directory:
            self.source={n:(None,p) for n,p in _package_index(path).items()}
        elif path.is_file():
            self._add_zip(path)
        else:
            raise FileNotFoundError(path)
        if 'Index.zip' in self.source:
            self.nested=True
            if 'Index/Document.iwa' in self.source:
                raise FormatError("ambiguous index layout")
            self._add_zip(io.BytesIO(self.read("Index.zip")))
            del self.source["Index.zip"]
        unique(self.source)
        if len(self.source)>MAX_MEMBERS or sum(entry.file_size if z else entry.stat().st_size
                for z,entry in self.source.values())>MAX_PACKAGE:
            raise FormatError("logical package exceeds limits")
        if "Index/Document.iwa" not in self.source:
            raise FormatError("expected an unencrypted IWA Keynote document")
        for name in self.source:
            if not (name.startswith("Index/") and name.endswith(".iwa")):
                continue
            data=self.read(name)
            try:
                limit=min(128*1024**2,MAX_INDEX-self.inflated_bytes)
                if data.startswith((b"bvxn",b"bvx2",b"bvx-",b"bvx1")):
                    raw=lzfse_decode(data,limit)
                    if raw is None:
                        if name!="Index/OperationStorage.iwa":
                            raise FormatError("LZFSE decoding requires macOS")
                        self.opaque.append(name)
                        continue
                    self.lzfse.append(name)
                else:
                    raw=inflate(data,limit)
                parsed=list(records(raw))
            except FormatError as exc:
                raise FormatError(f"cannot read {name}: {exc}") from exc
            self.inflated_bytes+=len(raw)
            if b''.join(r.encode() for r in parsed)==raw:
                self.identical_streams+=1
            self.components[name]=parsed
            for r in parsed:
                if not isinstance(r.oid,int):
                    raise FormatError('missing record ID')
                if r.oid in self.objects:
                    raise FormatError(f"duplicate object ID {r.oid}")
                self.objects[r.oid]=r
                self.location[r.oid]=name
        if self.objects.get(1) is None or self.objects[1].kind!=1:
            raise FormatError("not a recognized Keynote document")
    def read(self,name):
        z,info=self.source[name]
        if z is not None:
            return z.read(info)
        if info.is_symlink() or not info.resolve().is_relative_to(self.path.resolve()):
            raise FormatError("package member changed")
        if info.stat().st_size>MAX_MEMBER:
            raise FormatError("oversized package member")
        return info.read_bytes()
    @property
    def container(self):
        return ("package" if self.directory else "zip")+("+Index.zip" if self.nested else "+Index")
    def of_kind(self,kind):
        return [r for r in self.objects.values() if r.kind==kind]
    def body(self,oid,kind=None):
        if oid not in self.objects or (kind is not None and self.objects[oid].kind!=kind):
            raise FormatError(f"unknown object or unexpected type: {oid} (expected {kind})")
        return self.objects[oid].body
    @property
    def show(self):
        oid=self.body(1,1).rid(2)
        if oid not in self.objects or self.objects[oid].kind!=2:
            raise FormatError("missing or unexpected show record")
        return self.objects[oid]
    def nodes(self):
        """Use the show tree, never filenames or template count."""
        tree=self.show.body.sub(3)
        roots=tree.refs(2) or tree.refs(1)
        if not roots:
            raise FormatError("unrecognized or empty slide tree")
        seen=set()
        todo=[(x,0) for x in reversed(roots)]
        while todo:
            oid,depth=todo.pop()
            if oid in seen:
                raise FormatError("cycle or duplicate in slide tree")
            seen.add(oid)
            node=self.body(oid,4)
            sid=node.rid(2)
            if sid is not None:
                self.body(sid,5)
                yield oid,sid,depth
            todo.extend((x,depth+int(sid is not None)) for x in reversed(node.refs(1)))
    def stats(self):
        return dict(container=self.container,members=len(self.source),iwa=len(self.components),
                    exact_uncompressed_roundtrips=self.identical_streams,
                    opaque=self.opaque,lzfse=self.lzfse,inflated_bytes=self.inflated_bytes,
                    records=len(self.objects),multi_payload=sum(len(r.payloads)>1 for r in self.objects.values()),
                    slides=len(list(self.nodes())),types=dict(sorted(Counter(r.kind for r in self.objects.values()).items())))
    def media(self):
        """Data identifiers map to physical member names via PackageMetadata."""
        result={}
        for record in self.of_kind(11006):
            for entry in record.body.all(4):
                m=Message(entry)
                file=m.string(4) or m.string(3)
                if not file:
                    continue
                member="Data/"+file
                result[m.get(1)]={'id':m.get(1),'name':m.string(3),'member':member,
                                  'available':member in self.source}
                if m.get(5) and not m.get(4) and member not in self.source:
                    # The resource is described by a locator, e.g. stock layout art.
                    # Never follow external locators or expose bookmark data.
                    result[m.get(1)]['locator_only']=True
        return result
    def member_hashes(self):
        return {n:hashlib.sha256(self.read(n)).hexdigest() for n in self.source}
    def save(self,path,overrides=None,omit=(),*,reencode=False,validate=None):
        """Emit a new flat ZIP. Copy untouched members byte-for-byte at content level."""
        if Path(path).suffix.lower()!='.key':
            raise FormatError("expected an output name ending in .key")
        updates=overrides or {}
        omit=set(omit)
        names=list(dict.fromkeys([*self.source,*updates]))
        unique(names)
        with fresh_output(path) as stage:
            with ZipFile(stage,"x",compression=ZIP_STORED) as out:
                for name in names:
                    if name in omit:
                        continue
                    if name in updates:
                        data=updates[name]
                    elif reencode and name in self.components and name not in self.lzfse:
                        data=encode_records(self.components[name])
                    else:
                        data=self.read(name)
                    out.writestr(ZipInfo(name),data)
            with Deck(stage) as check:
                list(check.nodes())
                if check.identical_streams!=len(check.components):
                    raise FormatError("failed to round-trip new IWA streams")
                result=validate(check) if validate else None
            with ZipFile(stage) as z:
                if z.testzip() is not None:
                    raise FormatError("bad output ZIP CRC")
        return result
