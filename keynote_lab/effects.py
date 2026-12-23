# SPDX-License-Identifier: MPL-2.0
"""Encode native transitions, object build definitions and ordered click steps."""
from __future__ import annotations
from uuid import uuid4
import math
from .wire import Message,Record,FormatError,ref,field,uvar

TRANSITIONS={'dissolve':'apple:dissolve','wipe':'apple:wipe','grid':'apple:apple-grid'}
EFFECTS={'appear':'apple:bc-appear','dissolve':'apple:dissolve character',
         'dissolve-out':'apple:dissolve character','play':'apple:movie-start'}

def requests(spec):
    if 'builds' in spec:
        return spec['builds']
    return [{'object':i,'effect':'play'} for i,obj in enumerate(spec.get('objects',[]))
            if obj.get('type')=='movie']

def descriptor(kind, raw):
    return field(1,kind)+field(2,bytes([1,0,5]))+field(3,len(raw))

def definition(oid, target, effect, duration):
    direction = 'Out' if effect=='dissolve-out' else 'In'
    animation = (field(1,direction)+field(2,EFFECTS[effect])+field(3,duration,1)
                 +field(5,0.,1)+field(11,uuid4().int&0x7fffffff)+field(16,0))
    settings = field(4,1)+field(17,60.,1)+field(18,animation)
    if effect!='play':
        settings += field(20,1)+field(21,1)
    raw=field(1,ref(target))+field(2,'All at Once')+field(3,0.,1)+field(4,settings)+field(5,1)
    header=ref(oid)+field(2,descriptor(8,raw))
    if effect!='appear':
        return Record(Message(header),(raw,))
    # Appear includes a second compatibility message for the nested effect name.
    # Its version is the reserved tuple of two uint16 maxima and one uint32 maximum.
    alternate=field(18,field(2,'apple:appear'))
    version=uvar(65535)*2+uvar(2**32-1)
    patch=(field(1,0)+field(2,version)+field(3,len(alternate))+field(7,0)
           +field(8,uvar(9)+uvar(65535)+uvar(2**32-1))+field(9,field(1,uvar(4)))
           +field(11,b''.join(map(uvar,(2,0,25)))))
    return Record(Message(header+field(2,patch)+field(3,1)),(raw,alternate))

def click(oid,build,duration,key):
    data=(field(1,ref(build))+field(3,0.,1)+field(4,duration,1)+field(5,0)+field(6,1)
          +field(7,field(1,key)+field(2,1))+field(8,key))
    return Record(Message(ref(oid)+field(2,descriptor(153,data))),(data,))

def seconds(obj,default):
    v=obj.get('seconds',default)
    if type(v) not in (int,float) or not math.isfinite(v) or not .1<=v<=10:
        raise FormatError('effect duration must be 0.1 to 10 seconds')
    return v

def prepare(spec,targets,alloc):
    builds=requests(spec)
    transition=spec.get('transition')
    if not isinstance(builds,list) or len(builds)>len(targets):
        raise FormatError('use at most one build per standalone object')
    movies={i for i,o in enumerate(spec.get('objects',[])) if o.get('type')=='movie'}
    if not builds and movies:
        raise FormatError('supply a play build for each movie when specifying builds')
    if not builds and transition is None:
        return [],[],{},None
    staged=[]
    steps=[]
    used=set()
    uuids={}
    for request in builds:
        if (not isinstance(request,dict) or set(request)-{'object','effect','seconds'} or
                not isinstance(request.get('effect'),str) or request['effect'] not in EFFECTS):
            raise FormatError('use appear, dissolve, dissolve-out or play with a zero-based object index')
        index=request.get('object')
        if (type(index) is not int or not 0<=index<len(targets) or index in used or
                spec['objects'][index]['type']=='table'):
            raise FormatError('build requires a distinct, valid non-table object index')
        used.add(index)
        effect=request['effect']
        if effect not in ('dissolve','dissolve-out') and 'seconds' in request:
            raise FormatError('only dissolve takes a duration')
        if (index in movies)!=(effect=='play'):
            raise FormatError('movie objects require a play build')
        duration=seconds(request,.5 if effect=='play' else 1.)
        bid=alloc()
        step_id=alloc()
        uid=uuid4().int
        key=ref(uid>>64)+field(2,uid&((1<<64)-1))
        uuids[bid]=ref(bid)+field(2,key)
        staged.append(definition(bid,targets[index],effect,duration))
        steps.append(click(step_id,bid,duration,key))
    if not movies<=used:
        raise FormatError('missing play build for movie')
    trans=None
    if transition is not None:
        if (not isinstance(transition,dict) or set(transition)-{'effect','seconds'} or
                not isinstance(transition.get('effect'),str) or transition['effect'] not in TRANSITIONS):
            raise FormatError("transition must be dissolve, wipe or grid")
        effect=transition['effect']
        t=seconds(transition,{'dissolve':1.5,'wipe':.75,'grid':1.}[effect])
        fields=(field(1,'Transition')+field(2,TRANSITIONS[effect])+field(3,t,1)
                +field(5,.5,1)+field(6,0)+field(11,uuid4().int&0x7fffffff)+field(16,0))
        trans=Message(field(2,field(8,fields)))
    return staged,steps,uuids,trans
