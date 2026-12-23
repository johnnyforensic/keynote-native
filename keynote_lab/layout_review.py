# SPDX-License-Identifier: MPL-2.0
"""Opt-in hints from fixed object frames. No rendering, structural verdict or edits."""
from __future__ import annotations
from collections import Counter
from dataclasses import dataclass
from itertools import combinations
from math import isfinite

from .proof import frames
from .wire import FormatError

# Bound pairwise work even for an imported deck with very dense slides.
MAX_FRAMES = 256
MAX_PAIRS = 500_000
MAX_WARNINGS = 200
MAX_EXAMPLES = 20


@dataclass(frozen=True)
class Frame:
    oid: int
    kind: str
    role: str | None
    layer: str
    box: tuple
    content: bool
    built: bool

    def describe(self):
        return dict(id=self.oid, kind=self.kind, role=self.role, layer=self.layer,
                    box=[round(v, 2) for v in self.box], build_target=self.built)


def _number(v):
    return type(v) in (int, float) and isfinite(v) and abs(v) <= 10_000_000


def _collect(page, layout, excluded):
    targets = {b.get('target') for b in page['builds']}
    for layer, objects in (('layout', layout), ('slide', page['objects'])):
        for obj in objects:
            kind = obj['kind']
            if layer == 'layout' and kind == 'placeholder':
                continue  # Master example strings are not rendered content.
            if kind not in ('placeholder', 'textbox', 'shape', 'image', 'movie', 'web_video', 'table'):
                excluded['other_kinds'] += 1
                continue
            content = kind == 'table' or bool((obj.get('text') or '').strip())
            if not content and kind in ('placeholder', 'textbox'):
                excluded['empty_text'] += 1
                continue
            g = obj.get('geometry') or {}
            box = tuple(g.get(k) for k in ('x', 'y', 'width', 'height'))
            if (g.get('flags') != 3 or g.get('angle_raw') not in (None, 0) or obj.get('mask_id')
                    or not all(map(_number, box)) or min(box[2:]) <= 0):
                excluded['unsupported_geometry'] += 1
                continue
            yield Frame(obj['id'], kind, obj.get('role'), layer, box, content, obj['id'] in targets)


def _stages(model, page):
    """Return visibility masks only when the existing simple click model applies."""
    builds = page['builds']
    ids = {b['id'] for b in builds}
    if (not 0 < len(builds) <= 64 or len(ids) != len(builds)
            or (page['show_layout_objects'] and page['layout_id'] not in model['layouts'])
            or len({b.get('target') for b in builds}) != len(builds)
            or ids != {s.get('build_id') for s in page['build_steps']}):
        return {}
    visible = Counter()
    try:
        for i, (_, items) in enumerate(frames({'slides': [page], 'layouts': model['layouts']}, True)):
            for item in items:
                visible[item['id']] |= 1 << i
    except FormatError:
        return {}
    return visible


def _intersection(a, b, stages):
    # Objects follow the decoded back-to-front order, with layout art first.
    x, y, w, h = a.box
    u, v, p, q = b.box
    dx = min(x + w, u + p) - max(x, u)
    dy = min(y + h, v + q) - max(y, v)
    if min(dx, dy) <= 2:
        return
    share = dx * dy / min(w * h, p * q)
    if share < .1:
        return
    graphic = b if a.content else a
    content_area = w * h if a.content else p * q
    if a.oid in stages and b.oid in stages and not (stages[a.oid] & stages[b.oid]):
        code = 'separate_click_stages'
    elif not (a.content or b.content):
        code = 'graphic_layers'
    elif not a.content and b.content and dx >= p - 1 and dy >= q - 1:
        code = 'content_on_backing'
    elif a.content and b.content and share < .25:
        # Padding around adjacent lines can intersect even when glyphs do not.
        code = 'shallow_frame_contact'
    elif (a.content != b.content and graphic.kind == 'shape'
          and (min(graphic.box[2:]) <= 4 or dx * dy < .02 * content_area)):
        code = 'small_graphic_contact'
    else:
        code = 'overlap'
    return code, dict(intersection_pt=[round(dx, 2), round(dy, 2)],
                      smaller_frame_percent=round(100 * share, 1))


def _drift(a, boxes, axis):
    """Single out a near miss only with two or more consistent peers."""
    b = a.box
    peers = [p for p in boxes if p != a and not p.built and p.layer == a.layer
             and (p.kind, p.role, p.content) == (a.kind, a.role, a.content)
             and abs(p.box[axis] - b[axis]) <= 8
             and all(abs(p.box[i] - b[i]) <= .05 * b[i] for i in (2, 3))]
    if len(peers) < 2:
        return
    along = 1 - axis
    lanes = sorted((p.box[along], p.box[along] + p.box[along + 2]) for p in [a, *peers])
    if any(x[1] > y[0] for x, y in zip(lanes, lanes[1:])):
        return
    starts = [p.box[axis] for p in peers]
    guide = sum(starts) / len(starts)
    delta = b[axis] - guide
    if max(starts) - min(starts) > 1 or abs(delta) < 3:
        return
    # A center or trailing alignment can explain unequal leading edges.
    if any(all(abs(b[axis] - p.box[axis] + k * (b[axis+2] - p.box[axis+2])) <= 1
               for p in peers) for k in (.5, 1)):
        return
    return peers, dict(edge=('left', 'top')[axis], guide_pt=round(guide, 2), offset_pt=round(delta, 2))


def review_layout(model):
    """Advisory geometry only. Keep slide text, file names and notes out of JSON."""
    width, height = model['size_points']
    if not all(_number(v) and v > 0 for v in (width, height)):
        raise FormatError('layout review requires a known positive slide size')
    warnings, examples, omitted = [], [], []
    unresolved_layouts, unresolved_builds = [], []
    excluded, counts, context = Counter(), Counter(), Counter()
    reviewed = skipped = total = pairs = 0

    sampled = set()

    def record(code, items, **detail):
        advisory = code in ('overlap', 'alignment', 'off_canvas')
        bucket, limit = (warnings, MAX_WARNINGS) if advisory else (examples, MAX_EXAMPLES)
        (counts if advisory else context)[code] += 1
        key = (page['number'], code)
        if len(bucket) < limit and (advisory or key not in sampled):
            sampled.add(key)
            bucket.append(dict(slide=page['number'], code=code,
                               objects=[x.describe() for x in items], **detail))

    for page in model['slides']:
        if page['skipped']:
            skipped += 1
            continue
        layout = []
        if page['show_layout_objects']:
            master = model['layouts'].get(page['layout_id'])
            if master is None:
                unresolved_layouts.append(page['number'])
            else:
                layout = master['objects']
        boxes = list(_collect(page, layout, excluded))
        work = len(boxes) * (len(boxes) - 1) // 2
        if len(boxes) > MAX_FRAMES or pairs + work > MAX_PAIRS:
            omitted.append(page['number'])
            continue
        pairs += work
        total += len(boxes)
        reviewed += 1
        stages = _stages(model, page)
        if page['builds'] and not stages:
            unresolved_builds.append(page['number'])
        for a, b in combinations(boxes, 2):
            result = _intersection(a, b, stages)
            if result:
                code, detail = result
                record(code, [a, b], **detail)
        for a in boxes:
            x, y, w, h = a.box
            if a.content:
                distances = dict(left=-x, top=-y, right=x + w - width, bottom=y + h - height)
                overflow = {k: round(v, 2) for k, v in distances.items() if v > 2}
                if overflow:
                    record('off_canvas', [a], overflow_pt=overflow)
            if not a.built and (a.content or a.kind == 'image'):
                for axis in (0, 1):
                    drift = _drift(a, boxes, axis)
                    if drift:
                        peers, detail = drift
                        record('alignment', [a, *peers[:2]], reference_count=len(peers), **detail)

    summary = dict(advisory_only=True, slides_reviewed=reviewed, skipped_slides=skipped,
                   omitted_slides=omitted, frames_reviewed=total, excluded_frames=dict(excluded),
                   unresolved_layout_slides=unresolved_layouts, unresolved_build_slides=unresolved_builds,
                   warning_counts=dict(counts),
                   warnings_not_shown=sum(counts.values()) - len(warnings),
                   context_counts=dict(context), contexts_not_shown=sum(context.values()) - len(examples))
    return dict(summary=summary, size_points=[width, height], warnings=warnings, context_examples=examples,
                guidance='Inspect frames and each build in Keynote. Geometry alone cannot certify visual quality.')
