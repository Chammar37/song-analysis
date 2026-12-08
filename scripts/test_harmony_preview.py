"""Build a self-contained preview using temporary known-note fixtures and cache runtimes."""
from pathlib import Path
import json,os,subprocess,sys,tempfile,wave
from urllib.request import urlopen
ROOT=Path(__file__).resolve().parent.parent

def main():
    with tempfile.TemporaryDirectory(prefix='song-preview-share-') as tmp:
        tmp=Path(tmp);notes=tmp/'notes.json';notes.write_text(json.dumps([dict(start=0,end=.8,pitch=38),dict(start=.25,end=1.2,pitch=54),dict(start=.25,end=1.2,pitch=60)]))
        source=tmp/'Track $take.wav'
        subprocess.run([sys.executable,str(ROOT/'scripts/run.py'),'chords','--events',str(notes),'--duration','1.5','--wav',str(source),'--no-play'],check=True,capture_output=True)
        (tmp/'chords.lab').write_text('0 1.2 D:7\n1.2 1.75 N\n')
        config=tmp/'config.json';config.write_text(json.dumps(dict(recordings=[dict(id='fixture',title='Known-note fixture',subtitle='Synthetic test, not real-recording accuracy',audio=source.name,notes='notes.json',chords='chords.lab',reference='notes.json',passages=[[0,1.5]])])))
        # Reference export is MIDI; omit it here because input is JSON, and exercise
        # MIDI reference input by exporting the fixture explicitly.
        subprocess.run([sys.executable,str(ROOT/'scripts/run.py'),'chords','--events',str(notes),'--midi',str(tmp/'reference.mid'),'--dry-run'],check=True,capture_output=True)
        c=json.loads(config.read_text());c['recordings'][0]['reference']='reference.mid';config.write_text(json.dumps(c))
        library=tmp/'Library'
        out=library/'Preview $out'
        subprocess.run([sys.executable,str(ROOT/'scripts/harmony_preview.py'),'--config',str(config),'--out',str(out),'--register','--library',str(library)],check=True)
        from chord_reviews import list_reviews
        registered=list_reviews(library)
        assert len(registered)==1 and registered[0]['recording']=='fixture'
        for filename,seconds in [('audio/fixture-original.wav',1.75),('audio/fixture-notes.wav',1.75),('audio/fixture-reference.wav',1.75),('original-then-detected-notes.wav',3.45),('original-then-chord-examples.wav',3.45)]:
            with wave.open(str(out/filename)) as w:assert w.getframerate()==44100 and abs(w.getnframes()/44100-seconds)<1/44100,(filename,w.getnframes())
        assert len(list((out/'piano').glob('*.wav')))==49
        assert (out/'fixture-chord-examples.mid').is_file() and (out/'fixture-notes.mid').is_file()
        audit=json.loads((out/'preview-audit.json').read_text());assert audit[0]['note_events']==3
        assert 'tinysoundfont' not in json.dumps(audit)
        server=subprocess.Popen([sys.executable,str(ROOT/'scripts/harmony_preview.py'),'--serve',str(out),'--port','0','--no-open'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            url=server.stdout.readline().strip();assert url.startswith('http://127.0.0.1:'),url
            with urlopen(url,timeout=5) as r:assert b'Chord Check' in r.read()
            with urlopen(url+'audio/fixture-notes.wav',timeout=5) as r:assert r.read(4)==b'RIFF'
        finally:server.terminate();server.communicate(timeout=5)
        print('PASS: relative config paths, native piano preview, reference MIDI, all 49 samples, exact audio spans and local HTTP playback assets')

if __name__=='__main__':main()
