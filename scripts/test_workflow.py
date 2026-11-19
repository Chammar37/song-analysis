#!/usr/bin/env python3
"""Offline tests; model inference is validated separately on reference recordings."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import numpy as np
from scipy.io import wavfile
from analyze_song import youtube_url
from song_library import claim_run, export_sample, register, save_sample
from config import runtime_python

ROOT=Path(__file__).resolve().parent

class Workflow(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.source=self.root/'local song.wav'
        sr=44100;t=np.arange(sr*4)/sr
        # Deliberately asymmetric stereo verifies sources are not silently folded.
        wavfile.write(self.source,sr,np.stack([.2*np.sin(2*np.pi*90*t),.1*np.sin(2*np.pi*120*t)],axis=1).astype(np.float32))
    def tearDown(self):self.tmp.cleanup()
    def test_url(self):
        self.assertEqual(youtube_url('https://music.youtube.com/watch?v=P5HWPwFNR8M&list=abc'),'https://www.youtube.com/watch?v=P5HWPwFNR8M')
        for s in ['https://youtube.com/playlist?list=abc','https://youtube.com.bad.test/watch?v=P5HWPwFNR8M']:
            with self.assertRaises(ValueError):youtube_url(s)
    def test_library_identity_and_findings(self):
        lib=self.root/'library';a=register(self.source,{'id':'test','title':'Original'},lib)
        (a/'findings.md').write_text('Keep my listening notes')
        b=register(self.source,{'id':'test'},lib);self.assertEqual(a,b)
        wavfile.write(self.source,44100,np.ones((100,2),dtype=np.float32)*.1)
        c=register(self.source,{'id':'test'},lib);self.assertNotEqual(a,c)
        self.assertEqual((a/'findings.md').read_text(),'Keep my listening notes')
    def test_register_repairs_corrupted_source_and_export(self):
        library = self.root / 'library'
        folder = register(self.source, root=library)
        archived = folder / 'source/recording.wav'
        exported = next((self.root / 'Full Songs').glob('*.wav'))
        notes = folder / 'findings.md'
        notes.write_text('Reviewed note')
        archived.write_bytes(b'damaged archived recording')
        exported.write_bytes(b'damaged full-song export')
        (library / 'songs' / 'malformed').mkdir()
        (library / 'songs' / 'malformed' / 'song.json').write_text('[]')

        self.assertEqual(register(self.source, root=library), folder)
        self.assertEqual(archived.read_bytes(), self.source.read_bytes())
        self.assertEqual(exported.read_bytes(), self.source.read_bytes())
        self.assertEqual(notes.read_text(), 'Reviewed note')
        self.assertEqual(len(json.loads((library / 'index.json').read_text())), 1)

    def test_run_directory_cannot_be_claimed_twice(self):
        out = self.root / 'analysis'
        out.mkdir()
        claim_run(out)
        with self.assertRaises(ValueError):
            claim_run(out)
        self.assertEqual(json.loads((out / '.run.json').read_text())['status'], 'running')

    def test_local_cli_and_out_preservation(self):
        out=self.root/'report';lib=self.root/'library'
        command=[sys.executable,str(ROOT/'analyze_song.py'),str(self.source),'--separate','none','--start','1','--duration','2','--out',str(out),'--library',str(lib)]
        subprocess.run(command,check=True,stdout=subprocess.DEVNULL)
        report=json.loads((out/'analysis.json').read_text())
        self.assertEqual(report['excerpt_start_seconds'],1)
        self.assertEqual(report['excerpt_duration_seconds'],2)
        archived=next((lib/'songs').glob('*/analyses/*/analysis.md'))
        self.assertIn(str(archived.parent),archived.read_text())
        self.assertIn(str(archived), (lib/'Library.md').read_text())
        self.assertNotIn(str(out),archived.read_text())
        before=(out/'analysis.json').read_bytes()
        r=subprocess.run(command,capture_output=True)
        self.assertNotEqual(r.returncode,0);self.assertEqual(before,(out/'analysis.json').read_bytes())
    def test_silence(self):
        wavfile.write(self.source,44100,np.zeros((44100*3,2),dtype=np.float32))
        r=subprocess.run([sys.executable,str(ROOT/'analyze_song.py'),str(self.source),'--separate','none','--library',str(self.root/'lib')],capture_output=True)
        self.assertNotEqual(r.returncode,0);self.assertIn(b'silent',r.stderr)
    def test_sample_provenance(self):
        folder=register(self.source,root=self.root/'lib')
        saved=save_sample(folder,self.source,'example',0,4,'unaltered local fixture','test')
        info=json.loads(saved.with_suffix('.wav.json').read_text())
        self.assertEqual(info['original_song_end_seconds'],4)
        self.assertEqual(saved.parent,(self.root/'Extracted Sounds'/'Unsorted').resolve())
        self.assertEqual(saved.read_bytes(),self.source.read_bytes())
        archive=Path(info['archive_sample'])
        self.assertEqual(archive.read_bytes(),self.source.read_bytes())
        self.assertEqual(export_sample(folder,archive),saved)
        self.assertEqual(len(list(saved.parent.glob('*.wav'))),1)
    def test_sample_export_collisions_and_category(self):
        folder=register(self.source,{'artist':'Artist','title':'Song'},root=self.root/'lib')
        root=self.root/'custom sounds'
        a=save_sample(folder,self.source,'Drum Break',68,72,'unaltered','test',
                      category='Drums/Breaks & Loops',sounds_root=root)
        before=a.read_bytes()
        wavfile.write(self.source,44100,np.ones((100,2),dtype=np.float32)*.1)
        b=save_sample(folder,self.source,'Drum Break',68,72,'different version','test',
                      category='Drums/Breaks & Loops',sounds_root=root)
        self.assertNotEqual(a,b)
        self.assertEqual(a.name,'Artist - Song - Drum Break - 01m08s.wav')
        self.assertEqual(a.read_bytes(),before)
        self.assertEqual(b.read_bytes(),self.source.read_bytes())
        count=len(list((folder/'samples').glob('*.wav')))
        with self.assertRaises(ValueError):
            save_sample(folder,self.source,'bad',0,4,'none','test',category='../escape')
        self.assertEqual(len(list((folder/'samples').glob('*.wav'))),count)
    @unittest.skipUnless(runtime_python('separation').is_file(), 'Run make setup-separation to test the worker')
    def test_stereo_padding_and_cache_recovery(self):
        code=r'''
import sys,json,subprocess,time
from pathlib import Path
import numpy as np
sys.path.insert(0,sys.argv[1])
from separate_drums import decode_stereo,cache_stage,valid_cache
root=Path(sys.argv[2]);source=Path(sys.argv[3])
x,offset,count,gain,begin=decode_stereo(source,1,2,2)
assert x.shape[1]==2 and not np.allclose(x[:,0],x[:,1])
assert offset==44100 and count==88200 and begin==0 and abs(x).max()<=.801
settings={'stage':'fixture','model':'one'}
cache=root/'cache';calls=[]
def produce(folder):
 calls.append(True);(folder/'stem.wav').write_bytes(b'verified');return {'frames':1}
a,reused=cache_stage(cache,settings,produce);assert not reused
b,reused=cache_stage(cache,settings,produce);assert reused and len(calls)==1
(a/'stem.wav').write_bytes(b'corrupt')
c,reused=cache_stage(cache,settings,produce);assert not reused and len(calls)==2
settings2={'stage':'fixture','model':'two'}
def interrupt(folder):
 (folder/'partial.wav').write_bytes(b'partial');raise KeyboardInterrupt()
try:cache_stage(cache,settings2,interrupt)
except KeyboardInterrupt:pass
else:raise AssertionError('interruption was swallowed')
d,reused=cache_stage(cache,settings2,produce);assert not reused and valid_cache(d,settings2)
# Real terminated process leaves work-in-progress, never a reusable completion.
marker=root/'ready'
child_code="import sys,time;from pathlib import Path;sys.path.insert(0,sys.argv[1]);from separate_drums import cache_stage;root=Path(sys.argv[2]);def_placeholder='';\ndef produce(folder):\n (root/'ready').write_text('ready');time.sleep(60);return {}\ncache_stage(root/'killed-cache',{'stage':'killed'},produce)"
p=subprocess.Popen([sys.executable,'-c',child_code,sys.argv[1],str(root)],stdout=subprocess.DEVNULL)
try:
 for _ in range(100):
  if marker.exists():break
  time.sleep(.1)
 assert marker.exists()
finally:p.terminate();p.wait(timeout=10)
e,reused=cache_stage(root/'killed-cache',{'stage':'killed'},produce);assert not reused and valid_cache(e,{'stage':'killed'})
'''
        subprocess.run([str(runtime_python('separation')),'-c',code,str(ROOT),str(self.root),str(self.source)],check=True,stdout=subprocess.DEVNULL)

if __name__=='__main__':unittest.main()
