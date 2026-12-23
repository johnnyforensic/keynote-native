# SPDX-License-Identifier: MPL-2.0
"""Fast checks for the optional playback analyzer without requiring a movie export."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from keynote_lab.wire import FormatError
from tools.demo import load
from tools.verify_motion import scaled_spec, verify, correlation, phase


class MotionTests(unittest.TestCase):
    def test_canvas_scale_preserves_media(self):
        for fmt,width in (('4x3',1440),('hd',1920)):
            name='watch-'+fmt
            spec=load(name)
            movie=SimpleNamespace(w=width,h=1080)
            converted=scaled_spec(name,movie)
            original=spec['slides'][3]['objects'][0]['box']
            rect=converted['slides'][3]['objects'][0]['box']
            self.assertEqual(rect,[x*width/spec['size'][0] for x in original])
            self.assertAlmostEqual(rect[2]/rect[3],16/9)
        with self.assertRaises(FormatError):
            scaled_spec('watch-4x3',SimpleNamespace(w=1920,h=1080))

    def test_still_and_moving_regions(self):
        self.assertEqual(correlation([0,0,0],[5,6,7]),0)
        self.assertAlmostEqual(correlation([0,1,2],[3,5,7]),1)
        video=SimpleNamespace(size=40,fps=30,at=lambda t:[0]*40)
        with self.assertRaisesRegex(FormatError,'no discernible'):
            phase(video,1,2)
        video.at=lambda t:[0 if t<1 else 200]*40
        self.assertEqual(phase(video,1,1)['intermediate_frames'],0)
        with self.assertRaises(FormatError):
            phase(video,1,2)
        video.at=lambda t:[round(200*min(1,max(0,t-1)))]*40
        self.assertAlmostEqual(phase(video,1,2)['t50'],1.5)

    def test_missing_movie_before_compiler(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            with self.assertRaisesRegex(FormatError,'signal-4x3.mov'):
                verify(root,root,['4x3'],False)
            self.assertFalse(list(root.iterdir()))
