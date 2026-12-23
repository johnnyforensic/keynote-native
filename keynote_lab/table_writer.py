# SPDX-License-Identifier: MPL-2.0
"""One 5×4 native table using a locally created calculation graph.

Rebuild populated cells, offsets, string storage, usage counts and both headers.
The fixed setup grid establishes the type, style and format indexes.
"""
from __future__ import annotations
from collections import Counter
from decimal import Decimal
import struct
from .wire import Message, FormatError, encode_records, field, ref
from .write import plain_text
from .drawing import point
from .verify import require
from .tables import verified_table_formats

SETUP = [
    ["Area", "Depth", "Minute", "Ready"],
    ["North", "1", "10", "A"],
    ["South", "2", "20", "B"],
    ["East", "3", "30", True],
    ["North", "4", "40", False],
]

class TableBindings:
    def __init__(self,d,page):
        require(page['layout']=='Title & Bullets' and len(d.of_kind(4000))==1,
                'use a third Title & Bullets slide and the table in docs/SETUP.md')
        tables=[o for o in page['objects'] if o['kind']=='table']
        require(len(tables)==1,'paste the setup grid onto the canvas of slide 3')
        grid=tables[0]['table']
        require((grid['rows'],grid['columns'],grid['header_rows'])==(5,4,1)
                and len(grid.get('cells',[]))==20,'expected a native 5×4 setup grid with one header row')
        cells={(c['row'],c['column']):(c.get('kind'),c.get('value')) for c in grid['cells']}
        for i,row in enumerate(SETUP,1):
            for j,value in enumerate(row,1):
                kind='boolean' if type(value) is bool else 'decimal' if (i>1 and j in (2,3)) else 'string'
                require(cells.get((i,j))==(kind,value),'use the exact setup grid with native numeric and Boolean cells')
        self.engine=d.of_kind(4000)[0].oid
        self.previous=page['id']
        self.drawable=tables[0]['id']
        self.model=d.body(self.drawable,6000).rid(2)
        require(d.location[self.engine]==d.location[self.drawable]==d.location[self.model],
                'unexpected table component')
        store=d.body(self.model,6001).sub(4)
        self.tile=store.sub(3,1).rid(2)
        self.strings=store.rid(4)
        self.formats=store.rid(22)
        self.row_header=store.sub(1).rid(2)
        self.column_header=store.rid(2)
        self.format_ids=verified_table_formats(d,grid,setup=True)
        require(len(d.body(self.row_header,6006).all(2))==5 and
                len(d.body(self.column_header,6006).all(2))==4,'unexpected grid headers')

def decimal_bytes(num):
    """Encode a bounded, finite subset of the little-endian decimal128 BID layout."""
    x=Decimal(str(num))
    if not x.is_finite() or abs(x)>Decimal('1e100'):
        raise FormatError('use a finite table number in range')
    sign,digits,exponent=x.as_tuple()
    if not -100<=exponent<=100 or len(digits)>34:
        raise FormatError('unsupported table precision or exponent')
    coefficient=int(''.join(map(str,digits)))
    return ((sign<<127)|((exponent+6176)<<113)|coefficient).to_bytes(16,'little')

def validate_grid(grid):
    if (not isinstance(grid,list) or len(grid)!=5 or
            any(not isinstance(row,list) or len(row)!=4 for row in grid)):
        raise FormatError('this table prototype requires 5 rows by 4 columns including the heading row')
    if any(not isinstance(x,str) or not x.strip() for x in grid[0]):
        raise FormatError('use four nonempty text column headings')
    if any(all(x is None for x in row) for row in grid):
        raise FormatError('each row needs a value')
    for row in grid:
        for x in row:
            if isinstance(x,str):
                plain_text(x)
                if not x or '\n' in x or len(x)>1024:
                    raise FormatError('use single-line table text or null for a blank')
            elif type(x) in (float,int):
                decimal_bytes(x)
            elif x is not None and not isinstance(x,bool):
                raise FormatError('cells accept text, numbers, booleans or null')

def materialize(d,bindings,sid,grid,box):
    validate_grid(grid)
    x,y,w,h=box
    if w<=1 or h<=1:
        raise FormatError('table has no content area')
    table=d.body(bindings.drawable,6000)
    model=d.body(bindings.model,6001)
    original=d.body(bindings.tile,6002)
    formats=d.body(bindings.formats,6005)
    strings=d.body(bindings.strings,6005)
    if (table.sub(1).rid(2)!=bindings.previous or table.rid(2)!=bindings.model or
            model.sub(4,3,1).rid(2)!=bindings.tile or (model.get(6),model.get(7))!=(5,4)):
        raise FormatError('unexpected table graph')
    entries={}
    uses=Counter()
    formats_used=Counter()
    def cell(value):
        if isinstance(value,str):
            index=entries.setdefault(value,len(entries)+1)
            uses[index]+=1
            fmt=bindings.format_ids['string']
            typ,flags,data,style=3,0x21008,struct.pack('<I',index),5
        elif type(value) is bool:
            fmt=bindings.format_ids['boolean']
            typ,flags,data,style=6,0x41002,struct.pack('<d',int(value)),6
        else:
            fmt=bindings.format_ids['decimal']
            typ,flags,data,style=2,0x3001,decimal_bytes(value),1
        formats_used[fmt]+=1
        return struct.pack('<BBHII',5,typ,0,0,flags)+data+struct.pack('<II',style,fmt)
    rows=[]
    for i,(raw,values) in enumerate(zip(original.all(5),grid,strict=True)):
        row=Message(raw)
        if row.get(1)!=i or row.get(5)!=5 or row.get(8):
            raise FormatError('unexpected row storage')
        legacy=bytearray()
        actual=bytearray()
        low=[65535]*255
        high=[65535]*255
        count=0
        for column,value in enumerate(values):
            if value is None:
                continue
            low[column]=len(legacy)
            high[column]=len(actual)
            legacy.extend(b'\x04'+b'\x00'*11)
            actual.extend(cell(value))
            count+=1
        rows.append(row.put(2,count).put(3,bytes(legacy)).put(4,struct.pack('<255H',*low))
                       .put(6,bytes(actual)).put(7,struct.pack('<255H',*high)))
    # An automatic title sits above the grid and consumes extra height.
    # Keep the editable model name but make the requested box the entire grid.
    updated={bindings.model:model.put(22,0)}
    updated[bindings.tile]=original.replace(5,rows)
    updated[bindings.strings]=strings.put(2,len(entries)+1).replace(3,[
        ref(index)+field(2,uses[index])+field(3,label) for label,index in entries.items()])
    updated[bindings.formats]=formats.replace(3,[
        f.put(2,formats_used[f.get(1)]) for f in map(Message,formats.all(3)) if formats_used[f.get(1)]])
    def sized(oid,dims,extent):
        header=d.body(oid,6006)
        lengths=[sum(v is not None for v in row)for row in dims]
        parts=[Message(r).put(2,(extent-1)/len(lengths),5).put(4,n)
               for r,n in zip(header.all(2),lengths,strict=True)]
        updated[oid]=header.replace(2,parts)
    sized(bindings.row_header,grid,h)
    sized(bindings.column_header,zip(*grid),w)
    table=table.within((1,1),lambda g:g.put(1,point(x,y)).put(2,point(w,h)).put(3,3))
    updated[bindings.drawable]=table.within((1,),lambda m:m.put(2,ref(sid)))
    result={}
    for name in {d.location[i] for i in updated}:
        result[name]=encode_records(r.changed(updated[r.oid]) if r.oid in updated else r
                                    for r in d.components[name])
    return result

def reparent(component,previous,sid):
    links=[v for v in component.all(6) if Message(v).get(1)!=previous]
    if len(links)+1!=len(component.all(6)):
        raise FormatError('unexpected calculation engine links')
    return component.replace(6,links+[ref(sid)+field(3,1)])
