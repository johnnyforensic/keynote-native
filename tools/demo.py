# SPDX-License-Identifier: MPL-2.0
"""Generate examples using only local source recipes, a registered theme and optional Apple frameworks."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from keynote_lab.archive import Deck
from keynote_lab.bootstrap import open_seed
from keynote_lab.create import create
from keynote_lab.verify import matches_spec, require
from keynote_lab.wire import FormatError

ROOT=Path(__file__).resolve().parents[1]
EXAMPLES=ROOT/'examples'
SIZES={'4x3':(1024,768), 'hd':(1920,1080)}
COVER={'4x3':('harbor','Harbor.png'), 'hd':('hd','Dusk-HD.png'), '16x9':('wide','Dusk-wide.png')}

def load(name):
    return json.loads((EXAMPLES/(name+'.json')).read_text(encoding='utf-8'))

def bindings(fmt,art):
    key,name=COVER[fmt]
    return {key:art/name,'day':art/'Daymark.png','film':art/'Sweep.mp4',
            'poster':art/'Sweep-poster.png','dial':art/'Interval.pdf'}

def build(target,formats,media=False,tables=False):
    for fmt in formats:
        with open_seed(SIZES[fmt]):
            pass
        if tables:
            with open_seed(SIZES[fmt],True):
                pass
    target=Path(target).absolute()
    require(not any(p.suffix.lower()=='.key' for p in [target.resolve(),*target.resolve().parents])
            and not target.resolve().is_relative_to(ROOT),
            'use a fresh local output directory outside the checkout, skill and presentations')
    target.mkdir(mode=0o700)
    art=target/'Art'
    if media:
        require(sys.platform=='darwin' and Path('/usr/bin/swift').is_file(),
                'media generation requires macOS with Swift command line tools')
        subprocess.run(['/usr/bin/swift','-suppress-warnings',str(ROOT/'tools/harbor.swift'),str(art)],
                       check=True,timeout=180)
    jobs=[]
    for fmt in formats:
        jobs.append(('signal-'+fmt,{}))
        if media:
            jobs.append(('watch-'+fmt,bindings(fmt,art)))
        if tables:
            jobs.append(('table-'+fmt,{}))
    for name,assets in jobs:
        spec=load(name)
        path=target/(name+'.key')
        report=create(spec,path,assets)
        with Deck(path) as deck:
            require(matches_spec(deck,spec,assets)==report,'saved file differs from the validated file')
        print(name,report['slides'],'slides,',report['verified_objects'],'objects,',
              report['verified_assets'],'assets, verified')
    return target

def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path,help='new folder outside this project')
    parser.add_argument('--size',choices=('both',*SIZES),default='both',help='hd is 1920 by 1080')
    parser.add_argument('--media',action='store_true',help='render local harbor artwork, PDF and video with Swift')
    parser.add_argument('--tables',action='store_true',help='also require optional table seeds')
    args=parser.parse_args()
    try:
        formats=tuple(SIZES) if args.size=='both' else [args.size]
        print('Created',build(args.folder,formats,args.media,args.tables))
    except (OSError,FormatError,subprocess.SubprocessError) as exc:
        parser.exit(1,f'Cannot create examples — {exc}\n')
if __name__=='__main__':
    main()
