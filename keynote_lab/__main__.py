# SPDX-License-Identifier: MPL-2.0
"""Local Keynote command line. No network, no in-place mutation."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import plistlib
import re
import struct
import sys
import zipfile
import zlib

from .archive import Deck, write_new
from .adjust import adjust
from .outline import outline
from .create import create
from .read import extract_assets, presentation, summary
from .verify import graph, matches_spec, same_repack
from .wire import FormatError
from .write import edit

def pairs(entries):
    result={}
    for k,v in entries:
        if k in result:
            raise FormatError('duplicate JSON property')
        result[k]=v
    return result

def reject_number(value):
    raise FormatError('non-finite JSON number')

def load(path):
    source=Path(path)
    if not source.is_file() or source.stat().st_size>16*1024**2:
        raise FormatError('use a JSON file under 16 MiB')
    return json.loads(source.read_text(encoding='utf8'),object_pairs_hook=pairs,parse_constant=reject_number)

def put_json(path,value):
    if Path(path).suffix.lower()!='.json':
        raise FormatError('choose a new .json output file')
    raw=json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+'\n'
    write_new(path,raw.encode("utf8"))

def make_assets(values):
    result={}
    for pair in values:
        name,eq,value=pair.partition('=')
        if not eq or not value or not re.fullmatch('[A-Za-z0-9_-]{1,64}',name) or name in result:
            raise FormatError('provide distinct --asset NAME=PATH values')
        path=Path(value)
        if not path.is_file() or path.is_symlink() or path.stat().st_size>32*1024**2:
            raise FormatError('use regular local media files under 32 MiB')
        result[name]=path
    return result

def parser():
    cli=argparse.ArgumentParser(prog='python3 -m keynote_lab',
            description='Inspect or compose modern Apple Keynote files locally. Every output must be new.')
    commands=cli.add_subparsers(dest='cmd',required=True)
    helptext={
        'snapshot':'Create a private byte-for-byte capture or verify one against its explicit source',
        'summary':'Report counts and format information only',
        'review-layout':'Flag possible overlap, alignment and page-edge issues in fixed frames',
        'read':'Write full slide content, presenter notes, styles and data locators to private JSON',
        'assets':'Extract distinct embedded slide and used layout media under numeric names',
        'outline':'Write a readable private UTF-8 transcript, optionally including notes and object IDs',
        'images':'Replace matching PNG pictures or independent slide image fills in a copy',
        'adjust':'Guarded moves, image descriptions, layout labels and simple dissolve timing',
        'check':'Validate container, graph and optionally an expected composition',
        'compare':'Check an edited copy or native save against an optional explicit change list',
        'proof':'Compare visible text, page dimensions and glyph bounds with a local Keynote PDF export',
        'repack':'Re-encode IWA and verify every logical member in a fresh ZIP',
        'edit':'Replace selected plain text or notes, checking every expected old value',
        'bootstrap':'Register an empty Basic White document locally for authoring',
        'status':'Verify registered local theme controls without printing their paths',
        'create':'Build an editable native document from JSON using a local Basic White seed',
        'review-text':'Review authored text box height using actual macOS font metrics',
    }
    for name,desc in helptext.items():
        sub=commands.add_parser(name,help=desc,description=desc)
        if name not in ('create','status','review-text'):
            sub.add_argument('source',type=Path,metavar='SOURCE.key')
        if name=='review-layout':
            sub.add_argument('-o','--output',type=Path,metavar='NEW.json',
                             help='save the advisory report to a new file and print counts only')
        if name=='read':
            sub.add_argument('-o','--output',type=Path,metavar='NEW.json',required=True)
            sub.add_argument('--hash-media',action='store_true',help='include SHA-256 of available embedded resources')
        if name=='outline':
            sub.add_argument('-o','--output',type=Path,metavar='NEW.txt',required=True)
            sub.add_argument('--notes',action='store_true',help='include presenter notes')
            sub.add_argument('--ids',action='store_true',help='include slide, object and storage IDs')
            sub.add_argument('--layouts',action='store_true',help='include static text and descriptions from visible slide layouts')
        if name=='compare':
            sub.add_argument('candidate',type=Path,metavar='COPY.key')
            group=sub.add_mutually_exclusive_group()
            group.add_argument('--edits',type=Path,metavar='EDITS.json',help='replay expected text edits')
            group.add_argument('--adjustments',type=Path,metavar='EDITS.json',help='replay expected adjustments')
            group.add_argument('--images',type=Path,metavar='CHANGES.json',help='replay expected PNG replacements')
            sub.add_argument('--native',action='store_true',help='check decoded content after a native save and report raw changes')
        if name=='proof':
            sub.add_argument('pdf',type=Path,metavar='EXPORT.pdf')
            sub.add_argument('--stages',action='store_true',help='include each stage of simple manual builds')
        if name=='snapshot':
            sub.add_argument('folder',type=Path,metavar='CAPTURE_FOLDER')
            sub.add_argument('--verify',action='store_true',help='check the existing capture, original and manifest')
        if name=='assets':
            sub.add_argument('folder',type=Path,metavar='NEW_FOLDER')
        if name in ('adjust','edit','images'):
            sub.add_argument('patches',type=Path,metavar='EDITS.json')
        if name in ('create','review-text'):
            sub.add_argument('spec',type=Path,metavar='DECK.json')
        if name=='check':
            sub.add_argument('--spec',type=Path,metavar='DECK.json',help='compare content to the expected JSON')
        if name in ('edit','repack','create','adjust','images'):
            sub.add_argument('output',type=Path,metavar='NEW.key')
        if name in ('create','check','compare','images'):
            sub.add_argument('--asset',action='append',default=[],metavar='NAME=PATH',
                             help='explicitly authorize one local media file, repeat for more')
    return cli

def run(a):
    if a.cmd in ('bootstrap','status'):
        from .bootstrap import bootstrap,status
        return bootstrap(a.source) if a.cmd=='bootstrap' else status()
    if a.cmd=='snapshot':
        from .snapshot import snapshot
        return snapshot(a.source,a.folder,verify=a.verify)
    if a.cmd=='review-text':
        from .text_fit import review_text
        return review_text(load(a.spec))
    if a.cmd=='create':
        spec=load(a.spec)
        result=create(spec,a.output,make_assets(a.asset))
        from .text_fit import review_text
        try:
            result['text_fit_review']=review_text(spec)
        except FormatError as exc:
            result['text_fit_review']={'advisory':str(exc)}
        return result
    with Deck(a.source) as d:
        if a.cmd=='summary':
            return summary(presentation(d))
        if a.cmd=='review-layout':
            from .layout_review import review_layout
            report=review_layout(presentation(d))
            if a.output is None:
                return report
            put_json(a.output,report)
            return report['summary']
        if a.cmd=='check':
            if a.asset and not a.spec:
                raise FormatError('--asset requires --spec')
            return matches_spec(d,load(a.spec),make_assets(a.asset)) if a.spec else graph(d)
        if a.cmd=='compare':
            from .compare import compare
            plans={}
            for key in ('edits','adjustments','images'):
                path=getattr(a,key)
                if path is not None:
                    plans[key]=load(path)
                    if not isinstance(plans[key],list) or not plans[key]:
                        raise FormatError('use a nonempty list of expected changes')
            with Deck(a.candidate) as candidate:
                return compare(d,candidate,native=a.native,assets=make_assets(a.asset),**plans)
        if a.cmd=='proof':
            from .proof import verify_pdf
            return verify_pdf(d,a.pdf,stages=a.stages)
        if a.cmd=='read':
            data=presentation(d,hash_media=a.hash_media)
            put_json(a.output,data)
            return summary(data)
        if a.cmd=='outline':
            if a.output.suffix.lower()!='.txt':
                raise FormatError('use a new .txt file')
            model=presentation(d)
            result=outline(model,notes=a.notes,ids=a.ids,layouts=a.layouts)
            write_new(a.output,result.encode('utf8'))
            return {'slides':len(model['slides']),'notes_included':a.notes,'ids_included':a.ids,
                    'layout_text_included':a.layouts}
        if a.cmd=='images':
            from .images import replace_images
            return replace_images(d,a.output,load(a.patches),make_assets(a.asset))
        if a.cmd=='adjust':
            return adjust(d,a.output,load(a.patches))
        if a.cmd=='assets':
            extracted=extract_assets(d,presentation(d),a.folder)
            put_json(a.folder/'manifest.json',extracted)
            return {'extracted':len(extracted)}
        if a.cmd=='edit':
            return edit(d,a.output,load(a.patches))
        if a.cmd=='repack':
            return d.save(a.output,reencode=True,validate=lambda copy:same_repack(d,copy))
        raise FormatError("unknown command")

def main(argv=None):
    os.umask(0o077)
    args=parser().parse_args(argv)
    try:
        print(json.dumps(run(args),indent=2,ensure_ascii=False,allow_nan=False))
        return 0
    except (ValueError,OSError,zipfile.BadZipFile,zipfile.LargeZipFile,NotImplementedError,
            plistlib.InvalidFileException,zlib.error,struct.error,OverflowError,RecursionError,
            TypeError,KeyError,IndexError,AttributeError) as exc:
        # A bad graph or spec must leave the destination untouched. Avoid dumping user text.
        detail=str(exc) if isinstance(exc,(FormatError,OSError,zipfile.BadZipFile,json.JSONDecodeError)) else type(exc).__name__
        print('Keynote Native error — '+detail,file=sys.stderr)
        return 1

if __name__=='__main__':
    sys.exit(main())
