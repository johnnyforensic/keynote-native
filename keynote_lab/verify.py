# SPDX-License-Identifier: MPL-2.0
"""Structural and expected-value checks. These cannot certify application rendering."""
from __future__ import annotations
from hashlib import sha256
from pathlib import Path
import math
from decimal import Decimal
from .read import flatten, presentation, summary
from .wire import FormatError, Message
from .drawing import typeface,shape_commands
from .effects import EFFECTS, TRANSITIONS, requests
from .media import mp4_info
from .tables import verified_table_formats

def require(ok,reason):
    if not ok:
        raise FormatError(reason)

def graph(d, model=None):
    """Check the archive, component index, object graph, data owners and live resources.

    Extra references from an activity/operation stream are optional in the component
    index. We require every declared record target to exist regardless.
    """
    model=model if model is not None else presentation(d)
    stats=summary(model)
    require(d.identical_streams==len(d.components),"IWA envelope round trip mismatch")
    require(not d.opaque,"verification requires a decoder for every component")
    for name in d.source:
        if name not in d.components:
            d.read(name)  # includes the ZIP member CRC check
    metadata=d.body(2,11006)
    parts=[Message(x) for x in metadata.all(3)]
    loc={}
    for entry in parts:
        cid=entry.get(1)
        fragment=entry.string(3) or entry.string(2)
        require(fragment and cid not in loc,"missing or ambiguous component locator")
        member=f"Index/{fragment}.iwa"
        require(d.location.get(cid)==member,"wrong component locator")
        loc[cid]=member
    # Keynote asserts if two native DataInfo identities share a content digest.
    data_rows=[Message(x) for x in metadata.all(4)]
    fingerprints=[m.get(2) for m in data_rows if isinstance(m.get(2),bytes) and len(m.get(2))==20]
    require(len(fingerprints)==len(set(fingerprints)),"duplicate media content fingerprint")
    data_ids=[m.get(1) for m in data_rows]
    require(len(data_ids)==len(set(data_ids)) and None not in data_ids,"ambiguous media ID")
    data_ids=set(data_ids)
    uuid_rows=0
    uuid_map={}
    indexed=set()
    owners=set()
    for entry in parts:
        member=loc[entry.get(1)]
        for row in map(Message,entry.all(11)):
            require(d.location.get(row.get(1))==member,"misplaced object UUID")
            uuid_rows+=1
            uuid_map[row.get(1)]=row.get(2)
        for row in map(Message,entry.all(6)):
            c=row.get(1)
            target=row.get(2) or c
            require(c in loc and d.location.get(target)==loc[c],"invalid external object link")
            indexed.add((member,target))
        for row in map(Message,entry.all(7)):
            aid=row.get(1)
            require(aid in data_ids,"unknown media owner reference")
            for oid in row.refs(2):
                require(d.location.get(oid)==member,"misplaced media owner")
                owners.add((member,aid,oid))
    count=0
    data_count=0
    links=set()
    used=set()
    for record in d.objects.values():
        member=d.location[record.oid]
        for header in record.infos:
            for target in header.packed(5):
                require(target in d.objects,f"dangling object reference {target}")
                count+=1
                if member!=d.location[target]:
                    links.add((member,target))
            for aid in header.packed(6):
                require(aid in data_ids,f"dangling data reference {aid}")
                data_count+=1
                used.add((member,aid,record.oid))
    history={"Index/ActivityStream.iwa","Index/OperationStorage.iwa"}
    unlisted=links-indexed
    require(all(src in history or d.location[i] in history for src,i in unlisted),
            "missing component cross-reference")
    require(used==owners,"component data ownership mismatch")
    require(not stats['unresolved_asset_references'],"missing slide media")
    require(not stats['missing_layout_asset_references'],"missing embedded layout media")
    for page in model['slides']:
        for step in page['build_steps']:
            if step.get('unmodeled'):
                continue
            bid=step['build_id']
            require(bid in page['build_ids'],'step refers to an absent build')
            key=d.body(step['id']).get(8)
            if key:
                require(key==uuid_map.get(bid),'build UUID mismatch')
    require(all(not o.get('warning') and o['kind']!='missing'
                for s in model['slides'] for o in flatten(s['objects'])),"unresolved slide object")
    require(all(not s['notes'].get('warning') for s in model['slides']),"unresolved note")
    return dict(validated=True,slides=stats['slides'],components=len(d.components),records=len(d.objects),
                object_references=count,data_references=data_count,uuid_entries=uuid_rows,
                ancillary_history_links=len(unlisted),live_media_references=stats['asset_references'],
                layout_media_references=stats['layout_asset_references'],
                layout_locator_only_ids=stats['layout_locator_only_ids'],
                unmodeled_objects=stats['objects'].get('unmodeled',0),
                undecoded_tables=stats['undecoded_tables'])

def same_repack(source,copy):
    require(set(source.source)==set(copy.source),"logical member names changed")
    require(set(source.components)==set(copy.components),"component names changed")
    for name in source.source:
        if name in source.components:
            a=source.components[name]
            b=copy.components[name]
            require(len(a)==len(b) and all(i.encode()==j.encode() for i,j in zip(a,b)),
                    "raw record mismatch after re-encoding")
        if name not in source.components or name in source.lzfse:
            require(source.read(name)==copy.read(name),"unaltered member content mismatch")
    return graph(copy)

def same_edits(source,copy,patches):
    before=presentation(source,hash_media=True)
    after=presentation(copy,hash_media=True)
    wanted={p['storage_id']:p['text'] for p in patches}
    found=set()
    for data,is_before in [(before,True),(after,False)]:
        for page in data['slides']:
            for item in [page['notes'],*flatten(page['objects'])]:
                sid=item.get('storage_id')
                if sid not in wanted:
                    continue
                if is_before:
                    item['text']=wanted[sid]
                    if item.get('role')=='title':
                        page['title']=wanted[sid]
                else:
                    require(item['text']==wanted[sid],f"read-back mismatch for {sid}")
                    found.add(sid)
                for row in item.get('runs',{}).get('paragraph',[]):
                    row.pop('offset_utf16',None)
                # Paragraph entries can be added/removed by a multiline edit.
                item.get('runs',{}).pop('paragraph',None)
    require(found==set(wanted),"edited storage no longer visible")
    for key in ('slides','layouts','layout_catalog','styles','size_points'):
        require(before[key]==after[key],f"unintended {key} change")
    report=graph(copy,after)
    report['verified_edits']=len(found)
    return report

def near(x,y):
    return x is not None and y is not None and math.isclose(x,y,abs_tol=.01)

def matches_spec(d,spec,assets=None):
    """Independently check the composed content against its input, without relying on IDs."""
    data=presentation(d,hash_media=True)
    result=graph(d,data)
    assets=assets or {}
    size=spec.get('size',[1920,1080])
    require(len(size)==2 and all(near(x,y) for x,y in zip(data['size_points'],size)),"page size mismatch")
    require(len(data['slides'])==len(spec['slides']),"wrong slide count")
    object_count=0
    hashes={}
    def asset_hash(key):
        require(key in assets,"supply matching --asset files for verification")
        if key not in hashes:
            hashes[key]=sha256(Path(assets[key]).read_bytes()).hexdigest()
        return hashes[key]

    def verify_fill(page,wanted,label):
        if wanted is None:
            return
        fill=page['background']
        if isinstance(wanted,dict):
            require(fill['kind']=='image' and fill.get('mode')==wanted.get('mode','fill')
                    and fill.get('assets',{}).get('image',{}).get('sha256')==asset_hash(wanted['asset']),
                    label+" background image mismatch")
        else:
            require(fill['kind']=='solid' and (fill.get('color') or {}).get('hex')==wanted.lower(),
                    label+" slide fill mismatch")

    def verify_objects(page,expected,label):
        nonlocal object_count
        require(len(page['objects'])==len(expected),label+" object count mismatch")
        for j,(a,b) in enumerate(zip(page['objects'],expected),1):
            object_count+=1
            where=label+f", object {j}"
            typ=b['type']
            kind={'text':'textbox','title':'placeholder','body':'placeholder','image':'image',
                  'movie':'movie','pdf':'image',
                  'rect':'shape','ellipse':'shape','polygon':'shape','table':'table'}[typ]
            require(a['kind']==kind and not a['locked'],where+" type or lock mismatch")
            box=[a['geometry'][k] for k in ('x','y','width','height')]
            require(len(b['box'])==4 and all(near(x,y) for x,y in zip(box,b['box'])),where+" bounds mismatch")
            if typ=='table':
                t=a['table']
                require(not t['name_visible'],where+" unexpected table title")
                require((t['rows'],t['columns'],t['header_rows'])==(5,4,1),where+" table size mismatch")
                verified_table_formats(d,t)
                cells={(c['row'],c['column']):c for c in t['cells']}
                require(len(b['rows'])==5 and all(len(r)==4 for r in b['rows']),where+" wrong table dimensions")
                for row,values in enumerate(b['rows'],1):
                    for col,v in enumerate(values,1):
                        c=cells.get((row,col))
                        if v is None:
                            same=c is None
                        elif type(v) in (int,float):
                            same=c and c['kind']=='decimal' and Decimal(c['value'])==Decimal(str(v))
                        else:
                            same=c and c['kind']==('boolean' if type(v) is bool else 'string') and c['value']==v
                        require(same,where+f" table mismatch at ({row},{col})")
                continue
            if typ in ('image','pdf','movie'):
                key=b['asset']
                role='movie' if typ=='movie' else 'image'
                require(asset_hash(key)==a['assets'].get(role,{}).get('sha256'),where+" media mismatch")
                require(a.get('accessibility_description','')==b.get('alt',''),where+" media description mismatch")
                if typ=='movie':
                    w,h,t=mp4_info(Path(assets[key]).read_bytes())
                    props=a['movie']
                    require(near(props['start'],0) and near(props['end'],t) and not props['streaming'] and
                            not props['remote_url'] and a['source_size']==[w,h],where+" movie settings mismatch")
                    require(a['assets'].get('poster',{}).get('sha256')==asset_hash(b['poster']),
                            where+" movie poster mismatch")
                continue
            require(a['text']==b.get('text',''),where+" text mismatch")
            if typ in ('body','title'):
                require(a.get('role')==typ,where+" placeholder role mismatch")
            if typ=='body':
                ref=a['runs']['list'][0]['ref']
                require(data['styles'][ref].get('name')=='Bullet',where+" list style mismatch")
            rect=kind=='shape'
            if rect:
                path=a.get('bezier_path')
                wanted=shape_commands(typ,*b['box'][2:],b.get('points'))
                require(path and len(path['commands'])==len(wanted) and
                        all(len(p)==len(q) and all(near(x,y) for x,y in zip(p,q))
                            for p,q in zip(path['commands'],wanted)),where+" vector path mismatch")
                fill=data['styles'][a['style_id']].get('fill_color') or {}
                require(fill.get('hex')==b.get('fill','#086C74').lower(),where+" fill mismatch")
            if not a['text']:
                continue
            style=data['styles'][a['runs']['paragraph'][0]['ref']]
            align=b.get('align','center' if rect else 'left')
            require(near(style.get('size'),b.get('size',22 if rect else 30)),where+" type size mismatch")
            require(style.get('bold',False)==b.get('bold',False),where+" weight mismatch")
            require(style.get('italic',False)==b.get('italic',False),where+" slant mismatch")
            require(style.get('font')==typeface(b),where+" typeface mismatch")
            if 'space_before' in b:
                require(near(style.get('space_before'),b['space_before']),where+" paragraph spacing mismatch")
            require(style.get('alignment_code')=={'left':0,'right':1,'center':2}[align],where+" alignment mismatch")
            require(style.get('color',{}).get('hex')==b.get('color','#ffffff' if rect else '#172d3d').lower(),
                    where+" text color mismatch")

    layouts={a['name']:a for a in spec.get('layouts',[])}
    for name,setting in layouts.items():
        rows=[a for a in data['layout_catalog'] if a['name']==name]
        require(len(rows)==1 and rows[0]['id'] in data['layouts'],"missing or ambiguous named layout")
        layout=data['layouts'][rows[0]['id']]
        verify_fill(layout,setting.get('background'),"layout "+name)
        verify_objects(layout,setting.get('objects',[]),"layout "+name)
    for i,(page,s) in enumerate(zip(data['slides'],spec['slides']),1):
        label=f"slide {i}"
        require(page['notes']['text']==s.get('notes',''),label+" notes mismatch")
        require(page['skipped']==s.get('skipped',False),label+" skip flag mismatch")
        require(page['depth']==0,label+" unexpected nesting")
        transition=s.get('transition')
        require(page['has_transition']==bool(transition),label+" transition mismatch")
        if transition:
            default={'dissolve':1.5,'wipe':.75,'grid':1.}.get(transition['effect'])
            require(default and page['transition_effect']==TRANSITIONS[transition['effect']] and
                    not page['transition_automatic'] and
                    near(page['transition_seconds'],transition.get('seconds',default)),label+" transition value mismatch")
        builds=requests(s)
        require(len(page['build_ids'])==len(page['build_steps'])==len(builds),label+" build count mismatch")
        definitions={b['id']:b for b in page['builds']}
        offset=int(bool(s.get('title')))+int(bool(s.get('body')))
        for step,request in zip(page['build_steps'],builds):
            build=definitions[step['build_id']]
            target=page['objects'][offset+request['object']]['id']
            duration=request.get('seconds',.5 if request['effect']=='play' else 1.)
            direction='Out' if request['effect']=='dissolve-out' else 'In'
            require(build['target']==target and build['type']==direction and
                    build['effect']==EFFECTS[request['effect']] and not step['automatic'] and
                    near(build['duration'],duration) and near(step['duration'],duration),
                    label+" reveal sequence mismatch")
        name=s.get('layout','Title & Bullets' if s.get('title') or s.get('body') else 'Blank')
        require(page['layout']==name,label+" layout name mismatch")
        if name in layouts:
            require(page['show_layout_objects'],label+" layout objects disabled")
        verify_fill(page,s.get('background',layouts.get(name,{}).get('background')),label)
        title=s.get('title')
        require(page['title']==(title['text'] if title else None),label+" title mismatch")
        expected=[{'size':50,'bold':True,**title,'type':'title'}] if title else []
        if s.get('body'):
            expected.append({'space_before':14,**s['body'],'type':'body','text':'\n'.join(s['body']['items'])})
        expected.extend(s.get('objects',[]))
        verify_objects(page,expected,label)
    return dict(**result,spec_match=True,verified_objects=object_count,verified_assets=len(hashes))
