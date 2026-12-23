# SPDX-License-Identifier: MPL-2.0
"""Private, byte-preserving capture of a local file or package. No Keynote process required."""
from __future__ import annotations
from contextlib import contextmanager
from hashlib import file_digest,sha256
import json
import os
from pathlib import Path
import shutil
import stat
from tempfile import TemporaryDirectory
from .verify import require

@contextmanager
def regular(file):
    """Open a regular file without following a final symlink. Detect an edit during reads."""
    before=file.lstat()
    require(stat.S_ISREG(before.st_mode),'unexpected non-regular file')
    flags=os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)
    with os.fdopen(os.open(file,flags),'rb') as stream:
        opened=os.fstat(stream.fileno())
        require(stat.S_ISREG(opened.st_mode) and os.path.samestat(before,opened),'source changed while opening')
        yield stream
        after=os.fstat(stream.fileno())
        require((opened.st_size,opened.st_mtime_ns)==(after.st_size,after.st_mtime_ns)
                and os.path.samestat(after,file.lstat()),'source changed during read')

def digest_file(file):
    with regular(file) as stream:
        return file_digest(stream,'sha256').hexdigest()

def canonical(data):
    return json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf8')

def fingerprint(path):
    """Sorted path components, directory names, file sizes and content hashes. Includes dotfiles."""
    path=Path(path)
    require(not path.is_symlink(),'symlinks are not supported')
    if path.is_file():
        return dict(kind='file',sha256=digest_file(path),bytes=path.stat().st_size)
    if not path.is_dir():
        raise FileNotFoundError(path)
    entries=[]
    todo=[path]
    items=[]
    while todo:
        folder=todo.pop()
        require(stat.S_ISDIR(folder.lstat().st_mode),'unexpected linked package folder')
        # Unlike a glob, do not silently skip an unreadable directory.
        for item in folder.iterdir():
            mode=item.lstat().st_mode
            require(stat.S_ISDIR(mode) or stat.S_ISREG(mode),'linked or special package member')
            items.append(item)
            if stat.S_ISDIR(mode):
                todo.append(item)
    for item in sorted(items):
        name=item.relative_to(path).as_posix()
        mode=item.lstat().st_mode
        if stat.S_ISDIR(mode):
            entries.append(dict(directory=name))
        else:
            entries.append(dict(file=name,sha256=digest_file(item),bytes=item.stat().st_size))
    return dict(kind='package',sha256=sha256(canonical(entries)).hexdigest(),entries=entries,
                bytes=sum(row.get('bytes',0) for row in entries))

def copy_file(src,dest):
    with regular(src) as inp,os.fdopen(os.open(dest,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'wb') as out:
        shutil.copyfileobj(inp,out,1024*1024)

def duplicate(src,dest,before):
    """Only copy known members, even if the source package changes concurrently."""
    if before['kind']=='file':
        copy_file(src,dest)
        return
    dest.mkdir(mode=0o700)
    for entry in before['entries']:
        if 'directory' in entry:
            (dest/entry['directory']).mkdir(mode=0o700)
        else:
            child=src/entry['file']
            require(child.resolve(strict=True).is_relative_to(src.resolve(strict=True)),
                    'package member escaped the source')
            copy_file(child,dest/entry['file'])

def snapshot(src,folder,*,verify=False):
    """Use explicit paths for both checks. Never reopen a path supplied by a manifest."""
    src,folder=Path(src),Path(folder)
    require(src.suffix.lower()=='.key' and (src.is_file() or src.is_dir()) and not src.is_symlink(),
            'choose a local .key file or package')
    require(not folder.is_symlink() and all(x.suffix.lower()!='.key' for x in
            [folder.resolve(),*folder.resolve().parents]),'keep the capture folder outside every presentation')
    target=folder/'source.key'
    manifest=folder/'manifest.json'
    def record(x,y):
        require(x==y==fingerprint(src),'original and capture differ or source changed during capture')
        return canonical(dict(version=1,original=x,snapshot=y))+b'\n'
    if verify:
        require(folder.is_dir() and manifest.is_file() and not manifest.is_symlink(),
                'choose a snapshot folder containing manifest.json')
        before=fingerprint(src)
        data=record(before,fingerprint(target))
        with regular(manifest) as stream:
            require(stream.read(len(data)+1)==data,'local snapshot manifest no longer matches')
    else:
        require(not folder.exists() and folder.parent.is_dir(),'choose a new folder under an existing directory')
        before=fingerprint(src)
        with TemporaryDirectory(dir=folder.parent,prefix='.keynote-copy-') as temp:
            stage=Path(temp)/'source.key'
            duplicate(src,stage,before)
            data=record(before,fingerprint(stage))
            # Claim an unused name only after both reads match. Publish the manifest last.
            folder.mkdir(mode=0o700)
            stage.rename(target)
            with os.fdopen(os.open(manifest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as output:
                output.write(data)
    return dict(verified=True,created=not verify,kind=before['kind'],bytes=before['bytes'],
                package_entries=len(before.get('entries',[])),sha256_matches=True)
