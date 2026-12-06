"""Small local chord audition CLI. Chord spelling: jchord. Audio: macOS sampler."""
from pathlib import Path
import argparse,array,collections,importlib.metadata,json,math,re,shutil,subprocess,sys,tempfile,time,wave
ROOT=Path(__file__).resolve().parents[1]
PITCH_CLASSES={'C':0,'D':2,'E':4,'F':5,'G':7,'A':9,'B':11}
NAMES=['C','C#','D','Eb','E','F','F#','G','Ab','A','Bb','B']

def pitch_name(p):return NAMES[p%12]+str(p//12-1)
def note_number(text):
    if isinstance(text,int) and not isinstance(text,bool):p=text
    else:
        m=re.fullmatch(r'([A-Ga-g])([#b]?)(-?\d+)',str(text).replace('♯','#').replace('♭','b'))
        if not m:raise ValueError(f'Use an exact pitch with octave, e.g. F#3; got {text!r}')
        p=PITCH_CLASSES[m[1].upper()]+(1 if m[2]=='#' else -1 if m[2]=='b' else 0)+(int(m[3])+1)*12
    if not 0<=p<=127:raise ValueError(f'Pitch outside MIDI range: {text}')
    return p

def finite(value,name):
    x=float(value)
    if not math.isfinite(x):raise ValueError(f'{name} must be finite')
    return x

def assign_channels(notes):
    # Isolate overlapping occurrences of the same pitch so an old note-off
    # cannot stop the newer note. Different pitches may share a channel.
    held=collections.defaultdict(dict);result=[]
    for n in sorted(notes,key=lambda n:(n['start'],n['pitch'],n['end'])):
        pitch=n['pitch'];held[pitch]={c:e for c,e in held[pitch].items() if e>n['start']}
        channel=next((c for c in range(16) if c!=9 and c not in held[pitch]),None)
        if channel is None:raise ValueError('More than 15 overlapping copies of one pitch')
        held[pitch][channel]=n['end'];result.append(dict(n,channel=channel))
    return result

def validate_notes(raw,velocity):
    notes=[]
    for n in raw:
        if n.get('is_drum'):continue
        start=finite(n.get('start',0),'onset')
        end=finite(n['end'] if 'end' in n else start+n['duration'],'note end')
        if start<0 or end<=start:raise ValueError('Each note requires 0 <= start < end')
        pitches=n['notes'] if 'notes' in n else [n['pitch']]
        v=int(n.get('velocity',velocity))
        if not 1<=v<=127:raise ValueError('Velocity must be 1–127')
        for pitch in pitches:notes.append(dict(start=start,end=end,pitch=note_number(pitch),velocity=v))
    return assign_channels(notes)

def midi_notes(path):
    import mido
    active=collections.defaultdict(collections.deque);notes=[];t=0;pedal=False
    for msg in mido.MidiFile(path):
        t+=msg.time
        if msg.type=='control_change' and msg.control==64:pedal=True
        if msg.type=='note_on' and msg.velocity:active[(msg.channel,msg.note)].append((t,msg.velocity))
        elif msg.type in ('note_on','note_off') and active[(msg.channel,msg.note)]:
            start,v=active[(msg.channel,msg.note)].popleft()
            if t>start:notes.append(dict(start=start,end=t,pitch=msg.note,velocity=v,is_drum=msg.channel==9))
    if any(active.values()):raise ValueError('MIDI contains unclosed notes')
    if pedal:print('Note: replay uses key-held durations; sustain-pedal messages are not reconstructed.',file=sys.stderr)
    return notes

def write_midi(path,notes,duration):
    import mido
    mid=mido.MidiFile(ticks_per_beat=1000);track=mido.MidiTrack();mid.tracks.append(track)
    track.append(mido.MetaMessage('set_tempo',tempo=1000000,time=0))
    changes=[]
    for n in notes:changes.extend([(round(n['start']*1000),1,n),(round(n['end']*1000),0,n)])
    previous=0
    for tick,on,n in sorted(changes,key=lambda x:(x[0],x[1],x[2]['channel'],x[2]['pitch'])):
        track.append(mido.Message('note_on' if on else 'note_off',note=n['pitch'],channel=n['channel'],velocity=n['velocity'] if on else 0,time=tick-previous));previous=tick
    track.append(mido.MetaMessage('end_of_track',time=max(0,round(duration*1000)-previous)));mid.save(path)

def normalize_wav(path,temporary):
    peak=0;energy=0;count=0
    with wave.open(str(path),'rb') as src:
        if src.getsampwidth()!=2:raise ValueError('Renderer did not produce 16-bit PCM')
        params=src.getparams()
        while data:=src.readframes(8192):
            samples=array.array('h',data)
            if sys.byteorder!='little':samples.byteswap()
            peak=max(peak,max((abs(x) for x in samples),default=0));energy+=sum(x*x for x in samples);count+=len(samples)
    rms=math.sqrt(energy/max(1,count))/32768
    gain=min(.075/max(rms,1e-12),.65/max(peak/32768,1e-12)) if peak else 1
    with wave.open(str(path),'rb') as src,wave.open(str(temporary),'wb') as dst:
        dst.setparams(params)
        while data:=src.readframes(8192):
            samples=array.array('h',data)
            if sys.byteorder!='little':samples.byteswap()
            scaled=array.array('h',(max(-32768,min(32767,round(x*gain))) for x in samples))
            if sys.byteorder!='little':scaled.byteswap()
            dst.writeframesraw(scaled.tobytes())
    shutil.copyfile(temporary,path)
    return dict(gain=gain,input_peak=peak/32768,output_peak=peak/32768*gain,target_rms=.075,peak_limit=.65)

def make_ab(source,candidate,target,start,duration):
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg:raise ValueError('Source A/B needs FFmpeg; ordinary piano playback and WAV export do not.')
    probe=shutil.which('ffprobe')
    if probe:
        p=subprocess.run([probe,'-v','error','-select_streams','a:0','-show_entries','stream=duration:format=duration','-of','json',str(source)],capture_output=True,text=True)
        if p.returncode:raise ValueError('Cannot read source audio: '+p.stderr.strip())
        probe_data=json.loads(p.stdout);stream_duration=next((s.get('duration') for s in probe_data.get('streams',[]) if s.get('duration') not in (None,'N/A')),None)
        length=float(stream_duration or probe_data['format']['duration'])
        if start+duration>length+.02:raise ValueError(f'A/B range ends at {start+duration:.3f}s but source is only {length:.3f}s')
    # Preview-only level matching, with fixed durations and no pitch/time fitting.
    frames=round(duration*44100)
    common=f'loudnorm=I=-22:TP=-3:LRA=11,aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,apad=whole_len={frames},atrim=end_sample={frames},asetpts=N/SR/TB'
    filters=f'[0:a:0]asetpts=PTS-STARTPTS,atrim=start={start}:duration={duration},asetpts=PTS-STARTPTS,{common}[a];[1:a:0]atrim=duration={duration},asetpts=PTS-STARTPTS,{common}[b];anullsrc=r=44100:cl=stereo,atrim=end_sample=15435,asetpts=N/SR/TB[g];[a][g][b]concat=n=3:v=0:a=1[out]'
    proc=subprocess.run([ffmpeg,'-v','error','-y','-i',str(source),'-i',str(candidate),'-filter_complex',filters,'-map','[out]','-c:a','pcm_s16le',str(target)],capture_output=True,text=True)
    if proc.returncode:raise ValueError('A/B export failed: '+proc.stderr.strip())

def playback(path,volume,loop):
    child=None
    try:
        while True:
            child=subprocess.Popen(['/usr/bin/afplay','-v',str(volume),str(path)])
            code=child.wait()
            if code:raise ValueError('macOS audio playback failed')
            if not loop:break
    except KeyboardInterrupt:
        if child and child.poll() is None:
            child.terminate()
            try:child.wait(timeout=1)
            except subprocess.TimeoutExpired:child.kill();child.wait()
        print('\nStopped.')

def main():
    p=argparse.ArgumentParser(description='Play chord names or exact notes with the Mac piano. C4 = MIDI 60.')
    p.add_argument('chords',nargs='*',help='Chord symbols, e.g. "Dm7 G7 Cmaj7"; simple example voicings')
    g=p.add_mutually_exclusive_group();g.add_argument('--notes',help='Exact pitches: "D2 F#3 C4"');g.add_argument('--events',type=Path,help='Timed note JSON, starts/ends in seconds');g.add_argument('--input-midi',type=Path,help='Replay note events from MIDI')
    p.add_argument('--bpm',type=float,default=100);p.add_argument('--beats',type=float,default=2);p.add_argument('--hold','--seconds',dest='hold',type=float,help='Seconds per chord/exact-note group, overriding beats/BPM')
    p.add_argument('--octave',type=int,default=3,help='Root octave for chord symbols (default 3)');p.add_argument('--velocity',type=int,default=75)
    p.add_argument('--duration',type=float,help='Explicit candidate/A-B interval length in seconds');p.add_argument('--tail',type=float,default=.25,help='Release tail in standalone WAV (default .25 seconds)')
    p.add_argument('--wav',type=Path);p.add_argument('--midi',type=Path,help='Output note-only MIDI');p.add_argument('--json',type=Path,help='Output resolved note events/provenance')
    p.add_argument('--ab',type=Path,metavar='SOURCE',help='Alternate original then candidate, with 0.35s gap');p.add_argument('--start',type=float,default=0,help='Decoded-audio A/B crop start; candidate events remain relative to zero');p.add_argument('--ab-wav',type=Path)
    p.add_argument('--raw-level',action='store_true',help='Keep raw piano output level instead of normalizing preview');p.add_argument('--loop',action='store_true');p.add_argument('--no-play',action='store_true');p.add_argument('--dry-run',action='store_true',help='Resolve/print notes without rendering');p.add_argument('--volume',type=float,default=1,help='afplay playback volume 0–1, does not change WAV');p.add_argument('--gain',type=float,default=.3,help='Piano render gain 0–1');p.add_argument('--soundbank',type=Path);p.add_argument('--force',action='store_true');p.add_argument('--version',action='version',version='chordplay 0.1.0')
    a=p.parse_args()
    try:
        has_input=bool(a.notes is not None or a.events or a.input_midi)
        if bool(a.chords)==has_input:raise ValueError('Supply chord symbols OR exactly one of --notes/--events/--input-midi')
        for v,label in [(a.bpm,'BPM'),(a.beats,'beats')]:
            if finite(v,label)<=0:raise ValueError(label+' must be positive')
        if not 0<=finite(a.volume,'volume')<=1 or not 0<=finite(a.gain,'gain')<=1:raise ValueError('Volume and gain must be between 0 and 1')
        if not 1<=a.velocity<=127 or not 0<=a.octave<=8:raise ValueError('Invalid velocity or octave')
        if finite(a.start,'start')<0 or finite(a.tail,'tail')<0:raise ValueError('Start and tail cannot be negative')
        if a.ab_wav and not a.ab:raise ValueError('--ab-wav requires --ab SOURCE')
        if (a.events or a.input_midi) and a.hold is not None:raise ValueError('--hold applies to chord symbols or --notes; event inputs already have exact timing')
        hold=finite(a.hold,'hold') if a.hold is not None else a.beats*60/a.bpm
        if hold<=0:raise ValueError('Hold must be positive')
        raw=[];summary=[];nominal=None
        if a.chords:
            from jchord import Chord
            symbols=re.split(r'[\s,|]+',' '.join(a.chords).strip())
            for i,symbol in enumerate(symbols):
                symbol=symbol.replace('♭','b').replace('♯','#').replace('ø7','m7b5').replace('°7','dim7')
                if symbol in ('N','_'):summary.append(f'{symbol}: rest');continue
                try:chord=Chord.from_name(symbol).transpose((a.octave-4)*12);pitches=chord.midi()
                except Exception as e:raise ValueError(f'Unsupported chord {symbol!r}; use --notes for an exact voicing') from e
                for pitch in pitches:raw.append(dict(start=i*hold,end=(i+1)*hold,pitch=pitch,velocity=a.velocity))
                summary.append(symbol+' → '+' '.join(pitch_name(x) for x in pitches))
            nominal=len(symbols)*hold
            print('Chord symbols use simple example voicings; these are not recovered performance voicings.')
        elif a.notes is not None:
            raw=[dict(start=0,end=hold,pitch=note_number(x),velocity=a.velocity) for x in re.split(r'[\s,]+',a.notes.strip()) if x]
            if not raw:raise ValueError('--notes must contain at least one exact pitch')
            nominal=hold;summary=['Exact notes → '+' '.join(pitch_name(n['pitch']) for n in raw)]
        elif a.events:
            data=json.loads(a.events.read_text());raw=data if isinstance(data,list) else data.get('events',data.get('notes'))
            if not isinstance(raw,list):raise ValueError('JSON must be a note-event list, or contain events/notes')
        else:raw=midi_notes(a.input_midi)
        notes=validate_notes(raw,a.velocity)
        if nominal is None:nominal=max((n['end'] for n in notes),default=0)
        duration=finite(a.duration,'duration') if a.duration is not None else nominal
        if duration<=0 or duration+a.tail>=3600:raise ValueError('Duration must be positive and under one hour')
        notes=[dict(n,end=min(n['end'],duration)) for n in notes if n['start']<duration]
        inputs=[x.resolve() for x in [a.events,a.input_midi,a.ab] if x]
        outputs=[x for x in [a.wav,a.midi,a.json,a.ab_wav] if x]
        if len({x.resolve() for x in outputs})!=len(outputs):raise ValueError('Output paths must be distinct')
        for output in outputs:
            if output.resolve() in inputs:raise ValueError('An output cannot overwrite an input')
            if output.exists() and not a.force:raise ValueError(f'Output exists: {output}; use --force to replace it')
            output.parent.mkdir(parents=True,exist_ok=True)
        for line in summary:print(line)
        print(f'{len(notes)} note events · {duration:.3f}s · C4 = MIDI 60')
        metadata=dict(tool='chordplay 0.1.0',parser='jchord '+importlib.metadata.version('jchord'),duration=duration,events=notes,voicing='example' if a.chords else 'explicit events',sustain_pedal='not reconstructed',source=str(a.ab.resolve()) if a.ab else None,source_start=a.start if a.ab else None)
        if a.json:a.json.write_text(json.dumps(metadata,indent=2)+'\n');print('Events:',a.json)
        if a.midi:write_midi(a.midi,notes,duration);print('MIDI:',a.midi)
        if a.dry_run:return
        if a.no_play and not a.wav and not a.ab_wav:return
        with tempfile.TemporaryDirectory(prefix='chordplay-') as tmp:
            tmp=Path(tmp);request=tmp/'events.json';request.write_text(json.dumps(dict(duration=duration+a.tail,gain=a.gain,events=notes)))
            wav=a.wav or tmp/'piano.wav';cmd=[str(Path(sys.executable).absolute().parent/'piano-render'),str(request),str(wav)]
            if a.soundbank:cmd.append(str(a.soundbank))
            proc=subprocess.run(cmd,capture_output=True,text=True)
            if proc.returncode:raise ValueError(proc.stderr.strip() or 'Piano rendering failed')
            metadata['render']=json.loads(proc.stdout)
            if not a.raw_level:metadata['preview_level']=normalize_wav(wav,tmp/'normalized.wav')
            if a.wav:print('WAV:',wav)
            play=wav
            if a.ab:
                ab=a.ab_wav or tmp/'ab.wav';make_ab(a.ab,wav,ab,a.start,duration);play=ab
                print(f'A/B: original {a.start:.3f}–{a.start+duration:.3f}s → 0.35s gap → proposed notes (preview levels adjusted)')
                if a.ab_wav:print('A/B WAV:',ab)
            if a.json:a.json.write_text(json.dumps(metadata,indent=2)+'\n')
            if not a.no_play:
                print('Playing locally'+(' · repeat' if a.loop else '')+' · Ctrl+C to stop',flush=True)
                playback(play,a.volume,a.loop)
    except (ValueError,KeyError,TypeError,OSError) as e:p.exit(2,'chordplay: '+str(e)+'\n')
if __name__=='__main__':main()
