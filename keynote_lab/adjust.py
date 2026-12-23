# SPDX-License-Identifier: MPL-2.0
"""Surgical operations on existing, fully decoded archives, guarded with preconditions."""
from __future__ import annotations
from collections import defaultdict
import math
import struct
from .archive import Deck
from .drawing import point
from .effects import EFFECTS,seconds
from .read import presentation
from .verify import graph,require
from .wire import FormatError,encode_records
from .write import clear_thumbnails,dirty_node,fresh_identity,plain_text,text_body

DRAW={7:(1,1,1),12:(1,1,1),2011:(1,1),3005:(1,),3007:(1,)}
ACTIONS={'move','description','build_seconds','transition_seconds','layout_text'}

def xy(val):
    require(isinstance(val,list) and len(val)==2 and
            all(type(x) in (float,int) and math.isfinite(x) and abs(x)<=100000 for x in val),
            'expected a finite [x,y] position')
    return list(struct.unpack('<2f',struct.pack('<2f',*val)))

def close(a,b):
    return type(a) in (int,float) and type(b) in (int,float) and math.isclose(a,b,rel_tol=0,abs_tol=.000001)

def one(rows,label):
    require(len(rows)==1,'missing or ambiguous '+label)
    return rows[0]

def adjust(d:Deck,destination,operations):
    """Commit a new validated package. Refuse history, locked targets and unknown forms."""
    require(isinstance(operations,list) and 0<len(operations)<=500,'supply one to 500 operations')
    require(not d.opaque and 'Index/OperationStorage.iwa' not in d.components,'unsupported operation history')
    expected=presentation(d,hash_media=True)
    graph(d,expected)
    nodes=set()
    changed={}
    unique=set()
    pages=expected['slides']
    def record(i):
        r=changed.get(i,d.objects[i])
        require(len(r.payloads)==1,'cannot alter a multi-payload record')
        return r
    def change(i,body):
        changed[i]=record(i).changed(body)
    def duration(op):
        v=seconds({'seconds':op['value']},1)
        require(not close(v,op['expected']),'unchanged duration')
        return v
    for op in operations:
        require(isinstance(op,dict) and isinstance(op.get('op'),str) and op['op'] in ACTIONS,
                'unknown operation')
        action=op['op']
        keys={'op','id','expected','value'}
        require(set(op)==keys|({'slides'} if action=='layout_text' else set()),'unexpected operation fields')
        target=op['id']
        require(type(target) is int and target>0 and (target,action) not in unique,'invalid or repeated target')
        unique.add((target,action))
        old=op['expected']
        new=op['value']
        if action in ('move','description'):
            p,obj=one([(p,o) for p in pages for o in p['objects'] if o['id']==target],'top-level object')
            r=record(target)
            require(r.kind in DRAW and obj['kind'] in ('image','movie','placeholder','textbox','shape')
                    and not obj.get('locked'),'unsupported or locked drawable')
            path=DRAW[r.kind]
            draw=r.body.sub(*path)
            require(draw.rid(2)==p['id'],'drawable is not attached directly to the requested slide')
            if action=='description':
                require(obj['kind'] in ('movie','image'),'description requires an image or movie')
                require(obj.get('accessibility_description','')==old and new!=old,'description mismatch')
                require(plain_text(new).strip() and len(new)<=4096,'supply a short description')
                body=r.body.within(path,lambda a:a.put(8,new))
                obj['accessibility_description']=new
            else:
                g=obj.get('geometry')
                require(g and g['flags']==3 and g['angle_raw'] in (0,None) and
                        g['width'] and g['height'] and g['width']>0 and g['height']>0,
                        'move requires simple, fixed, unrotated geometry')
                coords=xy(old)
                require(all(close(g[k],v) for k,v in zip(('x','y'),coords)),'position mismatch')
                x,y=xy(new)
                require(coords!=[x,y] and x>=0 and y>=0 and
                        x+g['width']<=expected['size_points'][0]+.0001 and
                        y+g['height']<=expected['size_points'][1]+.0001,
                        'new position must differ and stay inside the slide')
                body=r.body.within((*path,1),lambda a:a.put(1,point(x,y)))
                g.update(x=x,y=y)
                nodes.add(p['node_id'])
            change(target,body)
        elif action=='layout_text':
            lid,obj=one([(lid,o) for lid,page in expected['layouts'].items()
                         for o in page['objects'] if o.get('storage_id')==target],'layout text storage')
            affected=[p for p in pages if p['layout_id']==lid]
            require(isinstance(op['slides'],list) and all(type(v) is int for v in op['slides']) and
                    op['slides']==[p['number'] for p in affected] and all(p['show_layout_objects'] for p in affected),
                    'confirm the exact ordered list of affected slide numbers')
            require(obj['kind']=='textbox' and not obj['locked'] and obj['text']==old and new!=old,
                    'expected a matching unlocked, static layout label')
            require(plain_text(new).strip() and '\n' not in new and '\n' not in old,
                    'use a single-line layout label')
            r=record(target)
            consumers={o.oid for o in d.objects.values() for info in o.infos if target in info.packed(5)}
            require(r.kind==2001 and consumers=={obj['id']} and
                    d.body(obj['id']).sub(1,1).rid(2)==lid,'shared storage or indirect layout object')
            change(target,text_body(r.body,new))
            obj['text']=new
            nodes.add(one([n['node_id'] for n in expected['layout_catalog'] if n['id']==lid],'layout node'))
            nodes.update(p['node_id'] for p in affected)
        elif action=='transition_seconds':
            p=one([p for p in pages if p['id']==target],'slide')
            require(p['has_transition'] and p['transition_effect']=='apple:dissolve'
                    and not p['transition_automatic'] and close(p['transition_seconds'],old),
                    'expected an existing matching manual slide dissolve')
            v=duration(op)
            r=record(target)
            require(r.kind==5 and len(r.body.sub(4,2,8).get(3,b''))==8,'unknown transition encoding')
            change(target,r.body.within((4,2,8),lambda a:a.put(3,v,1)))
            p['transition_seconds']=v
        else:
            p,b=one([(p,b) for p in pages for b in p['builds'] if b['id']==target],'build')
            step=one([s for s in p['build_steps'] if s.get('build_id')==target],'individual build step')
            obj=one([o for o in p['objects'] if o['id']==b.get('target')],'build target')
            require(not obj.get('locked',True) and b.get('type') in ('In','Out') and
                    b['effect']==EFFECTS['dissolve'] and b['delivery']=='All at Once' and
                    not step['automatic'] and b['event_trigger']==1 and close(step['delay'],0)
                    and close(b['duration'],old) and close(step['duration'],old),
                    'expected matching manual, all-at-once dissolve timing')
            v=duration(op)
            r=record(target)
            s=record(step['id'])
            require(r.kind==8 and s.kind==153 and len(r.body.sub(4,18).get(3,b''))==8
                    and len(s.body.get(4,b''))==8,'unknown build duration encoding')
            change(target,r.body.within((4,18),lambda a:a.put(3,v,1)))
            change(s.oid,s.body.put(4,v,1))
            b['duration']=v
            step['duration']=v
    omit=set()
    extra={}
    for node in nodes:
        changed[node]=dirty_node(record(node))
    meta=d.body(2,11006)
    if nodes:
        meta=clear_thumbnails(d,meta,nodes,omit)
    change(2,fresh_identity(d,meta,extra))
    groups=defaultdict(dict)
    for oid,r in changed.items():
        groups[d.location[oid]][oid]=r
    for name,updates in groups.items():
        extra[name]=encode_records(updates.get(r.oid,r) for r in d.components[name])
    def verify(copy):
        model=presentation(copy,hash_media=True)
        result=graph(copy,model)
        for key in ('slides','layouts','layout_catalog','styles','size_points'):
            require(expected[key]==model[key],'unexpected adjustment in '+key)
        require(set(copy.objects)==set(d.objects),'changed object inventory')
        for i,r in d.objects.items():
            require(copy.objects[i].encode()==changed.get(i,r).encode(),'unintended object change')
        for n in d.source:
            if n.startswith('Data/') and n not in omit:
                require(d.read(n)==copy.read(n),'media altered')
        return dict(**result,verified_adjustments=len(operations),invalidated_preview_nodes=len(nodes))
    return d.save(destination,extra,omit,validate=verify)
