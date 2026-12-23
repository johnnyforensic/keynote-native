# SPDX-License-Identifier: MPL-2.0
"""Produce a private, readable UTF-8 transcript without fetching linked resources."""
from __future__ import annotations
from .read import flatten

def outline(data,*,notes=False,ids=False,layouts=False):
    def sid(item):
        return f" [storage {item['storage_id']}]" if ids and item.get('storage_id') else ''
    lines=[f"{len(data['slides'])} slides · {data['size_points'][0]:g} × {data['size_points'][1]:g} points",'']
    for page in data['slides']:
        name=f"Slide {page['number']}"
        if page['skipped']:
            name+=' (skipped)'
        if page['layout']:
            name+=' · '+page['layout']
        if ids:
            name+=f" [slide {page['id']}]"
        lines.extend([name,'─'*min(72,len(name))])
        if layouts and page['show_layout_objects']:
            inherited=data['layouts'].get(page['layout_id'],{}).get('objects',[])
            for item in flatten(inherited):
                if item['kind']=='placeholder':
                    continue
                value=(item.get('text') or item.get('accessibility_description') or '').replace('\ufffc','')
                if value.strip():
                    lines.extend(['Layout'+sid(item),value,''])
        for item in flatten(page['objects']):
            text=(item.get('text') or '').replace('\ufffc','')
            kind=item['kind']
            tag=f" [object {item['id']}]" if ids else ''
            if text.strip():
                label={'title':'Title','body':'Body'}.get(item.get('role'),'Text')
                lines.append(label+tag+sid(item))
                lines.append(text)
                lines.append('')
            elif kind in ('image','movie','audio','web_video'):
                alt=item.get('accessibility_description')
                lines.append(kind.replace('_',' ').title()+tag+(' · '+alt if alt else ''))
                lines.append('')
            elif kind=='table':
                t=item['table']
                lines.append('Table'+tag)
                if 'cells' in t and t.get('rows',0)*t.get('columns',0)<=10000:
                    cells={(c['row'],c['column']):str(c.get('value','[unsupported cell]')) for c in t['cells']}
                    for r in range(1,t['rows']+1):
                        lines.append('  |  '.join(cells.get((r,c),'') for c in range(1,t['columns']+1)))
                else:
                    lines.append('[Table values unavailable in the transcript]')
                lines.append('')
            elif ids or kind in ('unmodeled','missing'):
                lines.append(kind.title()+tag)
        if notes and page['notes'].get('text'):
            lines.extend(['Presenter notes'+sid(page['notes']),page['notes']['text'],''])
        lines.append('')
    return '\n'.join(lines).rstrip()+'\n'
