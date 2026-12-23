# SPDX-License-Identifier: MPL-2.0
"""Exercise the production media guard with original, temporary PNGs only."""
from hashlib import sha256
import os
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zlib

from keynote_lab.archive import Deck
from keynote_lab.bootstrap import _seed_media, bootstrap, home, local_seed, slot, status
from keynote_lab.create import create
from keynote_lab.verify import matches_spec
from keynote_lab.wire import FormatError, encode_records, field, ref
from tools.demo import load

POSTER = 'Data/blankMoviePosterImage-8945.png'
PIN = 'keynote_lab.bootstrap._BLANK_POSTER_SHA256'


def synthetic_png(red=77):
    """Build a 151-byte one-pixel PNG without a binary fixture."""
    def chunk(tag, payload):
        return pack('>I', len(payload)) + tag + payload + pack('>I', zlib.crc32(tag + payload))
    raw = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
    image = chunk(b'IDAT', zlib.compress(bytes([0, red, 120, 90]))) + chunk(b'IEND', b'')
    label = b'Label\0Test'.ljust(151 - len(raw) - len(image) - 12, b'.')
    return raw + chunk(b'tEXt', label) + image


class Inventory:
    def __init__(self, members, extra=None):
        self.members = members
        self.source = {**members, **(extra or {})}

    def media(self):
        return {i: dict(member=name, available=True) for i, name in enumerate(self.members)}

    def read(self, name):
        return self.source[name]


class SeedMediaTests(unittest.TestCase):
    def setUp(self):
        self.png = synthetic_png()
        self.assertEqual(len(self.png), 151)
        self.digest = sha256(self.png).hexdigest()

    def test_reported_name_alone_is_never_enough(self):
        with self.assertRaisesRegex(FormatError, 'SHA-256') as error:
            _seed_media(Inventory({POSTER: self.png}))
        self.assertIn(POSTER, str(error.exception))

    def test_exact_match_and_old_jpeg_rules(self):
        header = b'\xff\xd8\xff'
        jpg = {'Data/mt-' + 'A'*36 + '-5.jpg': header, 'Data/5A-small-3.jpeg': header}
        self.assertEqual(_seed_media(Inventory(jpg)), set(jpg))
        with patch(PIN, self.digest):
            for name in (POSTER, 'Data/blankMoviePosterImage-1.png'):
                media = {**jpg, name: self.png}
                self.assertEqual(_seed_media(Inventory(media)), set(media))

    def test_same_length_wrong_digest(self):
        other = synthetic_png(32)
        self.assertEqual(len(other), 151)
        with patch(PIN, self.digest), self.assertRaisesRegex(FormatError, 'SHA-256'):
            _seed_media(Inventory({POSTER: other}))

    def test_wrong_length_even_with_matching_digest(self):
        for data in (self.png[:-1], self.png + b'x'):
            with patch(PIN, sha256(data).hexdigest()), self.assertRaisesRegex(FormatError, 'length'):
                _seed_media(Inventory({POSTER: data}))

    def test_wrong_name_and_unrelated_png(self):
        for name in ('Data/blankMoviePosterImage-.png', 'Data/blankMoviePosterImage-٠١.png',
                     POSTER.replace('blank', 'Blank'), POSTER[:-3] + 'PNG', POSTER + '.png',
                     POSTER.replace('Data/', 'Data/sub/'), POSTER + '\n', 'Data/other.png'):
            with self.subTest(name=name), patch(PIN, self.digest):
                with self.assertRaisesRegex(FormatError, 'unrecognized') as error:
                    _seed_media(Inventory({name: self.png}))
                self.assertIn(ascii(name), str(error.exception))
                self.assertNotIn('\n', str(error.exception))
        with patch(PIN, self.digest), self.assertRaisesRegex(FormatError, 'JPEG header'):
            _seed_media(Inventory({'Data/5A-small-3.jpeg': self.png}))
        with patch(PIN, self.digest), self.assertRaisesRegex(FormatError, 'Data/holiday.png'):
            _seed_media(Inventory({POSTER: self.png, 'Data/holiday.png': synthetic_png(10)}))

    def test_unregistered_member_and_second_bad_poster(self):
        with patch(PIN, self.digest):
            with self.assertRaisesRegex(FormatError, 'inventory mismatch'):
                _seed_media(Inventory({}, {POSTER: self.png}))
            with self.assertRaisesRegex(FormatError, 'Image-42.png'):
                _seed_media(Inventory({POSTER: self.png, 'Data/blankMoviePosterImage-42.png': b''}))

    def test_wide_registration_cache_and_writer(self):
        size = (1920, 1080)
        if not slot(size).is_dir():
            self.skipTest('register a local Wide seed for the container-level poster test')
        original = local_seed(size)
        before = sha256(original.read_bytes()).digest()
        with TemporaryDirectory() as td, patch.dict(os.environ, KEYNOTE_NATIVE_HOME=str(Path(td)/'cache')):
            candidate = Path(td)/'Synthetic.key'
            with Deck(original) as deck:
                # If the tester already has a real poster, substitute the test
                # image in the disposable copy only. Otherwise register a new row.
                changes = {p: self.png for p in deck.source if p.startswith('Data/blankMoviePosterImage-')}
                if not changes:
                    metadata = deck.body(2, 11006)
                    filename = POSTER.removeprefix('Data/')
                    row = ref(max(deck.media(), default=0)+1) + field(3, filename) + field(4, filename)
                    updated = metadata.replace(4, [*metadata.all(4), row])
                    part = deck.location[2]
                    changes[part] = encode_records(r.changed(updated) if r.oid == 2 else r
                                                   for r in deck.components[part])
                    changes[POSTER] = self.png
                deck.save(candidate, changes)
            with self.assertRaisesRegex(FormatError, 'blankMoviePosterImage-.*SHA-256'):
                bootstrap(candidate)
            self.assertFalse(home().exists())
            with patch(PIN, self.digest):
                self.assertTrue(bootstrap(candidate)['created'])
                self.assertEqual(status()['1920x1080'], 'verified')
                spec = load('signal-hd')
                output = Path(td)/'Wide.key'
                create(spec, output)
                with Deck(output) as generated:
                    self.assertTrue(matches_spec(generated, spec, {})['validated'])
            with self.assertRaisesRegex(FormatError, 'SHA-256'):
                status()
        self.assertEqual(before, sha256(original.read_bytes()).digest())
