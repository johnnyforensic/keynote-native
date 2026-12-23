# SPDX-License-Identifier: MPL-2.0
"""Layout-assisted native writer using a validated local Basic White document.

Drop both setup slides. Register new components, style records, object references,
assets and document IDs. No theme files or saved presentations ship with the code.
"""
from __future__ import annotations
from collections import defaultdict
from hashlib import sha1
import math
from pathlib import Path
import re
import struct
from uuid import uuid4
import zlib
from .bootstrap import open_seed
from .drawing import TEXT_OPTIONS, point, shape_commands, encode_path, typeface
from .verify import matches_spec, require
from . import table_writer as table
from . import effects, media
from .wire import Message, FormatError, field, ref, encode_records
from .write import clear_thumbnails, dirty_node, fresh_identity, packed_set, text_body, plain_text

def checked_map(obj,valid,required=()):
    if not isinstance(obj,dict) or not set(required)<=obj.keys() or set(obj)-set(valid):
        raise FormatError(f"expected fields {sorted(valid)} including {sorted(required)}")
    return obj

def number(value,lo,hi):
    if type(value) not in (int,float) or not math.isfinite(value) or not lo<=value<=hi:
        raise FormatError(f"expected a number in [{lo}, {hi}]")
    return value

def check_rect(box,canvas):
    if not isinstance(box,list) or len(box)!=4:
        raise FormatError("use [left, top, width, height] in points")
    x,y,w,h=[number(n,0,16384) for n in box]
    if w<=0 or h<=0 or x+w>canvas[0]+0.001 or y+h>canvas[1]+0.001:
        raise FormatError(f"box {box} does not fit canvas {canvas}")
    return x,y,w,h

def rgb(value):
    if not isinstance(value,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',value):
        raise FormatError("use a six-digit hexadecimal color")
    return tuple(channel/255 for channel in bytes.fromhex(value[1:]))

def paint(m,value):
    for k,v in enumerate(rgb(value),3):
        m=m.put(k,v,5)
    return m.put(1,1).put(6,1.,5)

def positioned(m,box):
    x,y,w,h=box
    return m.put(1,point(x,y)).put(2,point(w,h)).put(3,3)

def rectangular_path(w,h):
    return encode_path(shape_commands('rect',w,h))

def shape_box(shape,box,kind='rect',points=None):
    # Keynote sizes paths from their natural size even with a nonzero Geometry.size.
    w,h=box[2:]
    shape=shape.within((1,1,1),lambda a:positioned(a,box))
    data=encode_path(shape_commands(kind,w,h,points))
    return shape.within((1,3,5),lambda path:path.put(2,point(w,h)).put(3,data))

def uuid_row(oid):
    val=uuid4().int
    return ref(oid)+field(2,field(1,val>>64)+field(2,val&((1<<64)-1)))

def remap_record(record,mapping):
    """Relocate only exact TSP.Reference values in validated empty local messages.

    This is intentionally never run on user-provided text, image data or arbitrary decks.
    """
    replacements={ref(i):ref(j) for i,j in mapping.items()}
    def walk(data,depth):
        if data in replacements:
            return replacements[data]
        if not data or depth>12:
            return data
        try:
            children=Message(data).fields
        except FormatError:
            return data
        out=bytearray()
        for child in children:
            if child.wire==2:
                changed=walk(child.value,depth+1)
                if changed!=child.value:
                    out.extend(field(child.n,changed))
                    continue
            out.extend(child.raw)
        return bytes(out)
    info=record.infos[0]
    newrefs=[mapping.get(i,i) for i in info.packed(5)]
    info=packed_set(info,5,newrefs)
    raw=walk(record.payloads[0],0)
    return record.changed(raw,mapping.get(record.oid,record.oid),info)

def change_ref(r,old,new):
    return remap_record(r,{old:new})

def image_dimensions(data):
    """Check container sizes only. Keep the exact authorized source bytes."""
    if data.startswith(b'\x89PNG\r\n\x1a\n') and data[12:16]==b'IHDR':
        if len(data)<33 or int.from_bytes(data[8:12],"big")!=13 or not data.endswith(b'IEND\xaeB\x60\x82'):
            raise FormatError("truncated PNG")
        if zlib.crc32(data[12:29])!=int.from_bytes(data[29:33],"big"):
            raise FormatError("invalid PNG header")
        width,height=struct.unpack('>II',data[16:24])
        ext='png'
    elif data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9'):
        p=2
        while p+9<=len(data):
            if data[p]!=255:
                raise FormatError("invalid JPEG marker")
            while p<len(data) and data[p]==255:
                p+=1
            if p+8>len(data):
                raise FormatError("truncated JPEG")
            tag=data[p]
            p+=1
            size=int.from_bytes(data[p:p+2],"big")
            if size<2 or p+size>len(data):
                raise FormatError("invalid JPEG segment")
            if tag in (0xc0,0xc1,0xc2):
                height,width=struct.unpack('>HH',data[p+3:p+7])
                break
            if tag==0xda:
                raise FormatError("JPEG frame missing")
            p+=size
        else:
            raise FormatError("unsupported JPEG frame")
        ext='jpg'
    else:
        raise FormatError("provide PNG or JPEG media")
    if not (0<width<=16384 and 0<height<=16384 and width*height<=50000000):
        raise FormatError("invalid or excessive image size")
    return width,height,ext

class Composer:
    """Build fresh slides, register new styles and wire every owned object to its component."""
    def __init__(self,d,canvas,assets,bindings):
        self.seed=bindings
        self.video_tracks={}
        self.d=d
        self.canvas=canvas
        self.assets=assets
        self.extra={}
        self.omit=set()
        self.meta=d.body(2,11006)
        self.components={m.get(1):m for m in map(Message,self.meta.all(3))}
        self.high=max(max(d.objects),self.meta.get(1))
        self.style_cache={}
        self.new_styles=[]
        self.new_nodes=[]
        self.master_nodes=[]
        self.layouts={}
        for node in self.d.of_kind(4):
            lid=node.body.rid(2)
            if lid and self.d.body(lid).get(10):
                layout=self.d.body(lid)
                self.layouts[layout.string(10)]=(lid,layout.rid(1),node.body.get(29))
        self.new_slides=[]
        self.new_data=[]
        self.image_cache={}
        # One native DataInfo entry per content digest. Local empty controls
        # retain all their existing theme resources.
        self.content_cache={}
        self.retained_digests={m.get(2) for m in map(Message,self.meta.all(4)) if m.get(2)}
        self.next_data=max(d.media())
        self.materialized_bytes=0
        self.table_slide=None
        self.table_parts={}

    def alloc(self):
        self.high+=1
        return self.high

    def paragraph(self,obj,shape=False):
        size=number(obj.get('size',22 if shape else 30),6,256)
        bold=obj.get('bold',False)
        face=typeface(obj)
        italic=obj.get('italic',False)
        spacing=number(obj.get('space_before',0),0,256)
        color=obj.get('color','#FFFFFF' if shape else '#172D3D')
        rgb(color)
        align=obj.get('align','center' if shape else 'left')
        if align not in ('left','right','center'):
            raise FormatError("unsupported alignment")
        key=('text',size,face,spacing,color,align)
        if key in self.style_cache:
            return self.style_cache[key]
        new=self.alloc()
        donor=self.d.objects[self.seed.body_style]
        m=donor.body
        label=f"Field text {new}"
        name=f"native-text-{new}"
        m=m.within((1,),lambda a:a.put(1,label).put(2,name))
        c=m.sub(11).put(1,int(bold)).put(2,int(italic)).put(3,size,5).put(5,face)
        c=c.within((7,),lambda x:paint(x,color)).within((46,1),lambda x:paint(x,color))
        m=m.put(11,c).within((12,),lambda p:p.put(1,{'left':0,'right':1,'center':2}[align]).put(21,spacing,5))
        self.new_styles.append((name,donor.changed(m,new)))
        self.style_cache[key]=new
        return new

    def fill(self,value):
        rgb(value)
        key=('shape',value)
        if key in self.style_cache:
            return self.style_cache[key]
        donor=self.d.objects[self.seed.shape_style]
        new=self.alloc()
        name=f"native-shape-{new}"
        m=donor.body.within((1,1),lambda x:x.put(2,name))
        m=m.within((1,11,1,1),lambda x:paint(x,value))
        self.new_styles.append((name,donor.changed(m,new)))
        self.style_cache[key]=new
        return new

    def background(self,layout_style,value):
        if value is None:
            return layout_style
        if isinstance(value,dict):
            checked_map(value,{'asset','mode'},('asset',))
            mode=value.get('mode','fill')
            if mode not in ('fill','fit','stretch','tile'):
                raise FormatError('image background mode must be fill, fit, stretch or tile')
            aid,w,h=self.resource(value['asset'])
            key=('background',layout_style,aid,mode)
        else:
            rgb(value)
            key=('background',layout_style,value)
        if key in self.style_cache:
            return self.style_cache[key]
        new=self.alloc()
        # For an override on a user layout start from the stock Blank style.
        donor=self.d.objects.get(layout_style,self.d.objects[self.d.body(self.seed.blank).rid(1)])
        name=f"native-slide-{new}"
        changed=donor.body.within((1,),lambda x:x.put(1,"Slide fill").put(2,name))
        info=donor.infos[0]
        if isinstance(value,dict):
            technique={'stretch':1,'tile':2,'fill':3,'fit':4}[mode]
            fill=field(2,technique)+field(4,point(w,h))+field(6,ref(aid))+field(8,0)
            changed=changed.within((11,),lambda x:x.put(1,field(3,fill)))
            info=packed_set(info,6,[aid])
        else:
            changed=changed.within((11,1,1),lambda x:paint(x,value))
        self.new_styles.append((name,donor.changed(changed,new,info)))
        self.style_cache[key]=new
        return new

    def resource(self,key,kind='image'):
        if not isinstance(key,str) or key not in self.assets:
            raise FormatError("supply each media file explicitly as --asset NAME=LOCAL_FILE")
        cache=(kind,key)
        if cache in self.image_cache:
            return self.image_cache[cache]
        src=Path(self.assets[key])
        if not src.is_file() or src.is_symlink() or src.stat().st_size>32*1024**2:
            raise FormatError("use a regular local file under 32 MiB")
        blob=src.read_bytes()
        self.materialized_bytes+=len(blob)
        if self.materialized_bytes>256*1024**2:
            raise FormatError("total media exceeds 256 MiB")
        if kind=='movie':
            w,h,duration=media.mp4_info(blob)
            ext='mp4'
        else:
            w,h,ext=media.pdf_info(blob) if kind=='pdf' else image_dimensions(blob)
        fingerprint=sha1(blob,usedforsecurity=False).digest()
        require(fingerprint not in self.retained_digests,
                'media duplicates a retained theme resource; use a distinct asset')
        prior=self.content_cache.get(fingerprint)
        if prior is not None:
            prior_kind,prior_blob,result=prior
            require(blob==prior_blob,'conflicting content for the same media fingerprint')
            require(kind==prior_kind,
                    'identical media used in incompatible roles; use a distinct poster or artwork')
            self.image_cache[cache]=result
            return result
        self.next_data+=1
        aid=self.next_data
        stem={'movie':'Film','poster':'Poster','pdf':'Print'}.get(kind,'Artwork')
        filename=f"{stem}-{aid}.{ext}"
        self.extra['Data/'+filename]=blob
        # Legacy DataInfo content fingerprint, never used as an authenticity check.
        m=(Message().put(1,aid).put(2,fingerprint)
           .put(3,f'{stem}.{ext}').put(4,filename))
        if kind in ('image','pdf'):
            geometry=field(1,point(w,h))+field(3,0)+field(5,0)+field(7,0)
            m=m.put(10,field(100,geometry))
        if kind=='movie':
            self.video_tracks[aid]=media.video_track(blob,w,h)
        self.new_data.append(m.put(18,len(blob)))
        result=(aid,w,h,duration) if kind=='movie' else (aid,w,h)
        self.image_cache[cache]=result
        self.content_cache[fingerprint]=(kind,blob,result)
        return result

    def media_object(self,sid,obj,box):
        typ=obj['type']
        movie=typ=='movie'
        if movie:
            aid,w,h,duration=self.resource(obj['asset'],'movie')
            poster,pw,ph=self.resource(obj['poster'],'poster')
            if abs((pw/ph)/(w/h)-1)>.01:
                raise FormatError('preserve the movie aspect ratio in the poster')
        else:
            aid,w,h=self.resource(obj['asset'],typ)
        if abs((box[2]/box[3])/(w/h)-1)>.01:
            raise FormatError("image box must preserve source aspect ratio within 1%")
        oid=self.alloc()
        _,*anchors,_storage=self.seed.box_prototypes
        support=[self.d.objects[x].changed(b'',self.alloc()) for x in anchors]
        mapped=[r.oid for r in support]
        # Use the seed's default wrap and text-attachment fields, never its content.
        draw=self.d.body(self.seed.subtitle,2011).sub(1,1)
        draw=(draw.within((1,),lambda a:positioned(a,box)).put(2,ref(sid)).put(7,1)
              .put(10,ref(mapped[1])).put(11,ref(mapped[0])))
        if 'alt' in obj:
            draw=draw.put(8,plain_text(obj['alt']))
        if movie:
            item=media.object_record(oid,draw,mapped,self.seed.movie_style,aid,w,h,
                                    film=(duration,poster,self.video_tracks[aid]))
        else:
            item=media.object_record(oid,draw,mapped,self.seed.image_style,aid,w,h,
                                    path=rectangular_path(w,h))
        return [item,*support]

    def primitive(self,sid,obj):
        typ=obj.get('type')
        if typ not in ('text','rect','ellipse','polygon','image','pdf','movie'):
            raise FormatError("unsupported primitive")
        if typ=='movie':
            checked_map(obj,{'type','asset','poster','box','alt'},('asset','poster','box'))
            return self.media_object(sid,obj,check_rect(obj['box'],self.canvas))
        if typ in ('image','pdf'):
            checked_map(obj,{'type','asset','box','alt'},('asset','box'))
        else:
            options={'type','box','text'}|TEXT_OPTIONS
            if typ!='text':
                options.add('fill')
            if typ=='polygon':
                options.add('points')
            checked_map(obj,options,('box',))
        box=check_rect(obj['box'],self.canvas)
        if typ in ('image','pdf'):
            return self.media_object(sid,obj,box)
        text=plain_text(obj.get('text',''))
        is_text=typ=='text'
        if is_text and not text.strip():
            raise FormatError("blank text object")
        proto=self.seed.box_prototypes
        mapping={i:self.alloc() for i in proto}
        mapping[self.seed.slide]=sid
        mapping[self.seed.subtitle_style]=(self.seed.box_style if is_text else self.fill(obj.get('fill','#086C74')))
        mapping[self.seed.box_paragraph]=self.paragraph(obj,not is_text)
        produced=[remap_record(self.d.objects[i],mapping) for i in proto]
        r=produced[0]
        m=shape_box(r.body,box,typ,obj.get('points')).put(6,int(is_text))
        produced[0]=r.changed(m)
        storage=produced[-1]
        produced[-1]=storage.changed(text_body(storage.body,text))
        return produced

    def master(self,spec):
        """Extend the theme with a real TemplateSlide. Keep it outside the show tree."""
        checked_map(spec,{'name','objects','background'},('name',))
        name=plain_text(spec['name'])
        if (not name.strip() or name!=name.strip() or len(name)>80 or '\n' in name or '\t' in name or
                name.casefold() in {n.casefold() for n in self.layouts}):
            raise FormatError('use a unique nonempty layout name of at most 80 characters')
        objects=spec.get('objects',[])
        if (not isinstance(objects,list) or len(objects)>80 or
                any(not isinstance(o,dict) or o.get('type') in ('movie','table') for o in objects)):
            raise FormatError('up to 80 static layout objects, without movies or tables')
        nid=self.alloc()
        source=self.d.components[self.d.location[self.seed.blank]]
        mapping={r.oid:self.alloc() for r in source}
        tid=mapping[self.seed.blank]
        style=self.background(self.d.body(self.seed.blank).rid(1),spec.get('background'))
        frame=remap_record(self.d.objects[self.seed.blank],mapping)
        frame=change_ref(frame,self.d.body(self.seed.blank).rid(1),style)
        support=[remap_record(r,mapping) for r in source if r.oid!=self.seed.blank]
        visible=[]
        drawables=[]
        for obj in objects:
            batch=self.primitive(tid,obj)
            visible.append(batch[0].oid)
            drawables.extend(batch)
        refs=[ref(i) for i in visible]
        body=frame.body.put(10,name).replace(7,refs).replace(42,refs)
        links=frame.infos[0].packed(5)
        frame=frame.changed(body,info=packed_set(frame.infos[0],5,links+visible))
        items=[frame,*drawables,*support]
        member=f'TemplateSlide-{tid}'
        self.extra[f'Index/{member}.iwa']=encode_records(items)
        rows=[uuid_row(r.oid) for r in items if r.kind!=19]
        uid=Message(rows[0]).get(2)
        component=self.components[self.seed.blank].put(1,tid).put(3,member).replace(11,rows)
        self.link_component(tid,items,component)
        node=dirty_node(self.d.objects[self.seed.blank_node])
        node=node.changed(node.body.put(2,ref(tid)).put(29,uid),nid,packed_set(node.infos[0],5,[tid]))
        self.master_nodes.append(node)
        self.layouts[name]=(tid,style,uid)

    def page(self,spec):
        checked_map(spec,{'objects','notes','skipped','title','background','body','builds','transition','layout'})
        objects=spec.get('objects',[])
        if not isinstance(objects,list) or len(objects)>160 or any(not isinstance(o,dict) for o in objects):
            raise FormatError("a slide accepts up to 160 objects")
        notes=plain_text(spec.get('notes',''))
        skipped=spec.get('skipped',False)
        if type(skipped) is not bool:
            raise FormatError('skipped must be boolean')
        title=spec.get('title')
        if title is not None:
            checked_map(title,{'text','box'}|TEXT_OPTIONS,('text','box'))
            if not plain_text(title['text']).strip():
                raise FormatError('empty title')
        bullets=spec.get('body')
        if bullets is not None:
            checked_map(bullets,{'box','items'}|TEXT_OPTIONS,('box','items'))
            lines=bullets['items']
            if (not isinstance(lines,list) or not 1<=len(lines)<=200 or
                    any(not plain_text(line).strip() or '\n' in line for line in lines)):
                raise FormatError('body items must be single nonempty paragraphs')
            plain_text('\n'.join(lines))
        if not objects and title is None and bullets is None:
            raise FormatError('add a title, body or drawable')
        nid=self.alloc()
        seed=self.d.components[self.d.location[self.seed.slide]]
        mapping={r.oid:self.alloc() for r in seed if r.oid not in self.seed.box_prototypes}
        sid=mapping[self.seed.slide]
        label=spec.get('layout','Title & Bullets' if title or bullets else 'Blank')
        if not isinstance(label,str) or label not in self.layouts:
            raise FormatError('unknown layout name')
        layout,default_style,layout_key=self.layouts[label]
        source_style=self.d.body(self.seed.slide).rid(1)
        frame=remap_record(self.d.objects[self.seed.slide],mapping)
        slide_style=self.background(default_style,spec.get('background'))
        # Discard the optional subtitle placeholder and its role table.
        frame=frame.changed(frame.body.replace(28,[]))
        frame=change_ref(frame,source_style,slide_style)
        frame=change_ref(frame,self.seed.bullets,layout)
        support=[]
        visible=[]
        drawables=[]
        title_style=self.paragraph({'bold':True,'size':50,**title}) if title else None
        body_style=self.paragraph({'space_before':14,**bullets}) if bullets else None
        for r in seed:
            if r.oid not in mapping or r.oid==self.seed.slide:
                continue
            clone=remap_record(r,mapping)
            if r.oid==self.seed.notes:
                clone=clone.changed(text_body(clone.body,notes))
            elif title and r.oid==self.seed.title:
                box=check_rect(title['box'],self.canvas)
                clone=clone.changed(clone.body.within((1,),lambda a:shape_box(a,box)))
                visible.append(clone.oid)
            elif title and r.oid==self.seed.title_storage:
                clone=change_ref(clone,self.seed.title_style,title_style)
                clone=clone.changed(text_body(clone.body,title['text']))
            elif bullets and r.oid==self.seed.body:
                box=check_rect(bullets['box'],self.canvas)
                clone=clone.changed(clone.body.within((1,),lambda a:shape_box(a,box)))
                visible.append(clone.oid)
            elif bullets and r.oid==self.seed.body_storage:
                clone=change_ref(clone,self.seed.body_style,body_style)
                clone=clone.changed(text_body(clone.body,'\n'.join(bullets['items'])))
            support.append(clone)
        # Standard and Wide can list the two placeholders in opposite order.
        visible=[mapping[oid] for oid in (self.seed.title,self.seed.body) if mapping[oid] in visible]
        initial=len(visible)
        for obj in objects:
            if obj.get('type')=='table':
                checked_map(obj,{'type','box','rows'},('box','rows'))
                if self.table_slide is not None:
                    raise FormatError('the current prototype allows one native table in the presentation')
                self.table_slide=sid
                self.table_parts=table.materialize(self.d,self.seed.table,sid,obj['rows'],check_rect(obj['box'],self.canvas))
                visible.append(self.seed.table.drawable)
                continue
            batch=self.primitive(sid,obj)
            visible.append(batch[0].oid)
            drawables.extend(batch)
        refs=[ref(i) for i in visible]
        body=frame.body.replace(7,refs).replace(42,refs)
        builds,steps,guids,transition=effects.prepare(spec,visible[initial:],self.alloc)
        if builds:
            body=body.replace(2,[ref(r.oid) for r in builds]).replace(43,[ref(r.oid) for r in steps])
        if transition is not None:
            body=body.put(4,transition)
        links=[i for i in frame.infos[0].packed(5) if i not in self.seed.box_prototypes]
        links.extend(r.oid for r in [*builds,*steps])
        frame=frame.changed(body,info=packed_set(frame.infos[0],5,links+visible))
        items=[frame,*builds,*steps,*drawables,*support]
        name=f"Slide-{sid}"
        self.extra[f"Index/{name}.iwa"]=encode_records(items)
        node=dirty_node(self.d.objects[self.seed.node])
        nb=node.body.put(2,ref(sid)).put(4,int(skipped)).put(8,int(bool(notes))).put(29,layout_key)
        if builds:
            nb=nb.put(15,len(steps)).put(20,1).put(26,2)
        if transition is not None:
            nb=nb.put(7,1)
        self.new_nodes.append(node.changed(nb,nid,packed_set(node.infos[0],5,[sid])))
        component=self.components[self.seed.slide].put(1,sid).put(3,name)
        component=component.replace(11,[guids.get(r.oid) or uuid_row(r.oid) for r in items if r.kind not in (2043,153)])
        self.link_component(sid,items,component,layout)

    def link_component(self,sid,items,component,layout=None):
        internal={r.oid for r in items}
        styles={r.oid for _,r in self.new_styles}
        external=set()
        data_refs=defaultdict(list)
        for r in items:
            for j in r.infos[0].packed(5):
                if j not in internal:
                    if j==layout:
                        external.add(ref(j))
                    elif self.table_slide==sid and j==self.seed.table.drawable:
                        external.add(ref(self.seed.table.engine)+field(2,j))
                    elif j in styles or self.d.location.get(j)==self.d.location[self.seed.sheet]:
                        external.add(ref(self.seed.sheet)+field(2,j))
                    else:
                        raise FormatError(f"unexpected external dependency {j}")
            for aid in r.infos[0].packed(6):
                data_refs[aid].append(r.oid)
        external.add(ref(self.seed.sheet)+field(3,1))
        component=component.replace(6,sorted(external)).replace(7,[
            ref(aid)+b''.join(field(2,ref(oid)+field(2,1)) for oid in owners)
            for aid,owners in data_refs.items()])
        self.new_slides.append(component)

    def finish(self,dest,spec):
        old_nodes,old_slides,_=map(set,zip(*self.d.nodes()))
        new_ids=[n.oid for n in self.new_nodes]
        self.omit.update(self.d.location[i] for i in old_slides)
        for key in self.extra:
            if key in self.d.source:
                raise FormatError("internal name conflict")
        meta=clear_thumbnails(self.d,self.meta,old_nodes,self.omit)
        meta=meta.replace(4,meta.all(4)+self.new_data)
        parts={m.get(1):m for m in map(Message,meta.all(3)) if m.get(1) not in old_slides}

        if self.table_slide is not None:
            parts[self.seed.table.engine]=table.reparent(parts[self.seed.table.engine],self.seed.table.previous,self.table_slide)
            self.extra.update(self.table_parts)

        # Replace the active slide list. Keep the template nodes in Document.iwa.
        doc=parts[1]
        doc=doc.replace(6,[v for v in doc.all(6) if Message(v).get(1) not in old_slides]+
                         [ref(m.get(1)) for m in self.new_slides])
        parts[1]=doc.replace(11,[v for v in doc.all(11) if Message(v).get(1) not in old_nodes]+
                            [uuid_row(i) for i in new_ids]+[uuid_row(n.oid) for n in self.master_nodes])
        show=self.d.show
        sbody=show.body.put(3,Message().replace(2,[ref(i) for i in new_ids])).put(4,point(*self.canvas))
        sinfo=packed_set(show.infos[0],5,new_ids+[v for v in show.infos[0].packed(5) if v not in old_nodes])
        document=[]
        for r in self.d.components[self.d.location[1]]:
            if r.oid==show.oid:
                document.extend([show.changed(sbody,info=sinfo),*self.new_nodes])
            elif r.oid==show.body.rid(2) and self.master_nodes:
                master_ids=[n.oid for n in self.master_nodes]
                updated=r.body.replace(2,r.body.all(2)+[ref(i) for i in master_ids])
                theme_info=packed_set(r.infos[0],5,r.infos[0].packed(5)+master_ids)
                document.extend([r.changed(updated,info=theme_info),*self.master_nodes])
            elif r.oid not in old_nodes:
                document.append(r)
        self.extra[self.d.location[1]]=encode_records(document)

        # Select the new first slide, preserving only the stock UI configuration.
        view=[]
        for r in self.d.components[self.d.location[self.seed.view]]:
            view.append(r.changed(r.body.put(1,ref(new_ids[0])).put(2,ref(new_ids[0]))) if r.kind==25 else r)
        self.extra[self.d.location[self.seed.view]]=encode_records(view)
        parts[self.seed.view]=parts[self.seed.view].replace(6,[ref(1)+field(2,new_ids[0])+field(3,1)])

        # Register every custom style in the stylesheet and component UUID index.
        root=self.d.objects[self.seed.sheet]
        ids=[r.oid for _,r in self.new_styles]
        sheet=root.body.replace(1,root.body.all(1)+[ref(i) for i in ids])
        sheet=sheet.replace(2,sheet.all(2)+[field(1,label)+field(2,ref(r.oid)) for label,r in self.new_styles])
        info=packed_set(root.infos[0],5,root.infos[0].packed(5)+ids)
        sr=[root.changed(sheet,info=info) if r.oid==self.seed.sheet else r for r in self.d.components[self.d.location[self.seed.sheet]]]
        self.extra[self.d.location[self.seed.sheet]]=encode_records(sr+[r for _,r in self.new_styles])
        parts[self.seed.sheet]=parts[self.seed.sheet].replace(11,parts[self.seed.sheet].all(11)+[uuid_row(i) for i in ids])
        owners=defaultdict(list)
        for _,style in self.new_styles:
            for aid in style.infos[0].packed(6):
                owners[aid].append(style.oid)
        if owners:
            records=[ref(aid)+b''.join(field(2,ref(i)+field(2,1)) for i in ids)
                     for aid,ids in owners.items()]
            parts[self.seed.sheet]=parts[self.seed.sheet].replace(7,parts[self.seed.sheet].all(7)+records)
        meta=meta.put(1,self.high).replace(3,[*parts.values(),*self.new_slides])
        meta=fresh_identity(self.d,meta,self.extra)
        self.extra[self.d.location[2]]=encode_records([r.changed(meta) if r.oid==2 else r
                                                        for r in self.d.components[self.d.location[2]]])
        return self.d.save(dest,self.extra,self.omit,validate=lambda check:matches_spec(check,spec,self.assets))

def create(spec,dest,assets=None):
    """Write a new native ZIP directly, with no Keynote process or converter."""
    checked_map(spec,{'slides','size','layouts'},('slides',))
    pages=spec['slides']
    if not isinstance(pages,list) or not 1<=len(pages)<=150:
        raise FormatError("expected 1 to 150 slides")
    size=spec.get('size',[1920,1080])
    if not isinstance(size,list) or len(size)!=2:
        raise FormatError('size must be [width,height]')
    canvas=[number(v,200,4096) for v in size]
    has_table=any(isinstance(obj,dict) and obj.get('type')=='table'
                  for page in pages if isinstance(page,dict) and isinstance(page.get('objects'),list)
                  for obj in page['objects'])
    with open_seed(canvas,has_table) as (seed,bindings):
        output=Composer(seed,canvas,assets or {},bindings)
        layouts=spec.get('layouts',[])
        if not isinstance(layouts,list) or len(layouts)>32:
            raise FormatError('at most 32 additional layouts')
        for layout in layouts:
            output.master(layout)
        for page in pages:
            output.page(page)
        if any(not any(p.get('layout')==layout['name'] for p in pages) for layout in layouts):
            raise FormatError('every additional layout must be referenced by a slide')
        return output.finish(dest,spec)
