# SPDX-License-Identifier: MPL-2.0
"""Native font metrics regression: PDF text extraction alone missed clipped descenders."""
import unittest
import sys
from keynote_lab.text_fit import review_text, items

def label(height,font='Avenir Next',size=42,**kw):
    return dict(type='text',text='Design gypqj coverage.',font=font,bold=True,size=size,box=[40,40,600,height],**kw)

@unittest.skipUnless(sys.platform=='darwin','requires macOS installed fonts')
class TextFitTests(unittest.TestCase):
    def test_reported_avenir_descenders(self):
        report=review_text({'slides':[{'objects':[label(58),label(74)]}]})
        self.assertEqual(report['text_boxes_checked'],2)
        self.assertEqual([x['id'] for x in report['tight_boxes']],['slide 1, object 1'])
        self.assertGreater(report['tight_boxes'][0]['minimumHeight'],58)
        self.assertLessEqual(report['tight_boxes'][0]['minimumHeight'],74)
        self.assertEqual(report['unavailable_fonts'],[])

    def test_wrap_and_font_metrics(self):
        a=label(70); a['text']='A long label that must wrap over several lines for a tall text box.'; a['box'][2]=200
        b=label(140,'Georgia',size=70); b['text']='gypqj'
        report=review_text({'slides':[{'objects':[a,b]}]})
        self.assertEqual([x['id'] for x in report['tight_boxes']],['slide 1, object 1'])
        self.assertGreater(report['tight_boxes'][0]['minimumHeight'],100)

    def test_placeholder_defaults_and_layout(self):
        s={'slides':[{'title':{'text':'gypq','box':[1,2,400,60]},'body':{'items':['a','b'],'box':[1,2,400,90]}}],
           'layouts':[{'objects':[label(74)]}]}
        a,b,c=list(items(s))
        self.assertEqual((a['size'],a['face']),(50,'HelveticaNeue-Bold'))
        self.assertEqual((b['size'],b['text'],b['spaceBefore']),(30,'a\nb',14))
        self.assertEqual(c['id'],'layout 1, object 1')
