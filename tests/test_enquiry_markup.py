"""Public redesign contracts: reachable destinations, retained assets and truthful forms."""
import unittest
from html.parser import HTMLParser
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class Page(HTMLParser):
    def __init__(self):
        super().__init__(); self.ids=set(); self.anchors=[]; self.inputs={}; self.media=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if 'id' in a:self.ids.add(a['id'])
        if tag=='a' and a.get('href','').startswith('#'):self.anchors.append(a['href'][1:])
        if tag in ('input','textarea') and 'name' in a:self.inputs[a['name']]=a
        if tag in ('img','script','link'):
            src=a.get('src') or a.get('href','')
            if src and not src.startswith(('http','#')):self.media.append(src)
class PublicPageTests(unittest.TestCase):
    def setUp(self):
        self.page=Page();self.page.feed((ROOT/'index.html').read_text())
    def test_all_local_navigation_targets_exist(self):
        self.assertFalse(set(self.page.anchors)-self.page.ids)
    def test_referenced_local_assets_exist(self):
        for path in self.page.media:self.assertTrue((ROOT/path).is_file(),path)
    def test_enquiries_require_contact_message_and_explicit_consent(self):
        for name in ['full_name','email','message','privacy_consent']:
            self.assertIn('required',self.page.inputs[name])
        self.assertNotIn('checked',self.page.inputs['privacy_consent'])
    def test_original_motion_frames_retained(self):
        for n in range(1,151):self.assertTrue((ROOT/f'Product_disassembly_animation_c250bee6-ezgif-split/ezgif-frame-{n:03}.jpg').is_file())
    def test_motion_and_api_fallback_contracts(self):
        js=(ROOT/'nivasa.js').read_text();css=(ROOT/'nivasa.css').read_text()
        self.assertIn('prefers-reduced-motion:reduce',css)
        self.assertIn('result.ok!==true',js)
        self.assertIn('Your message was not sent.',js)
        self.assertIn("video.addEventListener('error'",js)
if __name__=='__main__':unittest.main()
