# SPDX-License-Identifier: MPL-2.0
"""Check the direct examples. Optional native check uses the exact edits in docs/VERIFY.md."""
from __future__ import annotations
import argparse
from copy import deepcopy
from pathlib import Path
import sys
import tempfile

from keynote_lab.archive import Deck
from keynote_lab.compare import compare,resources
from keynote_lab.proof import verify_pdf
from keynote_lab.read import presentation
from keynote_lab.verify import matches_spec, require, graph
from keynote_lab.wire import FormatError
from keynote_lab.write import edit
from .demo import load,bindings,SIZES

def table_edit(before,after):
    left=presentation(before,hash_media=True)
    right=presentation(after,hash_media=True)
    require(resources(before,left)==resources(after,right),'unexpected resource change in table example')
    # Change one scalar on the reference model and compare the entire decoded document.
    cells=left['slides'][0]['objects'][-1]['table']['cells']
    targets=[c for c in cells if (c['row'],c['column'])==(4,2)]
    require(len(targets)==1 and targets[0]['kind']=='decimal' and targets[0]['value']=='1.125',
            'expected the original numeric B4 in the table example')
    targets[0]['value']='1.375'
    for section in ('size_points','slides','layouts','layout_catalog','styles'):
        require(left[section]==right[section],'unexpected table edit in '+section)
    return True

def verify_one(folder,stem,assets=None,after=None,proofs=False,stages=False):
    spec=load(stem)
    with Deck(folder/(stem+'.key')) as deck:
        result=matches_spec(deck,spec,assets)
        model=presentation(deck)
        verify={'slides':result['slides'],'objects':result['verified_objects'],'assets':result['verified_assets']}
        if after is None:
            return verify
        saved=after/(stem+'.key')
        with Deck(saved) as reopened:
            require(deck.path.read_bytes()!=saved.read_bytes(),'edit and save the extra copy in Keynote first')
            graph(reopened)
            want=deepcopy(spec)
            if stem.startswith('table-'):
                want['slides'][0]['objects'][-1]['rows'][3][1]=1.375
                verify['native_model']=table_edit(deck,reopened)
            else:
                first=model['slides'][0]
                title=next(o for o in first['objects'] if o.get('role')=='title')
                changed='The evening light' if stem.startswith('watch-') else 'Watch both lamps'
                want['slides'][0]['title']['text']=changed
                operation=[dict(storage_id=title['storage_id'],expected=first['title'],text=changed)]
                # Prove the edit separately using the direct writer on a temporary copy.
                with tempfile.TemporaryDirectory(prefix='native-check-') as scratch:
                    edited=Path(scratch)/'edited.key'
                    edit(deck,edited,operation)
                    with Deck(edited) as proof:
                        compare(deck,proof,edits=operation)
                verify['native_model']=compare(deck,reopened,native=True,edits=operation)['modeled_content_matches']
            verify['native_spec']=matches_spec(reopened,want,assets)['spec_match']
            if proofs:
                verify['pdf']=verify_pdf(reopened,after/(stem+'.pdf'))
            if stages and not stem.startswith('table-'):
                verify['stages']=verify_pdf(reopened,after/(stem+'-stages.pdf'),stages=True)
        return verify

def verify(folder,formats,media=False,tables=False,after=None,proofs=False,stages=False):
    for fmt in formats:
        jobs=[('signal-'+fmt,{})]
        if media:
            jobs.append(('watch-'+fmt,bindings(fmt,folder/'Art')))
        if tables:
            jobs.append(('table-'+fmt,{}))
        for stem,assets in jobs:
            print(stem,verify_one(folder,stem,assets,after,proofs,stages))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('--size',choices=('both',*SIZES),default='both')
    p.add_argument('--media',action='store_true')
    p.add_argument('--tables',action='store_true')
    p.add_argument('--after',type=Path,help='folder containing the separately edited native copies')
    p.add_argument('--proofs',action='store_true',help='also check PDFs exported from the reopened copies')
    p.add_argument('--stages',action='store_true',help='check PDF exports with every build stage')
    args=p.parse_args()
    if (args.proofs or args.stages) and not args.after:
        p.error('--proofs and --stages need --after')
    try:
        verify(args.folder,tuple(SIZES) if args.size=='both' else [args.size],
               args.media,args.tables,args.after,args.proofs,args.stages)
    except (OSError,FormatError) as exc:
        p.exit(1,f'Check failed — {exc}\n')
if __name__=='__main__':
    main()
