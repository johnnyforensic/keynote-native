# SPDX-License-Identifier: MPL-2.0
"""Replace a simple, local PNG on one slide while retaining other uses of the same data."""
from __future__ import annotations
from collections import defaultdict
from hashlib import sha1,sha256
from pathlib import Path
from zlib import crc32
from .create import image_dimensions
from .read import pair,presentation
from .verify import graph,require
from .wire import Message,encode_records,ref
from .write import clear_thumbnails,dirty_node,fresh_identity,packed_set,plain_text

def upright(exif):
    """Inspect TIFF IFD0 only. Apple's PNG encoder includes dimensions even for original artwork."""
    require(len(exif)>=8 and exif[:2] in (b'MM',b'II'),'missing TIFF header')
    order='big' if exif[:2]==b'MM' else 'little'
    def word(i,n=2):
        require(i+n<=len(exif),'truncated TIFF field')
        return int.from_bytes(exif[i:i+n],order)
    p=word(4,4)
    require(word(2)==42 and p>=8 and word(p)<=512,'invalid orientation table')
    count=word(p)
    require(p+2+12*count+4<=len(exif),'incomplete orientation table')
    for i in range(p+2,p+2+12*count,12):
        if word(i)==274:
            require(word(i+2)==3 and word(i+4,4)==1 and word(i+8)==1,'use an upright PNG')

def png(raw):
    """Bound the bytes, verify chunk framing and reject animation and orientation metadata."""
    require(len(raw)<=32*1024**2,'PNG exceeds 32 MiB')
    w,h,ext=image_dimensions(raw)
    require(ext=='png','replacement requires two PNGs')
    pos=8
    seen=False
    count=0
    while pos<len(raw):
        count+=1
        require(pos+12<=len(raw) and count<=32768,'invalid PNG structure')
        end=pos+12+int.from_bytes(raw[pos:pos+4],'big')
        tag=raw[pos+4:pos+8]
        require(end<=len(raw) and crc32(raw[pos+4:end-4])==int.from_bytes(raw[end-4:end],'big'),
                'bad PNG chunk length or checksum')
        if tag==b'eXIf':
            upright(raw[pos+8:end-4])
        require(tag not in (b'acTL',b'fcTL',b'fdAT') and (tag!=b'IHDR' or pos==8)
                and (tag!=b'IEND' or end==len(raw)),'animated, oriented or ambiguous PNG')
        seen|=tag==b'IDAT'
        pos=end
    require(seen and tag==b'IEND','missing PNG image data')
    return [w,h],raw[24:29]

def replace_images(d,destination,operations,assets):
    """Keep object IDs. Redirect each owner to its own fresh data ID and invalidate previews."""
    require(isinstance(operations,list) and 0<len(operations)<=64,'supply one to 64 image changes')
    require(not d.opaque and 'Index/OperationStorage.iwa' not in d.components,'unsupported operation history')
    model=presentation(d,hash_media=True)
    graph(d,model)
    meta=d.body(2,11006)
    entries={m.get(1):m for m in map(Message,meta.all(4))}
    ids=max(entries,default=0)
    require(0<ids<2**32-65,'unexpected resource ID range')
    data_owners=defaultdict(set)
    consumers=defaultdict(set)
    for r in d.objects.values():
        for info in r.infos:
            for oid in info.packed(5):
                consumers[oid].add(r.oid)
            for aid in info.packed(6):
                data_owners[aid].add(r.oid)
    changed={}
    nodes=set()
    extras={}
    omit=set()
    route={}
    added=[]
    removed=set()
    used_aliases=set()
    total_bytes=0
    for op in operations:
        require(isinstance(op,dict) and op.get('target') in ('background','image'),'unknown picture target')
        background=op['target']=='background'
        keys={'target','slide','id','data_id','sha256','asset'}
        require(set(op)==(keys if background else keys|{'alt'}),'unexpected picture change fields')
        require(all(type(op[k]) is int and op[k]>0 for k in ('slide','id','data_id'))
                and op['slide']<=len(model['slides']),'use positive slide and object identifiers')
        page=model['slides'][op['slide']-1]
        oid=op['id']
        old=op['data_id']
        require(old not in route and oid not in changed and oid in d.objects,
                'repeat target or multiple changes to one shared resource')
        record=d.objects[oid]
        body=record.body
        require(len(record.payloads)==1 and record.infos[0].packed(6)==[old],
                'expected a single image without thumbnail, mask or other variants')
        if background:
            require(oid==page['style_id'] and record.kind==9,'expected the local slide style ID')
            require({i for i in consumers[oid] if d.objects[i].kind!=401}=={page['id']},
                    'shared slide style or inherited background')
            target=page['background']
            fill=body.sub(11,1,3)
            require(target['kind']=='image' and target['mode'] in ('fill','fit')
                    and {x.n for x in fill.fields}<={2,4,6,8,9} and fill.rid(6)==old,
                    'unknown image fill or technique')
        else:
            matches=[o for o in page['objects'] if o['id']==oid and o['kind']=='image']
            require(len(matches)==1 and record.kind==3005 and body.sub(1).rid(2)==page['id']
                    and body.rid(11)==old,'expected a top-level local image on the specified slide')
            target=matches[0]
            require(not target['locked'] and not target.get('mask_id') and
                    {x.n for x in body.fields}<={1,3,4,7,9,11,18,19},
                    'locked, masked or unsupported image')
            alt=plain_text(op['alt'])
            require(alt.strip() and len(alt)<=4096,'provide a current image description')
        asset=target.get('assets',{}).get('image')
        require(asset and asset['id']==old and asset.get('available') and asset['sha256']==op['sha256'],
                'original data hash or reference mismatch')
        entry=entries[old]
        require(sorted(f.n for f in entry.fields)==[1,2,3,4,10,18] and
                [f.n for f in entry.sub(10).fields]==[100] and
                sorted(f.n for f in entry.sub(10,100).fields)==[1,3,5,7] and
                all(entry.sub(10,100).get(n)==0 for n in (3,5,7)),
                'unrecognized local data descriptor')
        member=asset['member']
        require(member.startswith('Data/') and member.lower().endswith('.png')
                and sum(a['member']==member for a in model['data'].values())==1,
                'expected a distinct PNG file in Data')
        prior=d.read(member)
        size,header=png(prior)
        require(len(prior)==entry.get(18) and sha1(prior,usedforsecurity=False).digest()==entry.get(2)
                and pair(entry.sub(10,100,1))==size,'existing data descriptor mismatch')
        if background:
            require(target['size']==size,'wrong image fill dimensions')
        else:
            require(pair(body.sub(9))==size and target['source_size']==size,
                    'unsupported image coordinate space')
        alias=op['asset']
        require(isinstance(alias,str) and alias in assets,'supply the replacement via --asset')
        src=Path(assets[alias])
        require(src.is_file() and not src.is_symlink() and src.stat().st_size<=32*1024**2,
                'use a regular local PNG up to 32 MiB')
        used_aliases.add(alias)
        blob=src.read_bytes()
        total_bytes+=len(blob)
        require(total_bytes<=256*1024**2 and png(blob)==(size,header),
                'match PNG dimensions and pixel format within the 256 MiB total limit')
        require(blob!=prior,'identical replacement')
        ids+=1
        aid=ids
        filename=f'Picture-{aid}.png'
        path='Data/'+filename
        require(path not in d.source,'replacement locator collision')
        extras[path]=blob
        # Supply Apple's legacy content fingerprint and retain an independent SHA-256 for verification.
        added.append(entry.put(1,aid).put(2,sha1(blob,usedforsecurity=False).digest())
                     .put(3,'Picture.png').put(4,filename).put(18,len(blob)))
        target['assets']['image']=dict(id=aid,name='Picture.png',member=path,available=True,
                                       sha256=sha256(blob).hexdigest())
        if background:
            # Native saves may add a color derived from the previous picture.
            body=body.within((11,1,3),lambda m:m.put(6,ref(aid)).replace(9,[]))
        else:
            body=body.put(11,ref(aid)).within((1,),lambda m:m.put(8,alt))
            target['accessibility_description']=alt
        changed[oid]=record.changed(body,info=packed_set(record.infos[0],6,[aid]))
        route[old]=(oid,aid)
        nodes.add(page['node_id'])
        if data_owners[old]=={oid}:
            removed.add(old)
            omit.add(member)
    require(used_aliases==set(assets),'unused replacement asset arguments')
    updated=set()
    parts=[]
    for raw in meta.all(3):
        part=Message(raw)
        rows=[]
        for owner in map(Message,part.all(7)):
            old=owner.get(1)
            if old in route and route[old][0] in owner.refs(2):
                oid,aid=route[old]
                require(owner.refs(2)==[oid] and old not in updated,
                        'resource has multiple owners in one component')
                owner=owner.put(1,aid)
                updated.add(old)
            rows.append(owner)
        parts.append(part.replace(7,rows))
    require(updated==set(route),'missing data owner')
    meta=meta.replace(3,parts).replace(4,[v for k,v in entries.items() if k not in removed]+added)
    for node in nodes:
        changed[node]=dirty_node(d.objects[node])
    meta=clear_thumbnails(d,meta,nodes,omit)
    changed[2]=d.objects[2].changed(fresh_identity(d,meta,extras))
    for name in {d.location[i] for i in changed}:
        extras[name]=encode_records(changed.get(r.oid,r) for r in d.components[name])
    def verify(copy):
        got=presentation(copy,hash_media=True)
        result=graph(copy,got)
        for key in ('slides','layouts','layout_catalog','styles','size_points'):
            require(model[key]==got[key],'unexpected image edit in '+key)
        require(copy.objects.keys()==d.objects.keys(),'different object inventory')
        for oid,r in d.objects.items():
            require(copy.objects[oid].encode()==changed.get(oid,r).encode(),'unexpected record change')
        require(set(copy.source)==(set(d.source)|set(extras))-omit,'different resource inventory')
        for name in d.source:
            if name.startswith('Data/') and name not in omit:
                require(d.read(name)==copy.read(name),'unrelated resource changed')
        return dict(**result,verified_images=len(route),shared_sources_retained=len(route)-len(removed),
                    invalidated_preview_nodes=len(nodes))
    return d.save(destination,extras,omit,validate=verify)
