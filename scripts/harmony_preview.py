"""Build a local audio comparison from timed notes and optional chord candidates.

Build dependencies: analysis environment (NumPy/SciPy), chords environment, FFmpeg.
Serving an existing preview uses the Python standard library only.
"""
from pathlib import Path
import argparse,json,hashlib,subprocess,shutil,threading,webbrowser,http.server,functools,tempfile,re,sys,warnings
from config import library_root, runtime_python

SCRIPTS=Path(__file__).resolve().parent

def chord_command(*args):
    python=runtime_python("chords")
    if not python.is_file() or not (python.parent/"piano-render").is_file():
        raise RuntimeError("Run make setup-chords before building a preview.")
    result=subprocess.run([str(python),str(SCRIPTS/"chordplay.py"),*map(str,args)],capture_output=True,text=True)
    if result.returncode:raise RuntimeError(result.stderr.strip() or "Chord preview export failed")
    return result

def read_notes(path,duration):
    with tempfile.TemporaryDirectory(prefix='song-preview-notes-') as tmp:
        target=Path(tmp)/'notes.json'
        flag='--input-midi' if Path(path).suffix.lower() in ('.mid','.midi') else '--events'
        chord_command(flag,path,'--duration',duration,'--dry-run','--json',target)
        return json.loads(target.read_text())['events']

NAMES=['C','C#','D','Eb','E','F','F#','G','Ab','A','Bb','B']
PCS={'C':0,'C#':1,'Db':1,'D':2,'D#':3,'Eb':3,'E':4,'Fb':4,'F':5,'E#':5,'F#':6,'Gb':6,'G':7,'G#':8,'Ab':8,'A':9,'A#':10,'Bb':10,'B':11,'Cb':11}
QUALITIES={'maj':[0,4,7],'min':[0,3,7],'7':[0,4,7,10],'maj7':[0,4,7,11],'min7':[0,3,7,10],'hdim7':[0,3,6,10],'dim':[0,3,6],'dim7':[0,3,6,9],'sus4':[0,5,7],'maj6':[0,4,7,9],'min6':[0,3,7,9],'aug':[0,4,8],'minmaj7':[0,3,7,11]}
def voicing(label):
    if label=='N':return []
    root,_,quality=label.partition(':');quality=quality or 'maj';quality=quality.split('/')[0]
    if root not in PCS or quality not in QUALITIES:raise ValueError('Unsupported chord example: '+label)
    pc=PCS[root];intervals=QUALITIES[quality]
    # Deliberate example: root in octave 2, remaining chord tones near octave 3.
    return [36+pc]+[48+pc+i for i in intervals[1:]]
def note_name(p):return NAMES[int(p)%12]+str(int(p)//12-1)
def midi_write(path,notes):
    with tempfile.TemporaryDirectory(prefix='song-preview-midi-') as tmp:
        source=Path(tmp)/'events.json';source.write_text(json.dumps(notes))
        duration=max(.1,max((n['end'] for n in notes),default=0))
        chord_command('--events',source,'--duration',duration,'--midi',path,'--dry-run','--force')

def build(config_path,out,soundfont):
    import numpy as np
    from scipy.io import wavfile
    config=json.loads(config_path.read_text())
    if not isinstance(config.get('recordings'),list) or not config['recordings']:raise ValueError('Config needs at least one recording')
    out.mkdir(parents=True,exist_ok=True);assets=out/'audio';assets.mkdir(exist_ok=True)
    sr=44100;python=runtime_python('chords');renderer=python.parent/'piano-render'
    if not renderer.is_file():raise RuntimeError('Run make setup-chords before building a preview.')
    def read_audio(path):
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore',message=r'Chunk \(non-data\) not understood, skipping it\.',category=wavfile.WavFileWarning)
            rate,a=wavfile.read(path)
        if rate!=sr:raise ValueError('Unexpected preview sample rate')
        if a.dtype.kind in 'iu':a=a.astype(np.float32)/(2**(a.dtype.itemsize*8-1))
        if a.ndim==2:a=a.mean(axis=1)
        return a.astype(np.float32),rate
    def render(notes,duration):
        with tempfile.TemporaryDirectory(prefix='song-preview-render-') as tmp:
            request=Path(tmp)/'events.json';target=Path(tmp)/'piano.wav'
            events=[dict(start=max(0,n['start']),end=min(duration,n['end']),pitch=int(n['pitch']),velocity=75,channel=n.get('channel',0))
                    for n in notes if not n.get('is_drum') and n['start']<duration and n['end']>0]
            request.write_text(json.dumps(dict(duration=duration,gain=.3,events=events)))
            command=[str(renderer),str(request),str(target)]
            if soundfont:command.append(str(soundfont))
            subprocess.run(command,check=True,capture_output=True)
            return read_audio(target)[0]
    def write(path,a):
        if not np.isfinite(a).all():raise ValueError('Non-finite audio')
        rms=float(np.sqrt(np.mean(a*a)));peak=float(np.max(np.abs(a),initial=0))
        gain=min(.075/max(rms,1e-9),.85/max(peak,1e-9)) if peak>0 else 1
        wavfile.write(path,sr,np.clip(a*gain*32767,-32768,32767).astype(np.int16))
        return dict(input_rms=rms,input_peak=peak,preview_gain=gain)
    packed=[];audit=[]
    for c in config['recordings']:
        cid=c['id']
        if not re.fullmatch(r'[A-Za-z0-9_-]+',cid):raise ValueError('Recording id must be a simple filename stem')
        for key in ('audio','notes','reference','chords'):
            if c.get(key):
                path=Path(c[key]).expanduser();c[key]=str(path if path.is_absolute() else (config_path.parent/path).resolve())
        source=Path(c['audio']);raw=assets/f'{cid}-original.wav'
        subprocess.run(['ffmpeg','-v','error','-y','-i',str(source),'-vn','-ac','1','-ar',str(sr),'-c:a','pcm_f32le',str(raw)],check=True)
        a,_=read_audio(raw);duration=len(a)/sr;stats={'original':write(raw,a)}
        notes=[n for n in read_notes(c['notes'],duration) if not n.get('is_drum')]
        reconstructed=assets/f'{cid}-notes.wav';stats['notes']=write(reconstructed,render(notes,duration));midi_write(out/f'{cid}-notes.mid',notes)
        low=assets/f'{cid}-low.wav';stats['low']=write(low,render([n for n in notes if n['pitch']<60],duration))
        reference=None
        if c.get('reference'):
            if Path(c['reference']).suffix.lower() not in ('.mid','.midi'):raise ValueError('Reference must be independently captured/reviewed MIDI')
            ref=read_notes(c['reference'],duration);reference=f'audio/{cid}-reference.wav';stats['reference']=write(out/reference,render(ref,duration));shutil.copy2(c['reference'],out/f'{cid}-reference.mid')
        chords=[]
        if c.get('chords'):
            for line in Path(c['chords']).read_text().splitlines():
                s,e,label=line.split();s=float(s);e=min(float(e),duration)
                if s>=duration or e<=s:continue
                chord=dict(start=s,end=e,label=label,pitches=voicing(label))
                alt=c.get('alternatives',{}).get(label)
                if alt:chord['alternative']=dict(label=alt,pitches=voicing(alt))
                chords.append(chord)
        if chords:
            example_events=[dict(start=c['start'],end=c['end'],pitch=p) for c in chords for p in c['pitches']]
            midi_write(out/f'{cid}-chord-examples.mid',example_events)
            write(assets/f'{cid}-chord-examples.wav',render(example_events,duration))
        # Fixed windows allow raw-note audition without inventing chord names.
        passages=c.get('passages') or [[s,min(s+10,duration)] for s in range(0,int(duration),10)]
        packed.append(dict(id=cid,title=c['title'],subtitle=c['subtitle'],duration=duration,original=f'audio/{cid}-original.wav',notes=f'audio/{cid}-notes.wav',low=f'audio/{cid}-low.wav',reference=reference,
            events=[dict(start=n['start'],end=n['end'],pitch=n['pitch']) for n in notes],chords=chords,passages=passages,chord_audio=f'audio/{cid}-chord-examples.wav' if chords else None,source_offset=c.get('source_offset',0),note_method=c.get('note_method','Transcription')))
        audit.append(dict(id=cid,source=str(source),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),notes=str(c['notes']),stats=stats,note_events=len(notes),generic_chord_voicing='Example root-position voicing, not recovered performance voicing',fixed_preview_velocity=75))
    # Small piano sample bank enables audition of editable chord voicings offline.
    samples=out/'piano';samples.mkdir(exist_ok=True)
    for p in range(36,85):
        if not (samples/f'{p}.wav').exists():
            audio=render([dict(start=0,end=1.7,pitch=p)],2.4);write(samples/f'{p}.wav',audio)
    payload=json.dumps(dict(recordings=packed),separators=(',',':')).replace('<','\\u003c')
    template_path=Path(__file__).with_name('harmony-preview.html')
    if not template_path.exists():template_path=Path(__file__).resolve().parents[1]/'assets/harmony-preview.html'
    template=template_path.read_text()
    (out/'index.html').write_text(template.replace('__PAYLOAD__',payload))
    (out/'preview-audit.json').write_text(json.dumps(audit,indent=2)+'\n');shutil.copy2(config_path,out/'build-config.json')
    # A chat-playable A/B example requires no browser or MIDI instrument setup.
    first=packed[0];a,_=read_audio(out/first['original']);b,_=read_audio(out/first['notes']);s,e=first['passages'][0]
    # These previews already have independently adjusted playback levels.
    ab=np.concatenate([a[round(s*sr):round(e*sr)],np.zeros(round(.45*sr)),b[round(s*sr):round(e*sr)]])
    wavfile.write(out/'original-then-detected-notes.wav',sr,np.clip(ab*32767,-32768,32767).astype(np.int16))
    if first.get('chord_audio'):
        chord_audio,_=read_audio(out/first['chord_audio'])
        chord_ab=np.concatenate([a[round(s*sr):round(e*sr)],np.zeros(round(.45*sr)),chord_audio[round(s*sr):round(e*sr)]])
        wavfile.write(out/'original-then-chord-examples.wav',sr,np.clip(chord_ab*32767,-32768,32767).astype(np.int16))
    print(json.dumps(dict(preview=str(out/'index.html'),recordings=len(packed),sample_bank_notes=49,ab_example=str(out/'original-then-detected-notes.wav'))))

def serve(folder,port,open_browser):
    handler=functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(folder))
    try:
        server=http.server.ThreadingHTTPServer(('127.0.0.1',port),handler)
    except OSError:
        import urllib.request
        try:
            remote=json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/build-config.json',timeout=2))
            if remote==json.loads((folder/'build-config.json').read_text()):
                url=f'http://127.0.0.1:{port}/';print(url,flush=True)
                if open_browser:webbrowser.open(url)
                return
        except Exception:pass
        server=http.server.ThreadingHTTPServer(('127.0.0.1',0),handler)
    with server:
        url=f'http://127.0.0.1:{server.server_port}/';print(url,flush=True)
        if open_browser:threading.Timer(.3,lambda:webbrowser.open(url)).start()
        try:server.serve_forever()
        except KeyboardInterrupt:pass

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',type=Path);p.add_argument('--out',type=Path);p.add_argument('--soundfont',type=Path);p.add_argument('--serve',type=Path);p.add_argument('--port',type=int,default=8782);p.add_argument('--no-open',action='store_true')
    p.add_argument('--register',action='store_true',help='Add built recordings to Sound Library; output must be inside the library.')
    p.add_argument('--library',type=Path,help='Library for --register; otherwise uses SONG_ANALYSIS_LIBRARY or the default.')
    a=p.parse_args()
    if a.serve:serve(a.serve.resolve(),a.port,not a.no_open);return
    if not all([a.config,a.out]):p.error('Build requires --config and --out')
    build(a.config.resolve(),a.out.resolve(),a.soundfont.resolve() if a.soundfont else None)
    if a.register:
        from chord_reviews import register_reviews
        register_reviews(library_root(a.library),a.out.resolve())
if __name__=='__main__':
    try:main()
    except (ValueError,RuntimeError,OSError,subprocess.CalledProcessError) as e:sys.exit('harmony preview: '+str(e))
