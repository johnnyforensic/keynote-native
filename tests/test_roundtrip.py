# SPDX-License-Identifier: MPL-2.0
"""Generate all integration fixtures from registered controls and new, synthetic local inputs."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest

from keynote_lab.adjust import adjust
from keynote_lab.archive import Deck
from keynote_lab.bootstrap import local_seed, slot
from keynote_lab.compare import compare
from keynote_lab.create import create
from keynote_lab.images import replace_images
from keynote_lab.outline import outline
from keynote_lab.read import extract_assets, presentation, summary
from keynote_lab.verify import matches_spec
from keynote_lab.wire import FormatError
from keynote_lab.write import edit
from tools.demo import load,build,bindings,SIZES

def registered(fmt,grid=False):
    return slot(SIZES[fmt],grid).is_dir()

class RoundTrips(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)

    def signal(self,fmt):
        if not registered(fmt):
            self.skipTest(f'bootstrap a local {fmt} control')
        seed=local_seed(SIZES[fmt])
        before=seed.read_bytes()
        path=self.folder/'initial.key'
        spec=load('signal-'+fmt)
        create(spec,path)
        original=path.read_bytes()
        with Deck(path) as d:
            report=matches_spec(d,spec)
            self.assertEqual((report['slides'],report['verified_objects']),(3,34))
            m=presentation(d)
            self.assertEqual(m['size_points'],list(SIZES[fmt]))
            self.assertEqual(summary(m)['nonempty_notes'],3)
            self.assertIn('Watch the lamps',outline(m,notes=True))
            first,second,last=m['slides']
            self.assertEqual([p['transition_effect'] for p in m['slides'][:2]],['apple:wipe','apple:apple-grid'])
            self.assertEqual(second['builds'][0]['type'],'Out')
            title=first['objects'][0]
            patches=[dict(storage_id=title['storage_id'],expected=title['text'],text='Watch both lamps'),
                     dict(storage_id=last['notes']['storage_id'],expected=last['notes']['text'],text='Café\nTide 🌊\nPause.')]
            edited=self.folder/'revised.key'
            edit(d,edited,patches)
            with Deck(edited) as result:
                self.assertTrue(compare(d,result,edits=patches)['modeled_content_matches'])
                self.assertEqual(presentation(result)['slides'][2]['notes']['text'],patches[1]['text'])
                with self.assertRaises(FormatError):
                    compare(d,result)
            patches[0]['expected']='stale'
            with self.assertRaises(FormatError):
                edit(d,self.folder/'wrong.key',patches)
            self.assertFalse((self.folder/'wrong.key').exists())
            move=next(o for o in first['objects'] if o['kind']=='shape')
            g=move['geometry']
            effect=second['builds'][0]
            ops=[dict(op='move',id=move['id'],expected=[g['x'],g['y']],value=[g['x'],g['y']+1]),
                 dict(op='build_seconds',id=effect['id'],expected=effect['duration'],value=.7)]
            adjusted=self.folder/'adjusted.key'
            adjust(d,adjusted,ops)
            with Deck(adjusted) as result:
                self.assertTrue(compare(d,result,adjustments=ops)['ordered_steps_match'])
            with self.assertRaises(FileExistsError):
                create(spec,path)
        self.assertEqual(path.read_bytes(),original)
        self.assertEqual(seed.read_bytes(),before)

    def test_standard(self):
        self.signal('4x3')

    def test_wide(self):
        self.signal('hd')

    def test_table_name_visibility_in_pdf(self):
        from unittest.mock import Mock,patch
        from keynote_lab.proof import contents
        from keynote_lab.read import _table
        from keynote_lab.wire import Message,field
        cells=[{'kind':'string','value':'West'},{'kind':'decimal','value':'1.375'},
               {'kind':'boolean','value':True}]
        g={'x':1,'y':2,'width':400,'height':80,'angle_raw':0,'flags':3}
        for visible in (0,1):
            document=Mock()
            document.body.return_value=Message(field(8,'Tide data')+field(22,visible))
            with patch('keynote_lab.read.table_values',return_value=cells):
                table=_table(document,123)
            self.assertIs(table['name_visible'],bool(visible))
            actual,boxes=contents([dict(kind='table',table=table,geometry=g)])
            self.assertEqual(actual,('Tidedata' if visible else '')+'West1.375TRUE')
            self.assertEqual(boxes,[(1,2,400,80)])

    def test_tables(self):
        formats=[k for k in SIZES if registered(k,True)]
        if not formats:
            self.skipTest('register an optional table control')
        for fmt in formats:
            path=self.folder/f'grid-{fmt}.key'
            spec=load('table-'+fmt)
            create(spec,path)
            with Deck(path) as d:
                matches_spec(d,spec)
                self.assertEqual(summary(presentation(d))['table_cell_types'],
                                 {'string':12,'decimal':4,'boolean':3})

    def test_guarded_creation(self):
        if not registered('4x3'):
            self.skipTest('requires the Standard control')
        for fields in [{'background':'red'},{'builds':[{'object':6,'effect':'appear'}]},
                       {'notes':'\x00'},{'title':{'text':'Outside','box':[990,800,500,100]}}]:
            spec=load('one-slide')
            spec['slides'][0].update(fields)
            path=self.folder/'blocked.key'
            with self.assertRaises(FormatError):
                create(spec,path)
            self.assertFalse(path.exists())

    @unittest.skipUnless(os.getenv('KEYNOTE_TEST_MEDIA')=='1','set KEYNOTE_TEST_MEDIA=1 to generate media with Swift')
    def test_media_standard(self):
        self.media_case('4x3')

    @unittest.skipUnless(os.getenv('KEYNOTE_TEST_MEDIA')=='1','set KEYNOTE_TEST_MEDIA=1 to generate media with Swift')
    def test_media_wide(self):
        self.media_case('hd')

    def media_case(self,fmt):
        if not registered(fmt):
            self.skipTest(f'bootstrap a local {fmt} control for the media exercise')
        self.assertEqual(sys.platform,'darwin')
        target=build(self.folder/'Harbor',[fmt],media=True)
        assets=bindings(fmt,target/'Art')
        with Deck(target/('watch-'+fmt+'.key')) as d:
            spec=load('watch-'+fmt)
            self.assertEqual(matches_spec(d,spec,assets)['verified_objects'],48)
            m=presentation(d,hash_media=True)
            first,second,third,fourth,fifth,last=m['slides']
            layout=m['layouts'][second['layout_id']]
            label=next(o for o in layout['objects'] if o.get('text')=='HARBOR STUDY')
            ops=[dict(op='layout_text',id=label['storage_id'],expected='HARBOR STUDY',
                      value='HARBOR NOTES',slides=[2,4,5]),
                 dict(op='transition_seconds',id=first['id'],expected=first['transition_seconds'],value=1.8)]
            adjusted=self.folder/f'layout-{fmt}.key'
            adjust(d,adjusted,ops)
            with Deck(adjusted) as result:
                compare(d,result,adjustments=ops)
            folder=self.folder/f'assets-{fmt}'
            files=extract_assets(d,m,folder)
            self.assertEqual(len(files),5)
            for asset in files.values():
                self.assertEqual(hashlib.sha256((folder/asset['name']).read_bytes()).hexdigest(),asset['sha256'])
            old=first['background']['assets']['image']
            a=next(o for o in second['objects'] if o['kind']=='image')
            image=a['assets']['image']
            spare=last['objects'][0]['assets']['image']
            self.assertEqual(spare['id'],old['id'])
            updates=[dict(slide=1,target='background',id=first['style_id'],data_id=old['id'],
                          sha256=old['sha256'],asset='other'),
                     dict(slide=2,target='image',id=a['id'],data_id=image['id'],
                          sha256=image['sha256'],asset='haze',alt='The lighthouse in mist')]
            replacement={'haze':target/'Art/Haze.png',
                         'other':target/('Art/Beacon-4x3.png' if fmt=='4x3' else 'Art/Beacon-HD.png')}
            path=self.folder/f'pictures-{fmt}.key'
            replace_images(d,path,updates,replacement)
            with Deck(path) as result:
                compare(d,result,images=updates,assets=replacement)
                final=presentation(result,hash_media=True)['slides'][-1]
                self.assertEqual(final['objects'][0]['assets']['image'],spare)
