# SPDX-License-Identifier: MPL-2.0
"""Advisory review of new composition text boxes using installed native font metrics."""
import json
from pathlib import Path
import subprocess
import sys

from .drawing import typeface
from .wire import FormatError

def items(spec):
    def collect(section, where):
        title=section.get('title')
        body=section.get('body')
        controls=[]
        if title: controls.append(('title',{'bold':True,'size':50,**title}))
        if body: controls.append(('body',{'space_before':14,**body,'text':'\n'.join(body['items'])}))
        for label, obj in controls+[(f'object {i}', o) for i,o in enumerate(section.get('objects',[]),1)]:
            if not obj or (label not in ('title','body') and obj.get('type') not in ('text','rect','ellipse','polygon')):
                continue
            text=obj.get('text','')
            if not isinstance(text,str) or not text.strip(): continue
            box=obj['box']
            yield dict(id=f'{where}, {label}',text=text,face=typeface(obj),
                       size=obj.get('size',30 if label in ('title','body') or obj.get('type')=='text' else 22),
                       width=max(1,box[2]-(obj.get('size',30) if label=='body' else 0)),height=box[3],spaceBefore=obj.get('space_before',0))
    for i,s in enumerate(spec.get('slides',[]),1):
        yield from collect(s,f'slide {i}')
    for i,s in enumerate(spec.get('layouts',[]),1):
        yield from collect(s,f'layout {i}')

def review_text(spec):
    if sys.platform!='darwin': raise FormatError('text fit review requires macOS Core Text')
    requests=list(items(spec))
    helper=Path(__file__).with_name('text_fit.swift')
    try:
        response=subprocess.run(['/usr/bin/swift',str(helper)],input=json.dumps(requests).encode(),
                                stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=120)
        results=json.loads(response.stdout)
    except (subprocess.SubprocessError,OSError,ValueError):
        raise FormatError('native font metrics unavailable; check Swift and installed fonts') from None
    if len(results)!=len(requests): raise FormatError('incomplete font metrics review')
    return dict(text_boxes_checked=len(results),tight_boxes=[r for r in results if r['status']=='tight'],
                unavailable_fonts=[r['id'] for r in results if r['status']=='font-unavailable'],
                advisory='Conservative estimate, not native render proof. Enlarge or reflow; inspect actual export, including descenders.')
