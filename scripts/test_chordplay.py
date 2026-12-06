"""Behavior checks against predetermined pitches, source intervals and real exports."""
from pathlib import Path
import array,json,os,queue,signal,subprocess,tempfile,threading,time,wave
import mido
ROOT=Path(__file__).resolve().parents[1];CLI=ROOT/'scripts/chordplay';checks=[]
def run(args,ok=True):
 p=subprocess.run([str(CLI),*map(str,args)],capture_output=True,text=True,timeout=15)
 assert (p.returncode==0)==ok,(args,p.returncode,p.stdout,p.stderr)
 if not ok:assert 'Traceback' not in p.stderr
 return p
with tempfile.TemporaryDirectory(prefix='chordplay-check-') as d:
 d=Path(d)
 expected={'D7':[50,54,57,60],'Dmaj7':[50,54,57,61],'Dm7':[50,53,57,60],
  'F#m7b5':[54,57,60,64],'F#7':[54,58,61,64],'C/E':[40,48,52,55],'D7/A':[45,50,54,57,60]}
 for symbol,pitches in expected.items():
  run([symbol,'--dry-run','--json',d/'notes.json','--force']);data=json.loads((d/'notes.json').read_text());assert [n['pitch'] for n in data['events']]==pitches,(symbol,data)
 checks.append('Seven independent expected chord pitch sets, including seventh qualities and slash basses')
 run(['CmajorTotallyWrong','--dry-run'],False);run(['--notes','D F#3 C4','--dry-run'],False)
 run(['C','--bpm','nan','--dry-run'],False);run(['C','--duration','-1','--dry-run'],False)
 checks.append('Invalid symbols, missing octaves, non-finite BPM and invalid durations rejected clearly')
 run(['--notes','D2 F#3 C4','--hold',1,'--wav',d/'exact.wav','--midi',d/'exact.mid','--json',d/'exact.json','--no-play'])
 data=json.loads((d/'exact.json').read_text());assert [n['pitch'] for n in data['events']]==[38,54,60]
 mid=mido.MidiFile(d/'exact.mid');on=[msg.note for msg in mid if msg.type=='note_on' and msg.velocity];assert on==[38,54,60]
 with wave.open(str(d/'exact.wav')) as f:
  assert f.getsampwidth()==2 and f.getframerate()==44100 and f.getnchannels()==2
  assert abs(f.getnframes()/44100-1.25)<1/44100
  a=array.array('h',f.readframes(f.getnframes()));assert 100<max(map(abs,a))<22000
 checks.append('Exact rootless bass/shell pitches preserved in real PCM WAV and MIDI; no extra fifth added')
 overlap=[dict(start=0,end=.8,pitch=60),dict(start=.4,end=1.2,pitch=60),dict(start=.25,end=.65,pitch=54)]
 (d/'overlap.json').write_text(json.dumps(overlap))
 run(['--events',d/'overlap.json','--midi',d/'overlap.mid','--json',d/'overlap-resolved.json','--dry-run'])
 data=json.loads((d/'overlap-resolved.json').read_text());c=[n['channel'] for n in data['events'] if n['pitch']==60];assert len(set(c))==2
 starts=[];t=0
 for msg in mido.MidiFile(d/'overlap.mid'):
  t+=msg.time
  if msg.type=='note_on' and msg.velocity:starts.append((round(t,3),msg.note))
 assert starts==[(0,60),(.25,54),(.4,60)],starts
 checks.append('Staggered onsets preserved to 1ms; overlapping copies of the same pitch use separate channels')
 run(['--notes','A4','--hold',.4,'--wav',d/'source.wav','--no-play'])
 run(['--notes','A4','--hold',.2,'--ab',d/'source.wav','--duration',.2,'--start',.1,'--ab-wav',d/'compare.wav','--no-play'])
 with wave.open(str(d/'compare.wav')) as f:assert abs(f.getnframes()/f.getframerate()-.75)<1/44100
 run(['C','--ab',d/'source.wav','--duration',2,'--ab-wav',d/'invalid.wav','--no-play'],False)
 checks.append('Source A/B WAV has exact 0.2s + 0.35s gap + 0.2s duration; out-of-range source crop rejected')
 subprocess.run(['ffmpeg','-v','error','-y','-i',str(d/'source.wav'),'-af','asetpts=PTS+0.4/TB','-c:a','aac',str(d/'offset.m4a')],check=True)
 run(['--notes','A4','--hold',.2,'--ab',d/'offset.m4a','--duration',.2,'--start',.1,'--ab-wav',d/'offset-compare.wav','--no-play'])
 with wave.open(str(d/'offset-compare.wav')) as f:
  assert abs(f.getnframes()/f.getframerate()-.75)<1/44100
  first=array.array('h',f.readframes(round(.2*f.getframerate())))
  assert max(map(abs,first))>100,'Nonzero container PTS produced a silent original segment'
 checks.append('Nonzero container timestamps reset before source crop; original segment remains audible')
 subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=440:duration=12','-c:a','pcm_s16le',str(d/'long-source.wav')],check=True)
 run(['--notes','A4','--hold','10.48','--ab',d/'long-source.wav','--duration','10.48','--ab-wav',d/'long-ab.wav','--no-play'])
 with wave.open(str(d/'long-ab.wav')) as f:assert f.getnframes()==939771,(f.getnframes(),f.getframerate())
 checks.append('Long A/B span has exact sample count after loudness processing: 10.48s + 0.35s + 10.48s')


 proc=subprocess.Popen([str(CLI),'--notes','A4','--hold','.2','--tail','.05','--loop','--volume','0'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
 seen=queue.Queue()
 def reader():
  for line in proc.stdout:
   if 'Playing locally' in line:seen.put(True);return
 thread=threading.Thread(target=reader,daemon=True);thread.start()
 try:seen.get(timeout=8)
 except queue.Empty:proc.kill();raise AssertionError('Playback did not start')
 time.sleep(.15);os.kill(proc.pid,signal.SIGINT);stdout,stderr=proc.communicate(timeout=3)
 assert proc.returncode==0 and 'Stopped.' in stdout,(stdout,stderr,proc.returncode)
 checks.append('Real macOS afplay accepts exported WAV; muted loop stops cleanly on SIGINT')

print('\n'.join('PASS '+x for x in checks))
