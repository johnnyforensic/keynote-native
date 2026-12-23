# SPDX-License-Identifier: MPL-2.0
"""Read scalar values in the observed TST version-5 storage layout.

Report individual unsupported records instead of inferring display strings. A decimal
is an exact JSON string. Values are stored values and can be cached formula results.
"""
from collections import Counter
from decimal import Decimal
from struct import unpack_from, iter_unpack
from .wire import FormatError, Message

def _decimal(payload):
    n=int.from_bytes(payload,'little')
    coefficient=n & ((1<<113)-1)
    exponent=((n>>113)&0x3fff)-6176
    if exponent < -6176 or exponent > 6111 or coefficient>=10**34:
        raise FormatError("non-canonical or special decimal")
    digits=tuple(int(i) for i in str(coefficient))
    return str(Decimal((n>>127,digits,exponent)))

def scalar_cell(buf,strings):
    if not buf:
        return {'kind':'empty'}
    if len(buf)<12 or buf[0]!=5:
        return {'kind':'unmodeled','reason':'cell version'}
    typ=buf[1]
    flags=unpack_from('<I',buf,8)[0]
    value_flags=flags&31
    if typ==0 and value_flags==0:
        return {'kind':'empty'}
    if typ==3 and value_flags==8 and len(buf)>=16:
        key=unpack_from('<I',buf,12)[0]
        if key in strings:
            return {'kind':'string','value':strings[key]}
    if typ==2 and value_flags==1 and len(buf)>=28:
        try:
            return {'kind':'decimal','value':_decimal(buf[12:28])}
        except FormatError:
            pass
    if typ==6 and value_flags==2 and len(buf)>=20:
        n=unpack_from('<d',buf,12)[0]
        if n in (0,1):
            return {'kind':'boolean','value':bool(n)}
    return {'kind':'unmodeled','cell_type':typ,'value_flags':value_flags}

def table_values(d,model):
    store=model.sub(4)
    tile_store=store.sub(3)
    string_table=d.body(store.rid(4),6005)
    if string_table.get(1)!=1:
        raise FormatError('expected a string table')
    strings={e.get(1):e.string(3) for e in map(Message,string_table.all(3)) if e.get(3) is not None}
    nrows,ncols=model.get(6),model.get(7)
    if not 0<nrows<=1000000 or not 0<ncols<=1024:
        raise FormatError('table dimensions exceed limits')
    stride=tile_store.get(2,256)
    if not isinstance(stride,int) or stride<=0:
        raise FormatError('invalid tile stride')
    cells=[]
    seen=set()
    for loc in map(Message,tile_store.all(1)):
        tile=d.body(loc.rid(2),6002)
        if tile.get(6)!=5 or loc.get(1)!=0 or nrows>stride:
            raise FormatError('only single-tile version 5 tables are decoded')
        for raw in tile.all(5):
            row=Message(raw)
            index=row.get(1)
            content,starts=row.get(6),row.get(7)
            if (not isinstance(index,int) or index>=nrows or not isinstance(starts,bytes)
                    or len(starts)%2 or not isinstance(content,bytes)):
                raise FormatError('malformed row data')
            scale=4 if row.get(8) else 1
            offsets=[(c,pos*scale) for c,(pos,) in enumerate(iter_unpack('<H',starts)) if pos!=65535]
            if len(offsets)!=row.get(2):
                raise FormatError('row count does not match nonempty offsets')
            for i,(col,start) in enumerate(offsets):
                end=offsets[i+1][1] if i+1<len(offsets) else len(content)
                if col>=ncols or not 0<=start<end<=len(content) or (index,col) in seen:
                    raise FormatError('invalid cell boundary')
                seen.add((index,col))
                item=scalar_cell(content[start:end],strings)
                if item['kind']!='empty':
                    cells.append({'row':index+1,'column':col+1,**item})
                if len(cells)>100000:
                    raise FormatError('table cell limit exceeded')
    return sorted(cells,key=lambda item:(item['row'],item['column']))


# Only the fixed 5 x 4 authoring profile uses this stricter check. The general
# reader above can still report scalar values in tables with other formats.
_FORMAT_KIND = {260: 'string', 256: 'decimal', 1: 'boolean'}
# version-5 scalar tag, storage flags, style ID and encoded cell length
_CELL = {'string': (3, 0x21008, 5, 24), 'decimal': (2, 0x3001, 1, 36),
         'boolean': (6, 0x41002, 6, 28)}


def _one(message, field):
    values = message.all(field)
    if len(values) != 1:
        raise FormatError('missing or repeated table field')
    return values[0]


def _format_map(formats, complete):
    """Resolve semantic format codes separately from this document's local IDs."""
    if _one(formats, 1) != 2:
        raise FormatError('expected a table format list')
    mapping, counts = {}, {}
    for entry in map(Message, formats.all(3)):
        index = _one(entry, 1)
        code = _one(Message(_one(entry, 6)), 1)
        kind = _FORMAT_KIND.get(code)
        uses = _one(entry, 2)
        if (kind is None or kind in mapping or index in counts
                or type(uses) is not int or not 1 <= uses <= 20):
            raise FormatError('unknown or duplicate table format, ID or invalid count')
        # Both observed assignments keep Boolean at 3. Text and numbers
        # exchange 1 and 2, even within a single app build.
        if index not in ((3,) if kind == 'boolean' else (1, 2)):
            raise FormatError('unsupported table format ID for ' + kind)
        mapping[kind] = index
        counts[index] = uses
    if 'string' not in mapping or (complete and len(mapping) != 3):
        raise FormatError('incomplete table format map')
    return mapping, counts


def verified_table_formats(d, table, *, setup=False):
    """Check typed scalar storage, style and format references against the tile."""
    store = d.body(table['model_id'], 6001).sub(4)
    formats_id = _one(Message(_one(store, 22)), 1)
    mapping, declared = _format_map(d.body(formats_id, 6005), setup)
    tile_ref = _one(Message(_one(store.sub(3), 1)), 2)
    tile = d.body(_one(Message(tile_ref), 1), 6002)
    rows = tile.all(5)
    if len(rows) != 5 or _one(tile, 6) != 5 or 'cells' not in table:
        raise FormatError('expected a decoded five-row version-5 table')
    cells = {(c['row'], c['column']): c['kind'] for c in table['cells']}
    if len(cells) != len(table['cells']):
        raise FormatError('duplicate table cell coordinate')
    actual = Counter()
    strings = Counter()
    for r, row in enumerate(map(Message, rows)):
        offsets, data = _one(row, 7), _one(row, 6)
        if (_one(row, 1) != r or _one(row, 5) != 5 or row.get(8)
                or not isinstance(offsets, bytes) or len(offsets) % 2 or not 8 <= len(offsets) <= 510
                or not isinstance(data, bytes)):
            raise FormatError('unsupported table row storage')
        starts = [(c, offset) for c, (offset,) in enumerate(iter_unpack('<H', offsets), 1)
                  if offset != 65535]
        if (not starts or starts[0][1] != 0 or starts[-1][0] > 4 or len(starts) != _one(row, 2)
                or (setup and len(starts) != 4)):
            raise FormatError('invalid table cell offsets or counts')
        for i, (col, lo) in enumerate(starts):
            hi = starts[i+1][1] if i+1 < len(starts) else len(data)
            kind = cells.pop((r+1, col), None)
            if kind not in mapping:
                raise FormatError('missing format for decoded table cell')
            tag, flags, style, size = _CELL[kind]
            if (hi - lo != size or hi > len(data)
                    or unpack_from('<BBHII', data, lo) != (5, tag, 0, 0, flags)
                    or unpack_from('<II', data, hi-8) != (style, mapping[kind])):
                raise FormatError(f'table type, style or format mismatch at ({r+1},{col})')
            actual[mapping[kind]] += 1
            if kind == 'string':
                strings[unpack_from('<I', data, lo+12)[0]] += 1
    if cells or dict(actual) != declared:
        raise FormatError('table format usage mismatch')
    entries = d.body(store.rid(4), 6005)
    for entry in map(Message, entries.all(3)):
        key = _one(entry, 1)
        if (key not in strings or _one(entry, 2) != strings.pop(key)
                or not isinstance(_one(entry, 3), bytes)):
            raise FormatError('invalid table string reference or usage')
    if strings:
        raise FormatError('missing table string reference')
    return mapping
