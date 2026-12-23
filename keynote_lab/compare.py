# SPDX-License-Identifier: MPL-2.0
"""Compare a direct edit or a native save against a known baseline without printing content."""
from __future__ import annotations
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
import math
from pathlib import Path
import plistlib
import struct
from tempfile import TemporaryDirectory
from uuid import UUID

from .archive import Deck
from .read import flatten,presentation
from .verify import graph,require,same_repack

@contextmanager
def expected(source,edits,adjustments,images,assets):
    """Use the normal guarded writer to form a reference in a private local temporary folder."""
    require(sum(v is not None for v in (edits,adjustments,images))<=1,'select a single type of change')
    require(not assets or images is not None,'--asset requires --images when comparing')
    if edits is adjustments is images is None:
        yield source
        return
    from .adjust import adjust
    from .write import edit
    # Do not write beside the source, into the checkout, or into a skill folder.
    with TemporaryDirectory(prefix='keynote-compare-') as temp:
        path=Path(temp)/'expected.key'
        if edits is not None:
            edit(source,path,edits)
        elif adjustments is not None:
            adjust(source,path,adjustments)
        else:
            from .images import replace_images
            replace_images(source,path,images,assets or {})
        with Deck(path) as d:
            yield d

def identity(d):
    """Check a new edit's own UUIDs before comparing the remaining properties."""
    props=plistlib.loads(d.read('Metadata/Properties.plist'))
    uid=d.read('Metadata/DocumentIdentifier').decode('ascii')
    version=d.body(2,11006).sub(2).string(2)
    require(str(UUID(uid)).upper()==uid and str(UUID(version)).upper()==version,'invalid document UUID')
    for k in ('documentUUID','stableDocumentUUID','shareUUID'):
        if k in props:
            require(props.pop(k)==uid,'document identifiers disagree')
    if 'privateUUID' in props:
        require(str(UUID(props.pop('privateUUID'))).upper() not in (uid,version),'shared private identifier')
    require(props.pop('versionUUID')==version and props.pop('revision')=='0::'+version,
            'inconsistent edited version')
    return props

def same_direct(a,b):
    """An independent replay differs only in the generated document and version identities."""
    require(set(a.source)==set(b.source) and set(a.components)==set(b.components),
            'unexpected member inventory after edit')
    require(identity(a)==identity(b),'unexpected property change after edit')
    require(a.location==b.location,'object membership changed')
    for name,rows in a.components.items():
        other=b.components[name]
        require(len(rows)==len(other),'component length changed')
        for x,y in zip(rows,other):
            if x.oid==2:
                # Both identities have been checked against their own plist.
                require(y.oid==2 and y.kind==11006,'package metadata moved')
                v=x.body.sub(2).string(2)
                y=y.changed(y.body.within((2,),lambda m:m.put(2,v)))
            require(x.encode()==y.encode(),'unexpected record change after direct edit')
    for name in a.source:
        if name not in a.components and name not in ('Metadata/Properties.plist','Metadata/DocumentIdentifier'):
            require(a.read(name)==b.read(name),'non-IWA member changed after direct edit')

def resources(d,m):
    """Exclude only slide-node thumbnails that no other kind of object uses."""
    thumbs={i for r in d.of_kind(4) for i in r.body.refs(16)}
    thumbs-={i for r in d.objects.values() if r.kind!=4 for info in r.infos for i in info.packed(6)}
    keep={i:v for i,v in m['data'].items() if i not in thumbs}
    omit={v['member'] for i,v in m['data'].items() if i in thumbs}-{v['member'] for v in keep.values()}
    files={n:sha256(d.read(n)).digest() for n in d.source if n.startswith('Data/') and n not in omit}
    return keep,files

def payload_counts(a,b):
    # This inventory is intentionally broader than the modeled slide contents.
    # Keynote itself can replace view, thumbnail, table support and metadata records.
    left=set(a.objects)
    right=set(b.objects)
    def counts(d,ids):
        return dict(sorted(Counter(d.objects[i].kind for i in ids).items()))
    return {'added':counts(b,right-left),'removed':counts(a,left-right),
            'modified':counts(a,[i for i in left&right if a.objects[i].kind!=b.objects[i].kind
                           or a.objects[i].payloads!=b.objects[i].payloads])}

def native_changes(a,b,left,right):
    reorder=[]
    precision=[]
    pictures=[]
    for x,y in zip(left['slides'],right['slides'],strict=True):
        number=x['number']
        require(x['id']==y['id'],'different slide identity or sequence')
        # Definitions and ordered steps are checked separately. Do not give
        # pre-step legacy animations the benefit of this observed normalization.
        if x['build_ids']!=y['build_ids']:
            require(x['build_steps'] and x['build_steps']==y['build_steps'] and
                    set(x['build_ids'])=={step.get('build_id') for step in x['build_steps']} and
                    sorted(x['build_ids'])==sorted(y['build_ids']),
                    'changed build membership or unproven order')
            for s in (x,y):
                s['build_ids'].sort()
                s['builds'].sort(key=lambda item:item['id'])
            reorder.append(number)
        p,q=x['transition_seconds'],y['transition_seconds']
        if p!=q:
            require(p is not None and q is not None and math.isfinite(p) and math.isfinite(q)
                    and abs(p-q)<1e-6 and struct.unpack('<f',struct.pack('<f',p))[0]==q,
                    'transition duration differs')
            y['transition_seconds']=p
            precision.append(number)
        sx,sy=a.body(x['id']),b.body(y['id'])
        if number in reorder:
            require(sorted(sx.all(2))==sorted(sy.all(2)),'build references differ beyond list order')
        if number in precision:
            raw=sx.sub(4,2,8).get(3)
            require(len(raw)==8 and len(sy.sub(4,2,8).get(3))==8,'unknown transition representation')
            sy=sy.within((4,2,8),lambda m:m.put(3,raw,1))
        fields={f.n for f in sx.fields+sy.fields}
        require(all(sx.all(n)==sy.all(n) for n in fields if n!=2 or number not in reorder),
                'slide record differs outside tested normalizations')
        require(len(x['objects'])==len(y['objects']),'slide object count changed')
        for old,new in zip(x['objects'],y['objects']):
            if old['kind']==new['kind']=='image' and old.get('source_size')!=new.get('source_size'):
                # Only accept the observed reset to an unchanged frame and byte-identical asset.
                g=old['geometry']
                w,h=old['source_size']
                asset=old['assets'].get('image',{})
                require(g and g==new['geometry'] and asset.get('sha256') and old['assets']==new['assets']
                        and not old['mask_id'] and not new['mask_id'] and w>0 and h>0 and g['height']>0
                        and new['source_size']==[g['width'],g['height']]
                        and abs(w/h-g['width']/g['height'])<1e-6,'unexplained image size change')
                new['source_size']=old['source_size']
                pictures.append(number)
    return dict(reordered_definition_slides=reorder,float32_transition_slides=precision,
                image_size_field_slides=pictures)

def compare(source,candidate,*,edits=None,adjustments=None,images=None,assets=None,native=False):
    """Check observed semantics. Direct comparisons additionally require record-level equivalence."""
    graph(source)
    with expected(source,edits,adjustments,images,assets) as baseline:
        replayed=baseline is not source
        left=presentation(baseline,hash_media=True)
        right=presentation(candidate,hash_media=True)
        stats=graph(baseline,left)
        graph(candidate,right)
        require(len(left['slides'])==len(right['slides']),'slide count changed')
        assets,files=resources(baseline,left)
        require((assets,files)==resources(candidate,right),'non-thumbnail data or embedded media changed')
        builds={i for s in left['slides'] for i in s['build_ids']}
        steps={step['id'] for s in left['slides'] for step in s['build_steps']}
        for oid in builds|steps:
            require(oid in candidate.objects and baseline.objects[oid].encode()==candidate.objects[oid].encode(),
                    'build or ordered step record differs')
        if native:
            normal=native_changes(baseline,candidate,left,right)
            for page in [*left['slides'],*left['layouts'].values()]:
                for o in flatten(page['objects']):
                    if o['kind']=='unmodeled':
                        oid=o['id']
                        require(oid in candidate.objects and
                                baseline.objects[oid].encode()==candidate.objects[oid].encode(),
                                'unmodeled drawable changed')
        else:
            normal={}
            if replayed:
                require(source.read('Metadata/DocumentIdentifier')!=candidate.read('Metadata/DocumentIdentifier'),
                        'direct edit reused source document identity')
                same_direct(baseline,candidate)
            else:
                same_repack(baseline,candidate)
        for name in ('size_points','slides','layouts','layout_catalog','styles'):
            require(left[name]==right[name],'unexpected difference in '+name)
        return dict(mode='native-model' if native else 'direct-records',modeled_content_matches=True,
                    replayed_operations=len(edits or adjustments or images or []),slides=stats['slides'],
                    transitions=sum(s['has_transition'] for s in left['slides']),
                    byte_identical_builds=len(builds),byte_identical_steps=len(steps),
                    non_thumbnail_data_members=len(files),ordered_steps_match=True,
                    native_normalizations=normal,
                    payload_changes_by_kind=payload_counts(baseline,candidate))
