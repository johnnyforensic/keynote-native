# SPDX-License-Identifier: MPL-2.0
"""Compare a native Keynote PDF export with the decoded document. Local macOS only."""
from __future__ import annotations
from collections import Counter
import json
import math
from pathlib import Path
import subprocess
import sys
import unicodedata
from .effects import EFFECTS
from .read import presentation
from .verify import graph, require
from .wire import FormatError, Message, scalar

def normalized(text):
    return ''.join(unicodedata.normalize('NFKC',text).replace('\ufffc','').replace('•','').split())

def frames(data,stages=False):
    """Expand simple click steps. Skip layout placeholders and their example strings."""
    for slide in data['slides']:
        if slide['skipped']:
            continue
        fixed=data['layouts'][slide['layout_id']]['objects'] if slide['show_layout_objects'] else []
        objects=[o for o in fixed if o['kind']!='placeholder']+slide['objects']
        require(not any(o['kind'] in ('group','unmodeled','missing') for o in objects),
                'PDF proof requires standalone, recognized objects')
        changes=[]
        hidden=set()
        definitions={b['id']:b for b in slide['builds']}
        if stages:
            require(len(slide['build_steps']) == len(definitions) == len(slide['builds'])
                    and {step.get('build_id') for step in slide['build_steps']} == set(definitions)
                    and len({b.get('target') for b in slide['builds']}) == len(definitions),
                    'unsupported grouped or repeated build')
            for step in slide['build_steps']:
                b=definitions.get(step.get('build_id'))
                require(b and not b.get('unmodeled') and b['delivery']=='All at Once'
                        and b['effect'] in EFFECTS.values() and not step['automatic']
                        and b['type'] in ('In','Out'),'unsupported stage sequence')
                target=b['target']
                require(any(o['id'] == target for o in objects), 'unknown build target')
                if b['effect']==EFFECTS['play']:
                    changes.append((target,'play'))
                elif b['type']=='In':
                    hidden.add(target)
                    changes.append((target,'show'))
                else:
                    changes.append((target,'hide'))
        yield slide['number'],[o for o in objects if o['id'] not in hidden]
        for oid,action in changes:
            if action=='show':hidden.discard(oid)
            elif action=='hide':hidden.add(oid)
            yield slide['number'],[o for o in objects if o['id'] not in hidden]

def contents(items):
    strings=[]
    boxes=[]
    for o in items:
        text=o.get('text') or ''
        if o['kind']=='table':
            require('cells' in o['table'] and all('value' in c for c in o['table']['cells']),
                    'cannot proof undecoded table text')
            # The table title is part of its own frame in a Keynote export.
            title=o['table']['name'] if o['table']['name_visible'] else ''
            require(isinstance(title,str),'missing enabled table title')
            text=title+''.join(str(c['value']).upper() if c['kind']=='boolean' else str(c['value'])
                               for c in o['table']['cells'])
        if not normalized(text):continue
        g=o.get('geometry')
        require(g and g['width'] and g['height'] and g['angle_raw'] in (0,None) and g['flags']==3,
                'PDF proof needs fixed, unrotated frames')
        strings.append(text)
        boxes.append((g['x'],g['y'],g['width'],g['height']))
    return normalized(''.join(strings)),boxes

def verify_pdf(d,path,*,stages=False):
    path=Path(path)
    require(sys.platform=='darwin' and path.is_file() and not path.is_symlink()
            and path.suffix.lower()=='.pdf' and path.stat().st_size<=256*1024**2,
            'use a regular, local Keynote PDF export up to 256 MiB on macOS')
    model=presentation(d)
    graph(d,model)
    expected=list(frames(model,stages))
    require(0<len(expected)<=1000,'unsupported visible page count')
    helper=Path(__file__).with_name('pdf_text.swift')
    try:
        p=subprocess.run(['/usr/bin/swift',str(helper),str(path.resolve()),str(len(expected))],
                         stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180)
    except subprocess.TimeoutExpired:
        raise FormatError('PDF inspection timed out') from None
    require(p.returncode==0,'check Swift tools, an unlocked export, page count, and stage settings')
    actual=[json.loads(row) for row in p.stdout.splitlines()]
    return verify_pages(model['size_points'], expected, actual, stages=stages, deck=d)


def _rectangle(rect):
    return (len(rect) == 4 and all(type(x) in (int, float) and math.isfinite(x) for x in rect)
            and min(rect[2:]) > 0)


def _table_regions(deck, table, box, where):
    """Use measured row and column headers, never assume equal-sized cells."""
    require(deck is not None and not table['name_visible'],
            f'PDF table proof requires fixed cells with the title hidden on {where}')
    store = deck.body(table['model_id'], 6001).sub(4)

    def edges(header, count, start, extent):
        parts = list(map(Message, deck.body(header, 6006).all(2)))
        require(len(parts) == count, f'table header count differs on {where}')
        points = [start]
        for index, part in enumerate(parts):
            length = scalar(part.get(2))
            require(part.get(1) == index and length and math.isfinite(length) and length > 0,
                    f'unsupported automatic table geometry on {where}')
            points.append(points[-1] + length)
        require(abs(points[-1] - start - extent) <= 1.1, f'unknown table bounds on {where}')
        return points

    x, y, w, h = box
    xs = edges(store.rid(2), table['columns'], x, w)
    ys = edges(store.sub(1).rid(2), table['rows'], y, h)
    for cell in table['cells']:
        r, c = cell['row'], cell['column']
        require(0 < c < len(xs) and 0 < r < len(ys), f'cell outside table on {where}')
        value = str(cell['value'])
        text = normalized(value.upper() if cell['kind'] == 'boolean' else value)
        if text:
            bounds = (xs[c-1], ys[r-1], xs[c] - xs[c-1], ys[r] - ys[r-1])
            yield text, bounds, f'{where}, cell ({r},{c})'


def _regions(deck, objects, label):
    boxes, regions = [], []
    for i, obj in enumerate(objects, 1):
        text, bounds = contents([obj])
        if not text:
            continue
        where = f'{label}, object {i}'
        box, = bounds
        require(_rectangle(box), f'invalid text geometry on {where}')
        boxes.append(box)
        if obj['kind'] == 'table':
            regions.extend(_table_regions(deck, obj['table'], box, where))
        else:
            regions.append((text, box, where))
    return boxes, regions


def _line_text(hits):
    """Reconstruct horizontal lines within one frame from selection centers."""
    lines = []
    for cx, cy, height, part in sorted(hits, key=lambda h: h[1]):
        if not lines or cy - lines[-1][0] > .35 * min(height, lines[-1][1]):
            lines.append((cy, height, []))
        lines[-1][2].append((cx, part))
    # The stable sort retains source order inside a single ligature.
    return normalized(''.join(part for _, _, line in lines
                              for _, part in sorted(line, key=lambda g: g[0])))


def _match_ranges(page, regions, label):
    """Assign each non-ignorable occurrence to exactly one page-local region."""
    assigned = [[] for _ in regions]
    source = []
    for part, *rect in page['ranges']:
        require(isinstance(part, str) and part and _rectangle(rect), f'invalid PDF selection on {label}')
        source.append(part)
        if not normalized(part):
            continue
        x, y, w, h = rect
        cx, cy = x + w / 2, y + h / 2
        # Selection advances include font leading. The independent ink-bounds
        # test below retains the original one-point tolerance on every edge.
        owners = [i for i, (_, (l, top, bw, bh), _) in enumerate(regions)
                  if l <= cx < l + bw and top <= cy < top + bh]
        require(len(owners) == 1, f'unassigned or ambiguous PDF text position on {label}')
        assigned[owners[0]].append((cx, cy, h, part))
    source_text = normalized(''.join(source))
    require(source_text == normalized(page['text']), f'incomplete PDF selection coverage on {label}')
    for (wanted, _, where), hits in zip(regions, assigned, strict=True):
        require(hits and _line_text(hits) == wanted, f'visible text or position differs on {where}')
    return source_text != ''.join(text for text, _, _ in regions)


def _ink(page, boxes, objects, label):
    """Retain raw glyph overflow checks independently of text extraction order."""
    media = [[o['geometry'][k] for k in ('x', 'y', 'width', 'height')] for o in objects
             if o['kind'] in ('image', 'movie', 'web_video') and o.get('geometry')]
    seen = set()
    images = points = 0
    for rect in page['bounds']:
        require(_rectangle(rect), f'invalid glyph bounds on {label}')
        if any(all(v is not None and abs(v-z) < 1 for v, z in zip(area, rect)) for area in media):
            images += 1
            continue
        x, y, w, h = rect
        owners = [i for i, (l, top, bw, bh) in enumerate(boxes)
                  if l-1 <= x and x+w <= l+bw+1 and top-1 <= y and y+h <= top+bh+1]
        require(owners and x >= -1 and y >= -1 and x+w <= page['size'][0]+1 and y+h <= page['size'][1]+1,
                f'glyph outside expected text frames on {label}')
        seen.update(owners)
        points += 1
    require(len(seen) == len(boxes), f'text frame lacks a visible glyph on {label}')
    return points, images


def verify_pages(size, expected, actual, *, stages=False, deck=None):
    """Compare each ordered slide/build page without inferring accessibility order."""
    require(0 < len(expected) == len(actual) <= 1000, 'unexpected PDF page count')
    tested = points = images = gaps = regions_checked = 0
    stage = Counter()
    mapping, reordered, equivalent = [], [], {}
    for index, ((n, objects), page) in enumerate(zip(expected, actual, strict=True), 1):
        step = stage[n] if stages else None
        stage[n] += 1
        label = f'slide {n}, PDF page {index}' + (f', step {step}' if stages else '')
        require(page.get('page') == index, f'PDF page index differs on {label}')
        require(len(size) == len(page['size']) == 2 and
                all(abs(x-y) < .01 for x, y in zip(size, page['size'])), f'page size changed on {label}')
        boxes, regions = _regions(deck, objects, label)
        require((len(page['ranges']) + len(page['bounds'])) * max(1, len(regions), len(objects)) <= 25000000,
                f'PDF geometry comparison limit exceeded on {label}')
        if _match_ranges(page, regions, label):
            reordered.append(index)
        p, i = _ink(page, boxes, objects, label)
        points += p
        images += i
        gaps += page['blank_gaps']
        tested += len(boxes)
        regions_checked += len(regions)
        mapping.append(dict(pdf_page=index, slide=n, step=step))
        # Text-identical stages can differ in artwork, playback or animation.
        signature = tuple(sorted((box, text) for text, box, _ in regions))
        equivalent.setdefault(signature, []).append(index)
    return dict(pdf_pages=len(expected), stages=stages, dimensions_match=True, normalized_text_match=True,
                text_positions_match=True, text_frames_checked=tested, text_regions_checked=regions_checked,
                glyph_bounds_checked=points, matching_media_rectangles=images, blank_horizontal_gaps=gaps,
                extraction_order_changed_pages=reordered, accessibility_order_checked=False, page_map=mapping,
                text_equivalent_pages=[pages for pages in equivalent.values() if len(pages) > 1])
