# SPDX-License-Identifier: MPL-2.0
"""Resolve the presentation object graph, retaining IDs for unmodeled material."""
from __future__ import annotations
from collections import Counter
from hashlib import sha256
import math
from pathlib import Path
from urllib.parse import urlsplit
from .archive import Deck, write_new
from .tables import table_values
from .drawing import read_path
from .wire import FormatError, Message, scalar

IMAGE_FIELDS={11:"image",12:"thumbnail",13:"original",15:"adjusted",16:"adjusted_thumbnail",17:"enhanced"}
MOVIE_FIELDS={14:"movie",15:"poster",16:"audio_poster",22:"auxiliary"}

def pair(m):
    return [scalar(m.get(k)) for k in (1,2)]

def color(m):
    model=m.get(1)
    fields={1:(3,4,5),2:(7,8,9,10),3:(11,)}.get(model)
    if not fields:
        return None
    values=[scalar(m.get(k)) for k in fields]
    if None in values:
        return None
    rgba=dict(space={1:'rgb',2:'cmyk',3:'gray'}[model],values=values,
              alpha=scalar(m.get(6)) if m.get(6) is not None else 1)
    if model==1 and all(math.isfinite(x) and 0<=x<=1 for x in values):
        rgba['hex']='#'+''.join(f'{round(x*255):02x}' for x in values)
    return rgba

def style(d,oid):
    result={'id':oid}
    if not oid or oid not in d.objects:
        return result
    r=d.objects[oid]
    m=r.body
    result['type']=r.kind
    if r.kind in (9,2021,2022,2023,2025,3015,3016):
        base=m.sub(1,1) if r.kind==2025 else m.sub(1)
        result.update(name=base.string(1),identifier=base.string(2),parent_id=base.rid(3))
    if r.kind in (2021,2022):
        c=m.sub(11)
        for field,name in [(1,"bold"),(2,"italic")]:
            if c.get(field) is not None:
                result[name]=bool(c.get(field))
        result.update(font=c.string(5),size=scalar(c.get(3)),color=color(c.sub(7)))
        if r.kind==2022:
            result['alignment_code']=m.sub(12).get(1)
            result['space_before']=scalar(m.sub(12).get(21))
            result['space_after']=scalar(m.sub(12).get(20))
    if r.kind in (9,2025,3015):
        props=m.sub(1,11) if r.kind==2025 else m.sub(11)
        result['fill_color']=color(props.sub(1,1))
    return {k:v for k,v in result.items() if v is not None}

def background(d,style_id,assets):
    """Read a local slide style fill. Absence may imply inherited styling."""
    if not style_id or style_id not in d.objects or d.objects[style_id].kind!=9:
        return {'kind':'unresolved'}
    fill=d.body(style_id).sub(11,1)
    if fill.get(3) is not None:
        image=fill.sub(3)
        technique=image.get(2,0)
        out=dict(kind='image',mode={0:'natural',1:'stretch',2:'tile',3:'fill',4:'fit'}.get(technique),
                 technique_code=technique,size=pair(image.sub(4)),assets={})
        for k,name in ((6,'image'),(7,'original')):
            aid=image.rid(k)
            if aid is not None:
                out['assets'][name]=assets.get(aid,{'id':aid,'available':False})
        return out
    if fill.get(1) is not None:
        return dict(kind='solid',color=color(fill.sub(1)))
    return dict(kind='gradient' if fill.get(2) is not None else 'unspecified')

def story(d,oid):
    if not oid:
        return {'text':'','storage_id':None,'runs':{}}
    r=d.objects.get(oid)
    if r is None or r.kind not in (2001,2005):
        return {'text':None,'storage_id':oid,'runs':{},'warning':'unresolved text storage'}
    m=r.body
    text=''.join(v.decode("utf-8") for v in m.all(3))
    runs={}
    for n,name in [(5,'paragraph'),(7,'list'),(8,'character'),(9,'attachment'),(11,'field'),(12,'layout')]:
        entries=[]
        for raw in m.sub(n).all(1):
            entry=Message(raw)
            ref=entry.rid(2)
            row={'offset_utf16':entry.get(1),'ref':ref}
            if name=='field' and ref in d.objects and d.objects[ref].kind==2032:
                row['url']=d.body(ref).string(2)
            entries.append(row)
        if entries:
            runs[name]=entries
    return {'text':text,'storage_id':oid,'runs':runs}

def geometry(drawable):
    g=drawable.sub(1)
    if not g.fields:
        return None
    x,y=pair(g.sub(1))
    w,h=pair(g.sub(2))
    return dict(x=x,y=y,width=w,height=h,flags=g.get(3),angle_raw=scalar(g.get(4)))

def _table(d,oid):
    model=d.body(oid,6001)
    result={'model_id':oid,'name':model.string(8),'name_visible':bool(model.get(22,0)),
            'rows':model.get(6),'columns':model.get(7),
            'header_rows':model.get(9,0),'header_columns':model.get(10,0)}
    try:
        result['cells']=table_values(d,model)
    except (FormatError,TypeError,UnicodeError) as exc:
        result['cells_unavailable']=str(exc)
    return result

def drawable(d,oid,slide,assets,styles,ancestors=()):
    if oid in ancestors or len(ancestors)>=64:
        raise FormatError('cyclic or excessively nested group')
    r=d.objects.get(oid)
    if not r:
        return {'id':oid,'kind':'missing'}
    m=r.body
    out={'id':oid,'type':r.kind}
    style_id=None
    if r.kind in (7,12,2011):
        placeholder=r.kind in (7,12)
        shape=m.sub(1) if placeholder else m
        draw=shape.sub(1,1)
        style_id=shape.sub(1).rid(2)
        out['kind']='placeholder' if placeholder else ('textbox' if shape.get(6) else 'shape')
        out['role']=next((name for k,name in [(5,'title'),(6,'body'),(20,'slide_number'),(30,'object')]
                          if slide.rid(k)==oid),None)
        out.update(story(d,shape.rid(2) or shape.rid(4)))
        out['path_fields']=[x.n for x in shape.sub(1,3).fields]
        if out['kind']=='shape':
            out['bezier_path']=read_path(shape.sub(1,3))
    elif r.kind in (3005,3007):
        draw=m.sub(1)
        image=r.kind==3005
        out['kind']='image' if image else ('audio' if m.get(9) else 'movie')
        if image:
            style_id=m.rid(3)
            out['source_size']=pair(m.sub(4))
            out['mask_id']=m.rid(5)
        else:
            style_id=m.rid(19)
            out['source_size']=pair(m.sub(21))
            out['movie']=dict(start=scalar(m.get(3)),end=scalar(m.get(4)),
                              poster_time=scalar(m.get(5)),volume=scalar(m.get(7)),
                              loop_code=m.get(6,0),streaming=bool(m.get(18)),
                              remote_url=m.string(17))
        if image and m.get(300):
            web=m.sub(300).string(1)
            if web:
                out['embedded_url']=web
                host=(urlsplit(web).hostname or '').lower()
                if host in ('youtu.be','youtube.com','www.youtube.com','www.youtube-nocookie.com'):
                    out['kind']='web_video'
        out['assets']={}
        for n,name in (IMAGE_FIELDS if image else MOVIE_FIELDS).items():
            if out['kind']=='web_video' and n==11:
                name='poster'
            aid=m.rid(n)
            if aid is not None:
                out['assets'][name]=assets.get(aid,{'id':aid,'available':False})
    elif r.kind==3008:
        draw=m.sub(1)
        out['kind']='group'
        out['children']=[drawable(d,k,slide,assets,styles,ancestors+(oid,)) for k in m.refs(2)]
    elif r.kind==6000:
        draw=m.sub(1)
        out['kind']='table'
        out['table']=_table(d,m.rid(2))
    elif r.kind in (3004,3009):
        shape=m.sub(1) if r.kind==3009 else m
        draw=shape.sub(1)
        out['kind']='line' if r.kind==3009 else 'shape'
        out['bezier_path']=read_path(shape.sub(3))
        style_id=shape.rid(2)
    else:
        out['kind']='unmodeled'
        out['object_refs']=r.infos[0].packed(5)
        out['data_refs']=r.infos[0].packed(6)
        return out
    out['geometry']=geometry(draw)
    out['locked']=bool(draw.get(5))
    if draw.get(8):
        out['accessibility_description']=draw.string(8)
    if draw.get(4):
        out['hyperlink']=draw.string(4)
    if style_id:
        out['style_id']=style_id
        styles.add(style_id)
    for kind,entries in out.get('runs',{}).items():
        if kind in ('paragraph','character','list','layout'):
            styles.update(e['ref'] for e in entries if e['ref'])
    return out

def flatten(objects):
    for item in objects:
        yield item
        yield from flatten(item.get('children',[]))

def animation(d,oid):
    if oid not in d.objects or d.objects[oid].kind!=8:
        return {'id':oid,'unmodeled':True}
    m=d.body(oid)
    attr=m.sub(4,18)
    return dict(id=oid,target=m.rid(1),delivery=m.string(2),duration=scalar(attr.get(3)),
                legacy_duration=scalar(m.get(3)),event_trigger=m.sub(4).get(4),
                effect=attr.string(2),type=attr.string(1))

def build_step(d,oid):
    # Current files use Slide.43 references to separate kind 153 records.
    # The two-build differential test establishes export order for simple reveals.
    if oid not in d.objects or d.objects[oid].kind!=153:
        return {'id':oid,'unmodeled':True}
    m=d.body(oid)
    return dict(id=oid,build_id=m.rid(1),delay=scalar(m.get(3)),duration=scalar(m.get(4)),
                automatic=bool(m.get(5)),referent=bool(m.get(6)))

def presentation(d: Deck,*,hash_media=False):
    assets=d.media()
    styles=set()
    pages=[]
    layouts={}
    for number,(nid,sid,depth) in enumerate(d.nodes(),1):
        node=d.body(nid)
        slide=d.body(sid)
        lid=slide.rid(17)
        slide_style=slide.rid(1)
        if slide_style:
            styles.add(slide_style)
        layout=d.body(lid) if lid in d.objects else None
        if layout and lid not in layouts:
            if layout.rid(1):
                styles.add(layout.rid(1))
            layouts[lid]=dict(name=layout.string(10),object_ids=layout.refs(7),style_id=layout.rid(1),
                              background=background(d,layout.rid(1),assets),
                              objects=[drawable(d,k,layout,assets,styles) for k in layout.refs(7)])
        note_id=slide.rid(27)
        note=story(d,d.body(note_id,15).rid(1) if note_id else None)
        for kind,entries in note['runs'].items():
            if kind in ('paragraph','character','list','layout'):
                styles.update(e['ref'] for e in entries if e['ref'])
        items=[drawable(d,k,slide,assets,styles) for k in slide.refs(7)]
        anim=slide.sub(4,2,8)
        pages.append(dict(number=number,node_id=nid,id=sid,depth=depth,skipped=bool(node.get(4)),
                          layout_id=lid,layout=layouts.get(lid,{}).get("name"),style_id=slide_style,
                          background=background(d,slide_style,assets),show_layout_objects=bool(slide.get(19,1)),
                          title=next((x.get('text') for x in items if x.get('role')=='title'),None),
                          objects=items,notes=note,build_ids=slide.refs(2),has_transition=bool(node.get(7)),
                          builds=[animation(d,i) for i in slide.refs(2)],transition_effect=anim.string(2),
                          build_steps=[build_step(d,i) for i in slide.refs(43)],event_count=node.get(15,0),
                          transition_seconds=scalar(anim.get(3)),transition_direction=anim.get(4),
                          transition_automatic=bool(anim.get(6,slide.sub(4,2).get(6,0))),
                          transition_delay=scalar(anim.get(5)),slide_number_visible=bool(node.get(18))))
    if hash_media:
        for a in assets.values():
            if a['available']:
                a['sha256']=sha256(d.read(a['member'])).hexdigest()
    theme_id=d.show.body.rid(2)
    catalog=[]
    if theme_id in d.objects and d.objects[theme_id].kind==10:
        for node_id in d.body(theme_id).refs(2):
            if node_id in d.objects:
                lid=d.body(node_id).rid(2)
                if lid in d.objects:
                    catalog.append(dict(id=lid,node_id=node_id,name=d.body(lid).string(10)))
    data={'stats':d.stats(),'layout_catalog':catalog,'size_points':pair(d.show.body.sub(4)),'slides':pages,'layouts':layouts,
          'styles':{oid:style(d,oid) for oid in sorted(styles)},'data':assets}
    return data

def linked_items(data):
    for page in [*data['slides'],*data['layouts'].values()]:
        yield page['background']
        yield from flatten(page['objects'])

def summary(data):
    pages=data['slides']
    items=list(flatten(x for s in pages for x in s['objects']))
    available=[a for item in [*items,*(p['background'] for p in pages)]
               for a in item.get('assets',{}).values()]
    layout_assets=[a for layout in data['layouts'].values()
                   for item in [layout['background'],*flatten(layout['objects'])]
                   for a in item.get('assets',{}).values()]
    tables=[x['table'] for x in items if x['kind']=='table']
    links=sum(bool(r.get('url')) for t in [*items,*(s['notes'] for s in pages)]
              for r in t.get('runs',{}).get('field',[]))
    texts=[(x.get('text') or '').replace('\ufffc','') for x in items]
    return dict(**{k:v for k,v in data['stats'].items() if k!='types'},size_points=data['size_points'],
                skipped=sum(s['skipped'] for s in pages),layouts_used=len(data['layouts']),
                layouts_available=len(data['layout_catalog']),
                layout_objects=sum(len(a['objects']) for a in data['layouts'].values()),
                backgrounds=dict(sorted(Counter(s['background']['kind'] for s in pages).items())),
                nonempty_notes=sum(bool(s['notes']['text']) for s in pages),
                notes_characters=sum(len(s['notes']['text'] or '') for s in pages),
                objects=dict(sorted(Counter(x['kind'] for x in items).items())),
                text_objects=sum(bool(t) for t in texts),
                text_characters=sum(map(len,texts)),
                table_cell_types=dict(Counter(c['kind'] for t in tables for c in t.get('cells',[]))),
                undecoded_tables=sum('cells_unavailable' in t for t in tables),
                hyperlink_runs=links,styles_referenced=len(data['styles']),asset_references=len(available),
                unresolved_asset_references=sum(not a['available'] for a in available),
                layout_asset_references=len(layout_assets),
                layout_locator_only_ids=sorted({a['id'] for a in layout_assets if a.get('locator_only')}),
                missing_layout_asset_references=sum(not a['available'] and not a.get('locator_only')
                                                    for a in layout_assets),
                build_count=sum(len(s['build_ids']) for s in pages),
                build_steps=sum(len(s['build_steps']) for s in pages),
                transitions=sum(s['has_transition'] for s in pages))

def extract_assets(d,data,folder):
    """Write distinct referenced media with numeric names. Ignore archive path suggestions."""
    folder=Path(folder)
    if any(p.suffix.lower()=='.key' for p in [folder.resolve(),*folder.resolve().parents]):
        raise FormatError('media destination must be outside any Keynote package')
    folder.mkdir(mode=0o700,exist_ok=False)
    results={}
    for item in linked_items(data):
        for a in item.get("assets",{}).values():
            if not a["available"] or a["id"] in results:
                continue
            ext=Path(a["member"]).suffix.lower()
            if not (ext[1:].isalnum() and 1<len(ext)<=10):
                ext='.bin'
            if not a['member'].startswith('Data/'):
                raise FormatError('unexpected resource locator')
            dest=folder/f"asset-{int(a['id'])}{ext}"
            raw=d.read(a["member"])
            write_new(dest,raw)
            results[a['id']]={'name':dest.name,'sha256':sha256(raw).hexdigest(),'bytes':len(raw)}
    return results
