# SPDX-License-Identifier: MPL-2.0
"""Conservative native edits to a new .key. All mutations operate in memory."""
from __future__ import annotations
from collections import defaultdict
import plistlib
from uuid import uuid4
from .wire import Message,FormatError,field,uvar,encode_records
from .read import presentation
from .verify import same_edits

def text_units(text):
    return len(text.encode('utf-16-le'))//2

def starts(text):
    out=[0]
    for line in text.split('\n')[:-1]:
        out.append(out[-1]+text_units(line)+1)
    return out

def plain_text(value):
    if not isinstance(value,str):
        raise FormatError("text must be a string")
    if len(value)>100000 or any((0xd800<=ord(c)<=0xdfff) or (ord(c)<32 and c not in '\n\t') or c in '\ufffc\u2028\u2029' for c in value):
        raise FormatError("unsupported text length, object marker or control character")
    return value

def text_body(m,value):
    """Rewrite simple storage and paragraph offsets. Reject unsupported rich runs."""
    value=plain_text(value)
    old=''.join(x.decode('utf8') for x in m.all(3))
    if old==value:
        return m
    if len(m.all(3))>1 or '\ufffc' in old:
        raise FormatError("cannot rewrite linked stories or embedded objects")
    allowed={1,2,3,4,5,6,7,8,10,12,14,19,24,28}
    extra={f.n for f in m.fields}-allowed
    if extra or m.get(4):
        raise FormatError(f"unsupported storage fields {sorted(extra)}")
    old_starts=starts(old)
    new_starts=starts(value)
    for n in [5,6,7,8,12,14,19,24,28]:
        table=m.sub(n)
        if not table.fields:
            continue
        entries=[Message(x) for x in table.all(1)]
        offsets=[x.get(1) for x in entries]
        if not entries or any(f.n!=1 for f in table.fields) or offsets[0]!=0:
            raise FormatError(f"unknown text table {n}")
        if n==5:
            if offsets not in ([0],old_starts):
                raise FormatError("unsupported paragraph offsets")
            if len(new_starts)!=len(old_starts) and any(len(x.fields)>1 for x in entries[1:]):
                raise FormatError("mixed paragraph styles require a matching paragraph count")
            changed=[entries[i].put(1,j) if i<len(entries) else Message(field(1,j))
                     for i,j in enumerate(new_starts)]
            m=m.put(n,table.replace(1,changed))
        elif offsets!=[0]:
            raise FormatError(f"multiple runs in text table {n}, keep rich text intact")
    return m.replace(3,[value] if value else [])

def packed_set(info,number,ids):
    ids=list(dict.fromkeys(ids))
    return info.replace(number,[b''.join(uvar(i) for i in ids)] if ids else [])

def fresh_identity(d,meta,extra):
    """Allocate a new document identity and a consistent package version UUID."""
    key='Metadata/Properties.plist'
    if key not in d.source or 'Metadata/DocumentIdentifier' not in d.source:
        raise FormatError("missing document identity")
    props=plistlib.loads(d.read(key))
    uid=str(uuid4()).upper()
    version=str(uuid4()).upper()
    if meta.sub(2).string(2)!=props.get('versionUUID'):
        raise FormatError("unrecognized version metadata")
    for k in ('documentUUID','stableDocumentUUID','shareUUID'):
        if k in props:
            props[k]=uid
    if 'privateUUID' in props:
        props['privateUUID']=str(uuid4()).upper()
    props['versionUUID']=version
    props['revision']='0::'+version
    extra[key]=plistlib.dumps(props,fmt=plistlib.FMT_BINARY,sort_keys=False)
    extra['Metadata/DocumentIdentifier']=uid.encode()
    return meta.within((2,),lambda m:m.put(2,version))

def clear_thumbnails(d,meta,node_ids,omit):
    """Drop preview caches when their visible slide changes. Leave actual media alone."""
    thumbnails={j for i in node_ids for j in d.body(i).refs(16)}
    other_refs={j for r in d.objects.values() if r.oid not in node_ids for info in r.infos for j in info.packed(6)}
    discard=thumbnails-other_refs
    data=d.media()
    keep={item['member'] for aid,item in data.items() if aid not in discard}
    for aid in discard:
        if aid in data and data[aid]['member'] not in keep:
            omit.add(data[aid]['member'])
    meta=meta.replace(4,[v for v in meta.all(4) if Message(v).get(1) not in discard])
    components=[]
    for raw in meta.all(3):
        part=Message(raw)
        if part.get(1)==1:
            # Empty slides sometimes share thumbnails with unedited layouts.
            # Retain the data when another owner survives, but never its stale owner rows.
            remaining=[]
            for owner in map(Message,part.all(7)):
                if owner.get(1) in discard:
                    continue
                if owner.get(1) in thumbnails:
                    rows=[v for v in owner.all(2) if Message(v).get(1) not in node_ids]
                    if not rows:
                        continue
                    owner=owner.replace(2,rows)
                remaining.append(owner)
            part=part.replace(7,remaining)
        components.append(part)
    omit.update(f for f in d.source if f in {'preview.jpg','preview-web.jpg','preview-micro.jpg'})
    return meta.replace(3,components)

def dirty_node(r):
    if set(r.infos[0].packed(6))!=set(r.body.refs(16)):
        raise FormatError("slide node has non-thumbnail resources, refusing to invalidate")
    return r.changed(r.body.replace(16,[]).replace(10,[]).put(14,1),
                     info=packed_set(r.infos[0],6,[]))

def save_changes(d,path,changed,extra,omit,patches):
    groups=defaultdict(dict)
    for oid,item in changed.items():
        groups[d.location[oid]][oid]=item
    for name,repl in groups.items():
        extra[name]=encode_records(repl.get(r.oid,r) for r in d.components[name])
    return d.save(path,extra,omit,validate=lambda check:same_edits(d,check,patches))

def edit(d,path,patches):
    """Patch content by storage ID with a mandatory expected-value check."""
    if not isinstance(patches,list) or not patches:
        raise FormatError('supply a nonempty list of edits')
    if d.opaque or "Index/OperationStorage.iwa" in d.components:
        raise FormatError("edit only documents without operation history")
    pages=presentation(d)['slides']
    stories={}
    def walk(items,locked=False):
        for obj in items:
            block=locked or obj.get('locked',False)
            yield obj,block
            yield from walk(obj.get('children',[]),block)
    for page in pages:
        for obj,locked in walk([page['notes'],*page['objects']]):
            if obj.get('storage_id'):
                stories.setdefault(obj['storage_id'],[]).append((page,obj,locked))
    changes={}
    dirty=set()
    consumers=defaultdict(set)
    for r in d.objects.values():
        for info in r.infos:
            for target in info.packed(5):
                if target in stories:
                    consumers[target].add(r.oid)
    for patch in patches:
        if not isinstance(patch,dict) or set(patch)!={'storage_id','expected','text'}:
            raise FormatError("edits require exactly storage_id, expected, text")
        sid=patch['storage_id']
        if type(sid) is not int or not isinstance(patch['expected'],str):
            raise FormatError('storage_id must be an integer and expected must be a string')
        if sid in changes or len(stories.get(sid,()))!=1:
            raise FormatError(f'not a unique editable story: {sid}')
        page,obj,locked=stories[sid][0]
        if obj.get('text')!=patch['expected']:
            raise FormatError(f'expected text mismatch at storage {sid}')
        if locked:
            raise FormatError("locked object or ancestor")
        record=d.objects[sid]
        if record.kind!=2001 or obj.get('text') is None:
            raise FormatError("unsupported storage")
        owner=d.body(page['id']).rid(27) if obj is page['notes'] else obj.get('id')
        if not owner or consumers[sid]!={owner}:
            raise FormatError('shared or unverified text storage owner')
        if obj.get('role')=='slide_number':
            raise FormatError('automatic slide numbers are not plain text')
        changes[sid]=record.changed(text_body(record.body,patch['text']))
        nid=page['node_id']
        node=changes.get(nid,d.objects[nid])
        if obj is page['notes']:
            node=node.changed(node.body.put(8,int(bool(patch['text']))))
        else:
            dirty.add(nid)
            node=dirty_node(node)
        changes[nid]=node
    meta=d.body(2,11006)
    extra={}
    omit=set()
    if dirty:
        meta=clear_thumbnails(d,meta,dirty,omit)
    meta=fresh_identity(d,meta,extra)
    changes[2]=d.objects[2].changed(meta)
    return save_changes(d,path,changes,extra,omit,patches)
