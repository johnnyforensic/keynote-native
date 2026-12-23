# SPDX-License-Identifier: MPL-2.0
"""Install, verify or move the exact local skill package. No network or administrator access."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent
NAME="keynote-native"
MARKER=".keynote-native-install.json"
MODULES="""__init__ __main__ adjust archive bootstrap compare create drawing effects images
layout_review media outline proof read snapshot table_writer tables text_fit verify wire write""".split()
RECIPES="""one-slide signal-4x3 signal-hd table-4x3 table-hd watch-4x3 watch-hd watch-16x9""".split()
FILES=(
    'SKILL.md','agents/openai.yaml','LICENSE','NOTICE.md',
    'docs/SETUP.md','docs/AUTHORING.md','docs/VERIFY.md','docs/FORMAT.md',
    *(f'keynote_lab/{name}.py' for name in MODULES),'keynote_lab/pdf_text.swift','keynote_lab/text_fit.swift',
    *(f'examples/{name}.json' for name in RECIPES),'examples/setup.tsv',
    'tools/__init__.py','tools/demo.py','tools/harbor.swift','tools/verify_demo.py',
    'tools/movie_samples.swift','tools/verify_motion.py',
)

def insist(truth,message):
    if not truth:
        raise ValueError(message)

def files(base):
    result={}
    for n in FILES:
        path=base/n
        insist(path.is_file() and not path.is_symlink() and path.resolve()==base.resolve()/n,
               f'Missing or linked package file {n}')
        data=path.read_bytes()
        data.decode('utf-8')
        result[n]=data
    return result

def marker(data):
    return json.dumps({k:hashlib.sha256(v).hexdigest() for k,v in data.items()},sort_keys=True)

def verify(destination):
    insist(destination.is_dir() and not destination.is_symlink(),'No installed package found')
    note=destination/MARKER
    insist(note.is_file() and not note.is_symlink(),'Unmanaged skill. Leave it in place')
    data=files(destination)
    insist(marker(data)==note.read_text(encoding='utf-8') and data==files(ROOT),
           'Installed package was modified or is a different version. Use its matching checkout')
    return len(data)

def run(action,root,archive=None):
    insist(root.is_absolute() and not root.is_symlink(),'Choose an absolute skills root without a link')
    root=root.resolve()
    dest=root/NAME
    insist(not any(p.suffix.lower()=='.key' for p in [root,*root.parents]),'Choose a location outside presentations')
    insist(not dest.is_relative_to(ROOT) and not ROOT.is_relative_to(dest),'Keep the checkout separate')
    if action=='install':
        data=files(ROOT)
        root.mkdir(mode=0o700,parents=True,exist_ok=True)
        insist(not dest.exists() and not dest.is_symlink(),'An existing skill is protected. Choose another skills root')
        dest.mkdir(mode=0o700)
        # Publish the entry point last so a partial install never appears ready.
        for n,raw in data.items():
            if n=='SKILL.md':
                continue
            p=dest/n
            p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            with p.open('xb') as f:
                f.write(raw)
        with (dest/MARKER).open('x',encoding='utf-8') as f:
            f.write(marker(data))
        with (dest/'SKILL.md').open('xb') as f:
            f.write(data['SKILL.md'])
    count=verify(dest)
    if action=='uninstall':
        insist(archive is not None and archive.is_absolute() and not archive.is_symlink(),
               'Use --archive with a fresh absolute directory on the same volume')
        archive=archive.resolve()
        insist(not archive.is_relative_to(root) and not archive.is_relative_to(ROOT)
               and not any(p.suffix.lower()=='.key' for p in [archive,*archive.parents]),
               'Archive outside the checkout, skills root and presentations')
        archive.mkdir(mode=0o700)
        dest.rename(archive/NAME)
        return {'archived':str(archive/NAME),'verified_files':count}
    return {'verified':str(dest),'files':count}

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['install','verify','uninstall'])
    default=Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex')/'skills'
    p.add_argument('--skills-root',type=Path,default=default)
    p.add_argument('--archive',type=Path)
    args=p.parse_args()
    if args.archive and args.action!='uninstall':
        p.error('--archive is only for uninstall')
    try:
        print(json.dumps(run(args.action,args.skills_root,args.archive),indent=2))
    except (OSError,ValueError) as exc:
        p.exit(1,f'Installation check — {exc}\n')
if __name__=='__main__':
    main()
