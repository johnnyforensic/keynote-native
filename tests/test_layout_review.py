# SPDX-License-Identifier: MPL-2.0
"""Synthetic frame controls plus local, directly authored Keynote files."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from keynote_lab.__main__ import main, parser, run
from keynote_lab.bootstrap import slot
from keynote_lab.create import create
from keynote_lab.effects import EFFECTS
from keynote_lab.layout_review import MAX_FRAMES, MAX_WARNINGS, review_layout
from keynote_lab.wire import FormatError


def item(i, x=20, y=20, w=100, h=40, kind='textbox', **extra):
    return dict(id=i, kind=kind, text='Private text' if kind in ('textbox', 'placeholder') else '',
                geometry=dict(x=x, y=y, width=w, height=h, flags=3, angle_raw=0), **extra)


def page(*objects, layout=(), **changes):
    slide = dict(number=1, skipped=False, layout_id=44, show_layout_objects=True,
                 objects=list(objects), builds=[], build_steps=[], notes={'text': 'Private note'})
    slide.update(changes)
    return dict(size_points=[1024, 768], slides=[slide],
                layouts={44: dict(name='Private layout', objects=layout)})


class FrameTests(unittest.TestCase):
    def test_overlapping_text_table_and_image(self):
        for kind in ('textbox', 'table', 'image'):
            model = page(item(1), item(2, 70, 30, kind=kind, hyperlink='Private link'))
            report = review_layout(model)
            self.assertEqual(report['summary']['warning_counts'], {'overlap': 1})
            finding, = report['warnings']
            self.assertEqual(finding['intersection_pt'], [50, 30])
            self.assertEqual(finding['smaller_frame_percent'], 37.5)
            self.assertEqual([o['id'] for o in finding['objects']], [1, 2])
            self.assertNotIn('Private', json.dumps(report))

    def test_background_and_foreground(self):
        art = item(1, 0, 0, 1024, 768, 'image')
        label = item(2)
        r = review_layout(page(art, label))
        self.assertEqual(r['warnings'], [])
        self.assertEqual(r['summary']['context_counts'], {'content_on_backing': 1})
        # A foreground image covering a label needs inspection.
        self.assertEqual(review_layout(page(label, art))['warnings'][0]['code'], 'overlap')
        r = review_layout(page(art, item(2, kind='shape')))
        self.assertEqual(r['summary']['context_counts'], {'graphic_layers': 1})

    def test_edge_contacts_and_thin_rule(self):
        for x in (118, 120, 140):
            self.assertFalse(review_layout(page(item(1), item(2, x)))['context_examples'])
            self.assertFalse(review_layout(page(item(1), item(2, x)))['warnings'])
        r = review_layout(page(item(1), item(2, 20, 52), item(3, 0, 25, 400, 3, 'shape')))
        self.assertFalse(r['warnings'])
        self.assertEqual(r['summary']['context_counts'], {'shallow_frame_contact': 1, 'small_graphic_contact': 1})

    def test_static_layout_and_hidden_master_text(self):
        layout = [item(1, kind='placeholder'), item(2)]
        r = review_layout(page(item(3), layout=layout))
        self.assertEqual(r['summary']['frames_reviewed'], 2)
        self.assertEqual(r['warnings'][0]['objects'][0]['layer'], 'layout')
        self.assertFalse(review_layout(page(item(3), layout=layout, show_layout_objects=False))['warnings'])
        self.assertEqual(review_layout(page(item(3), layout_id=55))['summary']['unresolved_layout_slides'], [1])

    def test_click_handoff_and_concurrent_content(self):
        builds = [dict(id=i, type=t, target=i-10, delivery='All at Once', effect=EFFECTS['dissolve'])
                  for i, t in ((11, 'Out'), (12, 'In'))]
        steps = [dict(build_id=i, automatic=False) for i in (11, 12)]
        model = page(item(1), item(2), builds=builds, build_steps=steps)
        r = review_layout(model)
        self.assertEqual(r['summary']['context_counts'], {'separate_click_stages': 1})
        self.assertFalse(r['warnings'])
        steps.reverse()
        r = review_layout(model)
        self.assertEqual(r['summary']['warning_counts'], {'overlap': 1})
        self.assertTrue(r['warnings'][0]['objects'][0]['build_target'])
        steps.reverse()
        steps[0]['automatic'] = True
        r = review_layout(model)
        self.assertEqual(r['summary']['unresolved_build_slides'], [1])
        self.assertEqual(r['warnings'][0]['code'], 'overlap')

    def test_left_and_top_near_misses(self):
        for objects, edge, offset in (
                ([item(1), item(2, 21, 100), item(3, 26, 200)], 'left', 5.5),
                ([item(1), item(2, 220), item(3, 420, 15)], 'top', -5)):
            r = review_layout(page(*objects))
            w, = r['warnings']
            self.assertEqual((w['code'], w['edge'], w['offset_pt']), ('alignment', edge, offset))
            self.assertEqual([o['id'] for o in w['objects']], [3, 1, 2])
            self.assertEqual(w['guide_pt'], 20.5 if edge == 'left' else 20)

    def test_avoid_guessing_alignment(self):
        for boxes in (
                [item(1), item(2, 24, 100)],  # only one peer
                [item(1), item(2, 20, 100), item(3, 22, 200)],  # minor variation
                [item(1), item(2, 20, 100), item(3, 32, 200)],  # deliberate indent
                [item(1, w=200), item(2, 20, 100, 200), item(3, 24, 200, 192)],  # centered
                [item(1, w=200), item(2, 20, 100, 200), item(3, 25, 200, 195)],  # right aligned
                [item(1), item(2, 20, 100), item(3, 24, 200), item(4, 24, 300)]):  # two rails
            self.assertFalse(review_layout(page(*boxes))['warnings'])

    def test_unsupported_and_off_canvas(self):
        rotated = item(1)
        rotated['geometry']['angle_raw'] = 45
        auto = item(2)
        auto['geometry']['flags'] = 1
        r = review_layout(page(rotated, auto, item(3, kind='group'), item(4, kind='image', mask_id=99),
                               item(5, y=float('nan')), item(6, x=-4), item(7, y=450, x=-1)))
        self.assertEqual(r['summary']['excluded_frames'], {'unsupported_geometry': 4, 'other_kinds': 1})
        self.assertEqual(r['summary']['warning_counts'], {'off_canvas': 1})
        self.assertEqual(r['warnings'][0]['objects'][0]['id'], 6)
        self.assertEqual(r['warnings'][0]['overflow_pt'], {'left': 4})
        bad = page(item(1))
        bad['size_points'] = [None, 768]
        with self.assertRaises(FormatError):
            review_layout(bad)

    def test_limits_are_explicit(self):
        model = page(*(item(i) for i in range(24)))
        model['slides'].append(page(item(1), number=2, skipped=True)['slides'][0])
        model['slides'].append(page(*(item(i) for i in range(MAX_FRAMES+1)), number=3)['slides'][0])
        r = review_layout(model)
        self.assertEqual(r['summary']['slides_reviewed'], 1)
        self.assertEqual(r['summary']['omitted_slides'], [3])
        self.assertEqual(r['summary']['skipped_slides'], 1)
        self.assertEqual(len(r['warnings']), MAX_WARNINGS)
        self.assertEqual(r['summary']['warnings_not_shown'], 276 - MAX_WARNINGS)
        with patch('keynote_lab.layout_review.MAX_PAIRS', 1):
            self.assertEqual(review_layout(model)['summary']['omitted_slides'], [1, 3])


class LocalLayoutTests(unittest.TestCase):
    def exercise(self, size):
        if not slot(size).is_dir():
            self.skipTest('register the corresponding Basic White control to test native frames')
        objects = [dict(type='text', text='Private label', size=22, box=[x, y, 200, 60])
                   for x, y in ((60, 60), (60, 160), (65, 260), (500, 60), (550, 70))]
        spec = dict(size=list(size), slides=[dict(objects=objects, notes='Private notes')])
        cli = parser()
        with TemporaryDirectory() as td:
            source = Path(td)/'Test.key'
            output = Path(td)/'Frames.json'
            create(spec, source)
            before = sha256(source.read_bytes()).digest()
            check = cli.parse_args(['check', str(source)])
            baseline = run(check)
            self.assertTrue(baseline['validated'])
            args = ['review-layout', str(source)]
            console = StringIO()
            with patch('keynote_lab.__main__.os.umask'), redirect_stdout(console):
                self.assertEqual(main(args), 0)
            r = json.loads(console.getvalue())
            self.assertTrue(r['summary']['advisory_only'])
            self.assertEqual(r['summary']['warning_counts'], {'overlap': 1, 'alignment': 1})
            self.assertNotIn('Private', console.getvalue())
            dest = cli.parse_args([*args, '-o', str(output)])
            self.assertEqual(run(dest), r['summary'])
            with self.assertRaises(FileExistsError):
                run(dest)
            self.assertEqual(r, json.loads(output.read_text()))
            self.assertEqual(run(check), baseline)
            self.assertEqual(before, sha256(source.read_bytes()).digest())

    def test_standard(self):
        self.exercise((1024, 768))

    def test_wide(self):
        self.exercise((1920, 1080))
