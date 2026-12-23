# SPDX-License-Identifier: MPL-2.0
"""Native 5 x 4 scalar storage. All control edits stay in temporary copies."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from keynote_lab.archive import Deck
from keynote_lab.bootstrap import bootstrap, home, local_seed, open_seed, slot
from keynote_lab.create import create
from keynote_lab.read import presentation
from keynote_lab.tables import _format_map
from keynote_lab.verify import matches_spec
from keynote_lab.wire import FormatError, Message, encode_records, field
from tools.demo import load, SIZES


ROWS = [
    ['Tag', 'Depth', 'Reading', 'Ready'],
    ['042', 42.5, 'Repeat', True],
    ['Repeat', -7.25, '042', False],
    ['Repeat', 42.5, -7.25, True],
    ['042', 0, '42.5', False],
]


def entry(index, code, count=1):
    return field(1, index) + field(2, count) + field(6, field(1, code))


def formats(*entries):
    return Message(field(1, 2) + b''.join(field(3, e) for e in entries))


class FormatListTests(unittest.TestCase):
    def test_supported_mappings_and_partial_output(self):
        for text, number in [(1, 2), (2, 1)]:
            source = formats(entry(3, 1, 2), entry(number, 256, 8), entry(text, 260, 10))
            keys, counts = _format_map(source, True)
            self.assertEqual(keys, dict(string=text, decimal=number, boolean=3))
            self.assertEqual(counts, {text: 10, number: 8, 3: 2})
            self.assertEqual(_format_map(formats(entry(text, 260, 4)), False), ({'string': text}, {text: 4}))

    def test_unknown_duplicate_and_contradictory_entries(self):
        text, number, boolean = entry(1, 260), entry(2, 256), entry(3, 1)
        cases = [
            (), (text, number), (text, number, boolean, boolean),
            (text, entry(2, 260), boolean), (text, entry(1, 256), boolean),
            (text, entry(2, 257), boolean), (text, number, entry(4, 1)),
            (entry(3, 260), number, entry(1, 1)), (entry(0, 260), number, boolean),
            (entry(1, 260, 0), number, boolean), (entry(1, 260, 21), number, boolean),
            (field(1, 2) + text, number, boolean),
            (field(6, field(1, 1)) + text, number, boolean),
            (field(1, 1) + field(2, 1) + field(6, field(1, 256) + field(1, 260)), number, boolean),
        ]
        for i, rows in enumerate(cases):
            with self.subTest(i=i), self.assertRaises(FormatError):
                _format_map(formats(*rows), True)


def table(d):
    return next(o['table'] for s in presentation(d)['slides'] for o in s['objects'] if o['kind'] == 'table')


def variant(source, target, text_id, bad=None):
    """Remap real metadata and references together, or introduce one inconsistency."""
    with Deck(source) as d:
        store = d.body(table(d)['model_id']).sub(4)
        fid, tid = store.rid(22), store.sub(3, 1).rid(2)
        catalog, tile = d.body(fid), d.body(tid)
        keys = {260: text_id, 256: 3 - text_id, 1: 3}
        entries = []
        for raw in catalog.all(3):
            e = Message(raw)
            code = e.sub(6).get(1)
            e = e.put(1, keys[code])
            if bad == 'count' and code == 260:
                e = e.put(2, e.get(2) + 1)
            entries.append(e)
        rows = []
        for row in map(Message, tile.all(5)):
            data = bytearray(row.get(6))
            for col, start in enumerate(struct.unpack_from('<4H', row.get(7))):
                if start == 65535:
                    continue
                code, length = {3: (260, 24), 2: (256, 36), 6: (1, 28)}[data[start+1]]
                end = start + length
                struct.pack_into('<I', data, end - 4, keys[code])
                if row.get(1) == 0 and col == 0:
                    if bad == 'format':
                        struct.pack_into('<I', data, end - 4, keys[256])
                    if bad == 'style':
                        struct.pack_into('<I', data, end - 8, 1)
                    if bad == 'flags':
                        data[start + 10] ^= 1
            rows.append(row.put(6, bytes(data)))
        updates = {fid: catalog.replace(3, sorted(entries, key=lambda x: x.get(1))), tid: tile.replace(5, rows)}
        d.save(target, {name: encode_records(r.changed(updates[r.oid]) if r.oid in updates else r
                                             for r in d.components[name])
                        for name in {d.location[oid] for oid in updates}})


class LocalTables(unittest.TestCase):
    def assert_storage(self, d, rows, text_id):
        """Decode actual tags, trailing style/format pairs and usage independently."""
        grid = table(d)
        cells = {(c['row'], c['column']): c for c in grid['cells']}
        store = d.body(grid['model_id']).sub(4)
        usage = Counter()
        for row, values in zip(map(Message, d.body(store.sub(3, 1).rid(2)).all(5)), rows, strict=True):
            data = row.get(6)
            for j, (pos, expected) in enumerate(zip(struct.unpack_from('<4H', row.get(7)), values, strict=True), 1):
                c = cells.pop((row.get(1) + 1, j))
                if type(expected) is bool:
                    kind, tag, length, style, fmt = 'boolean', 6, 28, 6, 3
                    self.assertIs(c['value'], expected)
                    self.assertEqual(struct.unpack_from('<d', data, pos+12)[0], int(expected))
                elif type(expected) is str:
                    kind, tag, length, style, fmt = 'string', 3, 24, 5, text_id
                    self.assertEqual(c['value'], expected)
                else:
                    kind, tag, length, style, fmt = 'decimal', 2, 36, 1, 3 - text_id
                    self.assertEqual(Decimal(c['value']), Decimal(str(expected)))
                self.assertEqual(c['kind'], kind)
                self.assertEqual(data[pos+1], tag)
                self.assertEqual(struct.unpack_from('<II', data, pos+length-8), (style, fmt))
                usage[fmt] += 1
        self.assertFalse(cells)
        declared = {e.get(1): e.get(2) for e in map(Message, d.body(store.rid(22)).all(3))}
        self.assertEqual(declared, dict(usage))

    def exercise(self, fmt):
        size = SIZES[fmt]
        if not slot(size, True).is_dir():
            self.skipTest('requires the local ' + fmt + ' table control')
        original = local_seed(size, True)
        before = sha256(original.read_bytes()).digest()
        for text_id in (1, 2):
            with self.subTest(text_id=text_id), TemporaryDirectory() as td:
                root = Path(td)
                seed = root/'Variant.key'
                variant(original, seed, text_id)
                with Deck(original) as a, Deck(seed) as b:
                    self.assertEqual(a.read('Metadata/BuildVersionHistory.plist'),
                                     b.read('Metadata/BuildVersionHistory.plist'))
                with patch.dict(os.environ, KEYNOTE_NATIVE_HOME=str(root/'store')):
                    self.assertTrue(bootstrap(seed)['created'])
                    with open_seed(size, True) as (_, binding):
                        self.assertEqual(binding.table.format_ids, dict(string=text_id, decimal=3-text_id, boolean=3))
                    spec = load('table-' + fmt)
                    obj = spec['slides'][0]['objects'][-1]
                    obj['rows'] = [list(row) for row in ROWS]
                    output = root/'Typed.key'
                    create(spec, output)
                    with Deck(output) as d:
                        self.assertTrue(matches_spec(d, spec)['spec_match'])
                        self.assert_storage(d, ROWS, text_id)
                        for col, wrong in ((0, 42), (1, '42.5'), (3, 1)):
                            obj['rows'][1][col] = wrong
                            with self.assertRaisesRegex(FormatError, 'table mismatch'):
                                matches_spec(d, spec)
                            obj['rows'][1][col] = ROWS[1][col]
                    broken = root/'Contradiction.key'
                    variant(output, broken, text_id, 'format')
                    with Deck(broken) as d, self.assertRaisesRegex(FormatError, 'style or format'):
                        matches_spec(d, spec)
                    obj['rows'] = [['Only text'] * 4 for _ in range(5)]
                    create(spec, root/'Text.key')
                    with Deck(root/'Text.key') as d:
                        self.assert_storage(d, obj['rows'], text_id)
        self.assertEqual(before, sha256(original.read_bytes()).digest())

    def test_standard_permutations(self):
        self.exercise('4x3')

    def test_wide_permutations(self):
        self.exercise('hd')

    def test_reject_invalid_control_before_registration(self):
        sizes = [s for s in SIZES.values() if slot(s, True).is_dir()]
        if not sizes:
            self.skipTest('requires a local table control')
        original = local_seed(sizes[0], True)
        with TemporaryDirectory() as td, patch.dict(os.environ, KEYNOTE_NATIVE_HOME=str(Path(td)/'store')):
            for error in ('format', 'style', 'flags', 'count'):
                with self.subTest(error=error):
                    path = Path(td)/(error + '.key')
                    variant(original, path, 2, error)
                    with self.assertRaises(FormatError):
                        bootstrap(path)
                    self.assertFalse(home().exists())
