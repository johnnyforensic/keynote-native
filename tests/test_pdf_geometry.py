# SPDX-License-Identifier: MPL-2.0
"""Page-local PDF position checks. All geometry and PDF controls are synthetic."""
from copy import deepcopy
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from keynote_lab.archive import Deck
from keynote_lab.bootstrap import slot
from keynote_lab.create import create
from keynote_lab.effects import EFFECTS
from keynote_lab.proof import frames, verify_pages, verify_pdf
from keynote_lab.wire import FormatError
from tools.demo import SIZES


def label(i, text, x=25, y=25, w=140, h=50):
    return dict(id=i, kind='textbox', text=text,
                geometry=dict(x=x, y=y, width=w, height=h, flags=3, angle_raw=0))


def page(*runs, index=1):
    # Each tuple contains a string and its on-page origin. Tuple order is the
    # extraction order. Geometry in a run advances eight points per character.
    hits = [[c, x+8*j, y, 7, 13] for text, x, y in runs for j, c in enumerate(text) if not c.isspace()]
    return dict(page=index, text='\n'.join(text for text, _, _ in runs), size=[500, 300], blank_gaps=0,
                ranges=hits, bounds=[r[1:] for r in hits])


def proof(objects, actual):
    return verify_pages([500, 300], [(1, objects)], [actual])


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.labels = [label(1, 'East', 300), label(2, 'West'), label(3, 'West', 25, 140)]
        self.positions = [('West', 32, 34), ('East', 310, 34), ('West', 32, 150)]

    def test_enumeration_order_and_duplicate_labels(self):
        result = proof(self.labels, page(*self.positions))
        self.assertTrue(result['text_positions_match'])
        self.assertEqual(result['extraction_order_changed_pages'], [1])
        self.assertEqual(result['glyph_bounds_checked'], 12)
        self.assertEqual(result['text_regions_checked'], 3)
        self.assertFalse(result['accessibility_order_checked'])
        self.assertNotIn('West', str(result))

    def test_missing_or_reused_duplicate(self):
        for runs in (self.positions[:2], [*self.positions[:2], self.positions[0]],
                     [*self.positions, self.positions[2]]):
            with self.assertRaisesRegex(FormatError, 'visible text'):
                proof(self.labels, page(*runs))

    def test_right_words_wrong_frames(self):
        # This still has the exact source string order and glyphs in every box.
        with self.assertRaisesRegex(FormatError, 'position differs'):
            proof(self.labels, page(('East', 32, 34), ('West', 310, 34), ('West', 32, 150)))

    def test_multiline_and_word_positions_inside_one_frame(self):
        obj = [label(1, 'One fish\nTwo fish', w=240, h=100)]
        good = page(('Two fish', 32, 70), ('fish', 80, 35), ('One', 32, 35))
        self.assertEqual(proof(obj, good)['extraction_order_changed_pages'], [1])
        bad = page(('One', 80, 35), ('fish', 32, 35), ('Two fish', 32, 70))
        with self.assertRaisesRegex(FormatError, 'visible text'):
            proof(obj, bad)

    def test_ligatures_and_normalized_units(self):
        actual = page(('ﬁle', 32, 36))
        self.assertTrue(proof([label(1, 'file')], actual)['normalized_text_match'])
        actual = page(('flash', 32, 36))
        actual['ranges'][1][1:] = actual['ranges'][0][1:]
        self.assertTrue(proof([label(1, 'ﬂash')], actual)['text_positions_match'])

    def test_overflow_dimensions_and_coverage(self):
        for key, reason in [('bounds', 'glyph outside'), ('size', 'page size'),
                            ('ranges', 'incomplete PDF'), ('page', 'page index')]:
            actual = page(*self.positions)
            if key == 'bounds':
                actual['bounds'][0][0] = 0
            if key == 'size':
                actual['size'][1] += 1
            if key == 'ranges':
                actual['ranges'].pop()
            if key == 'page':
                actual['page'] = 2
            with self.assertRaisesRegex(FormatError, reason):
                proof(self.labels, actual)
        extra = page(*self.positions)
        extra['bounds'] = extra['bounds'][:8]
        with self.assertRaisesRegex(FormatError, 'lacks a visible glyph'):
            proof(self.labels, extra)

    def test_ambiguous_overlaps_are_not_silently_credited(self):
        with self.assertRaisesRegex(FormatError, 'ambiguous'):
            proof([label(1, 'West'), label(2, 'West')], page(('West', 32, 34), ('West', 32, 34)))

    def test_ordered_stage_identity_and_swapped_contents(self):
        builds = [dict(id=99, target=1, type='Out', delivery='All at Once', effect=EFFECTS['dissolve']),
                  dict(id=100, target=2, type='In', delivery='All at Once', effect=EFFECTS['appear'])]
        steps = [dict(build_id=b['id'], automatic=False) for b in builds]
        slide = dict(number=2, skipped=False, show_layout_objects=False, builds=builds, build_steps=steps,
                     objects=[label(1, 'Go'), label(2, 'Go', 300)])
        model = dict(slides=[dict(number=1, skipped=True), slide])
        expected = list(frames(model, True))
        actual = [page(('Go', 36, 35)), page(index=2), page(('Go', 310, 35), index=3)]
        report = verify_pages([500, 300], expected, actual, stages=True)
        self.assertEqual(report['page_map'], [dict(pdf_page=i+1, slide=2, step=i) for i in range(3)])
        self.assertFalse(report['text_equivalent_pages'])
        # Keep ordinals and strings unchanged while swapping object positions.
        swapped = [page(('Go', 310, 35)), page(index=2), page(('Go', 36, 35), index=3)]
        with self.assertRaisesRegex(FormatError, 'slide 2, PDF page 1, step 0'):
            verify_pages([500, 300], expected, swapped, stages=True)
        with self.assertRaisesRegex(FormatError, 'page count'):
            verify_pages([500, 300], expected, actual[:2], stages=True)
        steps[1]['build_id'] = 99
        with self.assertRaisesRegex(FormatError, 'repeated build'):
            list(frames(model, True))

    def test_equivalent_pages_and_media_are_explicit(self):
        obj = [label(1, 'North'), dict(kind='image', geometry=dict(x=260, y=60, width=90, height=90))]
        a = page(('North', 30, 35))
        a['bounds'].append([260, 60, 90, 90])
        b = deepcopy(a)
        b['page'] = 2
        result = verify_pages([500, 300], [(3, obj), (3, obj)], [a, b], stages=True)
        self.assertEqual(result['text_equivalent_pages'], [[1, 2]])
        self.assertEqual(result['matching_media_rectangles'], 2)


def synthetic_pdf(size, pages):
    """Minimal generated PDF for real PDFKit range and ink checks on a Mac."""
    width, height = size
    refs = ' '.join(f'{4+2*i} 0 R' for i in range(len(pages)))
    objects = ['<< /Type /Catalog /Pages 2 0 R >>',
               f'<< /Type /Pages /Kids [{refs}] /Count {len(pages)} >>',
               '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    for i, runs in enumerate(pages):
        # These are controlled ASCII test labels. Hex strings also handle delimiters.
        stream = ''.join(f'BT /F1 20 Tf {x} {height-y} Td <{text.encode("ascii").hex()}> Tj ET\n'
                         for text, x, y in runs)
        objects.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] '
                       f'/Resources << /Font << /F1 3 0 R >> >> /Contents {5+2*i} 0 R >>')
        objects.append(f'<< /Length {len(stream)} >>\nstream\n{stream}endstream')
    output = '%PDF-1.4\n'
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(len(output))
        output += f'{i} 0 obj\n{body}\nendobj\n'
    xref = len(output)
    output += f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'
    output += ''.join(f'{n:010} 00000 n \n' for n in offsets)
    output += f'trailer\n<< /Root 1 0 R /Size {len(objects)+1} >>\nstartxref\n{xref}\n%%EOF\n'
    return output.encode('ascii')


@unittest.skipUnless(os.getenv('KEYNOTE_TEST_MEDIA') == '1', 'set KEYNOTE_TEST_MEDIA=1 to exercise PDFKit')
@unittest.skipUnless(sys.platform == 'darwin' and Path('/usr/bin/swift').is_file(), 'requires Swift and PDFKit')
class LocalPDFTests(unittest.TestCase):
    def exercise(self, fmt):
        size = SIZES[fmt]
        if not slot(size).is_dir():
            self.skipTest('register the local ' + fmt + ' control for the PDFKit integration test')
        ordered = [('East', 80, 100), ('West', 80, 240), ('West', 80, 380)]
        objects = [dict(type='text', text=text, box=[x-15, y-45, 230, 85], size=20)
                   for text, x, y in reversed(ordered)]
        with TemporaryDirectory() as td:
            root = Path(td)
            source = root/'Objects.key'
            create(dict(size=list(size), slides=[dict(objects=objects)]), source)
            with Deck(source) as d:
                def render(name, runs):
                    path = root/(name+'.pdf')
                    path.write_bytes(synthetic_pdf(size, [runs]))
                    return verify_pdf(d, path)
                good = render('Top down', ordered)
                self.assertEqual(good['extraction_order_changed_pages'], [1])
                self.assertEqual(good['text_frames_checked'], 3)
                with self.assertRaisesRegex(FormatError, 'visible text'):
                    render('Missing duplicate', ordered[:2])
                with self.assertRaisesRegex(FormatError, 'visible text'):
                    render('Wrong location', [('West', 80, 100), ('West', 80, 240), ('East', 80, 380)])

    def test_standard_pdfkit(self):
        self.exercise('4x3')

    def test_wide_pdfkit(self):
        self.exercise('hd')

    def controls(self, grid=False):
        sizes = [s for s in SIZES.values() if slot(s, grid).is_dir()]
        if not sizes:
            self.skipTest('register a ' + ('table' if grid else 'standard or wide') + ' control')
        return sizes

    def test_real_pdf_stage_order(self):
        for size in self.controls():
            with self.subTest(size=size), TemporaryDirectory() as td:
                root = Path(td)
                fixed, left, right = ('Fixed', 80, 90), ('Ready', 80, 260), ('Ready', 440, 260)
                objects = [dict(type='text', text=text, box=[x-15, y-45, 230, 85], size=20)
                           for text, x, y in (fixed, left, right)]
                builds = [dict(object=1, effect='dissolve-out'), dict(object=2, effect='appear')]
                create(dict(size=list(size), slides=[dict(objects=objects, builds=builds)]), root/'Stages.key')
                pages = [[fixed, left], [fixed], [fixed, right]]
                with Deck(root/'Stages.key') as d:
                    good, bad = root/'Ordered.pdf', root/'Swapped.pdf'
                    good.write_bytes(synthetic_pdf(size, pages))
                    bad.write_bytes(synthetic_pdf(size, pages[::-1]))
                    self.assertEqual(verify_pdf(d, good, stages=True)['pdf_pages'], 3)
                    with self.assertRaisesRegex(FormatError, 'slide 1, PDF page 1, step 0'):
                        verify_pdf(d, bad, stages=True)

    def test_real_pdf_table_cells(self):
        rows = [['Tag', 'Depth', 'Station', 'Ready'], ['042', 42.5, 'East', True],
                ['042', 42.5, 'West', False], ['Repeat', 1, 'West', True], ['Repeat', 2, 'East', False]]
        runs = [(str(value).upper() if type(value) is bool else str(value), 80+200*c, 127+81*r)
                for r, row in enumerate(rows) for c, value in enumerate(row)]
        for size in self.controls(True):
            with self.subTest(size=size), TemporaryDirectory() as td:
                root = Path(td)
                obj = dict(type='table', box=[60, 80, 801, 406], rows=rows)
                create(dict(size=list(size), slides=[dict(objects=[obj])]), root/'Table.key')
                with Deck(root/'Table.key') as d:
                    good, bad = root/'Cells.pdf', root/'Moved.pdf'
                    good.write_bytes(synthetic_pdf(size, [runs]))
                    swapped = list(runs)
                    swapped[6] = ('West', *runs[6][1:])
                    swapped[10] = ('East', *runs[10][1:])
                    bad.write_bytes(synthetic_pdf(size, [swapped]))
                    self.assertEqual(verify_pdf(d, good)['text_regions_checked'], 20)
                    with self.assertRaisesRegex(FormatError, r'cell \(2,3\)'):
                        verify_pdf(d, bad)
