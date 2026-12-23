# SPDX-License-Identifier: MPL-2.0
"""Bind the writer to fresh local Keynote documents. No theme data lives in this package."""
from __future__ import annotations
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import os
import re
import tempfile

from .archive import Deck, write_new
from .read import presentation
from .verify import graph, require
from .wire import Message, FormatError

SIZES = ((1024, 768), (1920, 1080), (1280, 720))
MAX_SEED = 8 * 1024 * 1024

# Interoperability fingerprint reported for a fresh Keynote 14.5 Basic White
# Wide document. Hash the uncompressed member only after matching its path.
_BLANK_POSTER_SHA256 = '812092574e967e743c520669e1cb61ce0f0a2ca30ad9c08e027dfe4f7feba182'

def _seed_media(d):
    """Match the embedded inventory first, then validate each allowed name."""
    media = {m['member'] for m in d.media().values() if m['available']}
    archive = {p for p in d.source if p.startswith('Data/')}

    def reject(member, reason):
        # Keep the member identifiable without echoing control codes or its bytes.
        name = ascii(member if len(member) <= 180 else member[:100] + '...' + member[-77:])
        raise FormatError(f'unexpected media in the local seed {name} ({reason})')

    if media != archive:
        reject(min(media ^ archive), 'media inventory mismatch')
    for member in sorted(media):
        if re.fullmatch(r'Data/(?:(?:mt|st)-[A-Fa-f0-9-]{36}-\d+\.jpg|[0-9][A-Za-z0-9_]*-small-\d+\.jpe?g)', member):
            # A PNG renamed to match a pre-existing JPEG rule must still fail.
            if not d.read(member).startswith(b'\xff\xd8\xff'):
                reject(member, 'expected JPEG header')
            continue
        if not re.fullmatch(r'Data/blankMoviePosterImage-[0-9]+\.png', member):
            reject(member, 'unrecognized seed media name')
        data = d.read(member)
        if len(data) != 151 or sha256(data).hexdigest() != _BLANK_POSTER_SHA256:
            reject(member, 'blank poster length or SHA-256 mismatch')
    return media

def one(rows, label):
    rows=list(rows)
    require(len(rows)==1, 'expected one '+label+' in the local Basic White seed')
    return rows[0]

def home():
    value=os.getenv('KEYNOTE_NATIVE_HOME')
    base=Path(value) if value else Path.home()/'Library/Application Support/keynote-native'
    require(base.is_absolute() and not base.is_symlink(), 'choose an absolute local seed directory')
    target=base.resolve()
    require(not any(p.suffix.lower()=='.key' for p in [target,*target.parents])
            and not target.is_relative_to(Path(__file__).resolve().parents[1]),
            'store seeds outside the source, skill and presentation folders')
    return target

def slot(size, grid=False):
    require(tuple(size) in SIZES, 'use 1024×768, 1920×1080 or 1280×720 with a matching local seed')
    return home() / ('%dx%d'%tuple(size)+('-table' if grid else ''))

def local_seed(size,grid=False):
    folder=slot(size,grid)
    label='table ' if grid else ''
    message=(f'missing {label}seed for {int(size[0])}×{int(size[1])}. '
             'See docs/SETUP.md and run python3 -m keynote_lab bootstrap SEED.key')
    require(folder.is_dir() and not folder.is_symlink(), message)
    paths=list(folder.glob('*.key'))
    require(len(paths)==1,message)
    path=paths[0]
    require(not path.is_symlink() and path.is_file() and path.stat().st_size<=MAX_SEED
            and re.fullmatch('[0-9a-f]{64}',path.stem),'invalid local seed')
    return path

class Bindings:
    """Discover all references by role. Theme IDs differ across aspect ratios."""
    def __init__(self,d,grid=False):
        require(d.container=='zip+Index' and not d.opaque,'save a fresh single-file presentation')
        model=presentation(d)
        graph(d,model)
        self.size=tuple(model['size_points'])
        require(self.size in SIZES,'unexpected slide size')
        theme=d.body(d.show.body.rid(2),10)
        require(theme.sub(1).string(3)=='21_BasicWhite','choose the Basic White theme')
        self.sheet=theme.sub(1).rid(4)
        d.body(self.sheet,401)
        def style(kind, label):
            return one((r.oid for r in d.of_kind(kind) if
                (r.body.sub(1,1) if kind==2025 else r.body.sub(1)).string(2)==label
                and d.location[r.oid]==d.location[self.sheet]),label)
        self.box_style=style(2025,'textbox-0-shapestyle')
        self.shape_style=style(2025,'shape-0-shapestyle')
        self.image_style=style(3016,'image-0-imageStyle')
        self.movie_style=style(3016,'movie-0-movieStyle')
        nodes=list(d.nodes())
        require(len(nodes)==2+int(grid) and all(depth==0 for _,_,depth in nodes),
                'use the untouched Title slide, then Title & Bullets. Add one table slide only for table setup')
        slides=model['slides']
        require([s['layout'] for s in slides[:2]]==['Title','Title & Bullets'],
                'the first layouts must be Title and Title & Bullets in English')
        for index,s in enumerate(slides):
            require(not s['notes']['text'] and not s['skipped'] and not s['build_ids']
                    and not s['has_transition'],'use a new empty document without notes or effects')
            objects=[o for o in s['objects'] if o['kind']!='table']
            if index<2:
                require(len(objects)==len(s['objects'])==3,'keep all default placeholders')
            require(all(o['kind'] in ('placeholder','textbox') and o.get('text')==''
                        and not o.get('hyperlink') for o in objects),
                    'do not type into the placeholders or add objects to a seed')
        require(len(d.of_kind(6000))==int(grid),'unexpected tables in seed')
        require(not d.of_kind(2032) and not d.of_kind(8) and not d.of_kind(153)
                and not any('OperationStorage' in k or 'ActivityStream' in k for k in d.source),
                'history, links and animations are not permitted in a seed')
        authors=d.components.get('Index/AnnotationAuthorStorage.iwa',[])
        require(len(authors)==1 and authors[0].kind==213 and not any(authors[0].payloads),
                'create a fresh seed without annotations or author records')
        media=_seed_media(d)
        allowed={'Metadata/DocumentIdentifier','Metadata/Properties.plist','Metadata/BuildVersionHistory.plist',
                 'preview.jpg','preview-micro.jpg','preview-web.jpg'}
        require(set(d.source)<=set(d.components)|media|allowed,'unexpected files in the local seed')
        self.node,self.slide,_=nodes[1]
        slide=d.body(self.slide,5)
        self.bullets=slide.rid(17)
        self.title=slide.rid(5)
        self.body=slide.rid(6)
        self.notes=d.body(slide.rid(27),15).rid(1)
        self.subtitle=slide.sub(28).rid(2)
        box=d.body(self.subtitle,2011)
        self.subtitle_style=box.sub(1).rid(2)
        self.box_storage=box.rid(2)
        self.box_prototypes=(self.subtitle,*[i for i in d.objects[self.subtitle].infos[0].packed(5)
            if d.objects[i].kind==3097],self.box_storage)
        require(len(self.box_prototypes)==4 and len(set(self.box_prototypes))==4,
                'unexpected text-box support records')
        self.title_storage=d.body(self.title,7).sub(1).rid(2)
        self.body_storage=d.body(self.body,7).sub(1).rid(2)
        def paragraph(i):
            story=d.body(i,2001)
            require(not story.all(3) and story.rid(2)==self.sheet,'unexpected seed text')
            style_id=story.sub(5,1).rid(2)
            d.body(style_id,2022)
            return style_id
        self.title_style=paragraph(self.title_storage)
        self.body_style=paragraph(self.body_storage)
        self.box_paragraph=paragraph(self.box_storage)
        paragraph(self.notes)
        require(d.body(d.body(self.body_storage).sub(7,1).rid(2),2023).sub(1).string(1)=='Bullet',
                'the second slide needs a native bullet list')
        self.blank_node=one((i for i in theme.refs(2)
                             if d.body(d.body(i).rid(2),5).string(10)=='Blank'),'Blank layout')
        self.blank=d.body(self.blank_node).rid(2)
        view=one(d.of_kind(25),'view state')
        self.view=one((v.get(1) for v in map(Message,d.body(2).all(3))
                       if d.location[v.get(1)]==d.location[view.oid]),'view component')
        self.table=None
        if grid:
            from .table_writer import TableBindings
            self.table=TableBindings(d,slides[2])

@contextmanager
def open_seed(size,grid=False):
    path=local_seed(size,grid)
    with Deck(path) as d:
        # Hash the opened ZIP itself, then resolve the schema again before mutation.
        handle=d.source['Index/Document.iwa'][0].fp
        handle.seek(0)
        require(sha256(handle.read(MAX_SEED+1)).hexdigest()==path.stem,'local seed checksum mismatch')
        bindings=Bindings(d,grid)
        require(bindings.size==tuple(size),'wrong seed size')
        yield d,bindings

def bootstrap(source):
    """Register the exact bytes checked in a private temporary folder, without moving the input."""
    source=Path(source)
    require(source.suffix.lower()=='.key' and source.is_file() and not source.is_symlink()
            and source.stat().st_size<=MAX_SEED,'use a fresh, single-file Basic White .key up to 8 MiB')
    with source.open('rb') as stream:
        raw=stream.read(MAX_SEED+1)
    require(len(raw)<=MAX_SEED,'local seed is too large')
    fingerprint=sha256(raw).hexdigest()
    with tempfile.TemporaryDirectory(prefix='keynote-bootstrap-') as tmp:
        path=Path(tmp)/'check.key'
        write_new(path,raw)
        with Deck(path) as d:
            grid=bool(d.of_kind(6000))
            bindings=Bindings(d,grid)
    folder=slot(bindings.size,grid)
    folder.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    require(not folder.is_symlink(),'unexpected seed link')
    created=False
    if folder.exists():
        require(local_seed(bindings.size,grid).stem==fingerprint,
                'another seed is already registered. Use a new KEYNOTE_NATIVE_HOME')
    else:
        folder.mkdir(mode=0o700)
        write_new(folder/(fingerprint+'.key'),raw)
        created=True
    with open_seed(bindings.size,grid):
        return dict(registered=True,created=created,size=list(map(int,bindings.size)),table=grid)

def status():
    result={}
    for size in SIZES:
        for grid in (False,True):
            folder=slot(size,grid)
            if folder.exists() or folder.is_symlink():
                with open_seed(size,grid):
                    result[folder.name]='verified'
            else:
                result[folder.name]='missing'
    return result
