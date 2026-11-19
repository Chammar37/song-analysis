"""Connect the analyzer to its isolated separation worker and listening reports."""
import json
from pathlib import Path
import subprocess
import warnings

from config import runtime_python

import numpy as np
from scipy.io import wavfile


def separate(args,folder):
    python = runtime_python('separation')
    if not python.is_file():raise ValueError('Separation is not installed. Run make setup-separation in the song-analysis skill folder, or use --separate none.')
    args.out.mkdir(parents=True,exist_ok=True)
    job={'source':str(args.song),'song_folder':str(folder),'start':args.start,'duration':args.duration,'model':args.model,'mode':args.separate,'device':args.device}
    request=args.out/'separation-request.json';result=args.out/'separation.json'
    request.write_text(json.dumps(job,indent=2))
    command=[str(python),str(Path(__file__).parent/'separate_drums.py'),'--job',str(request),'--result',str(result)]
    with (args.out/'separation.log').open('w') as log:
        proc=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT)
        try:
            while True:
                try:code=proc.wait(timeout=30);break
                except subprocess.TimeoutExpired:print('Separation is running; progress is saved in',args.out/'separation.log',flush=True)
        except KeyboardInterrupt:
            proc.terminate()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
            raise
    if code:raise ValueError(f'Separation failed. See {args.out / "separation.log"}. Completed stages are reusable; incomplete stages will be retried.')
    return json.loads(result.read_text())


def listening_report(args,result,title):
    out=args.out
    drums=Path(result['drums_stage']);parts=Path(result['parts_stage']) if result['parts_stage'] else None
    paths={'original':drums/'original.wav','drums':drums/'drums.wav','bass':drums/'bass.wav'}
    if parts:
        paths.update({p.stem:p for p in sorted(parts.glob('*.wav'))})
    audition=out/'listen';audition.mkdir(exist_ok=True)
    data={};clips={}
    for name,path in paths.items():
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore', message=r'Chunk \(non-data\) not understood, skipping it.', category=wavfile.WavFileWarning)
            sr,x=wavfile.read(path)
        x=x.astype(np.float64)
        if sr!=44100 or x.ndim!=2 or x.shape[1]!=2 or not np.isfinite(x).all():raise ValueError('Invalid separated audio.')
        clip=x[:10*sr];rms=float(np.sqrt(np.mean(clip*clip)));peak=float(np.max(abs(clip)))
        gain=min(.07/max(rms,1e-12),.95/max(peak,1e-12))
        wavfile.write(audition/(name+'.wav'),sr,np.int16(np.clip(clip*gain,-1,1)*32767))
        data[name]={'stem':str(path),'audition':str(audition/(name+'.wav')),'gain_db':float(20*np.log10(max(gain,1e-12))),'seconds':len(clip)/sr,'rms_before':rms}
    (out/'listening.json').write_text(json.dumps(data,indent=2))
    lines=[f'# {title} — separated drums','',f'Song passage: {args.start:.2f}–{args.start+result["actual_duration"]:.2f} seconds.',
           '',f'First stage: **{args.model}**. Second stage: **neural DrumSep**.' if parts else f'First stage: **{args.model}**; no individual-drum split.',
           '',f'Device: {result["device"]}. Reused drums: {result["reused_drums"]}; reused parts: {result["reused_parts"]}.',
           '', 'Stereo float stems preserve headroom. Short listening copies use gain adjustment toward a common RMS target, capped to prevent clipping; this is not perceptual loudness matching. Gain is recorded in listening.json.',
           '', '| Signal | Listen (up to 10 seconds) | Full passage |','|---|---|---|']
    for name,item in data.items():lines.append(f'| {name.title()} | [Play WAV](<{item["audition"]}>) | [Float stem](<{item["stem"]}>) |')
    lines += ['',f'[Rhythm and transient analysis of the estimated drums](<{out / "analysis.md"}>)',
              '', 'Use chat audio players if the document preview cannot play these links. These are source estimates, not guaranteed isolated instruments or exact samples. Kick bleed, cymbal smearing and lost quiet hits require listening assessment.',
              '', 'Original source remains in the song folder. Analysis metrics use a mono 22.05 kHz copy of the drums estimate; the separated audio stays stereo 44.1 kHz. Individual parts have not been automatically identified beyond model output labels.']
    (out/'Results.md').write_text('\n'.join(lines)+'\n')
    # Ready-to-use embeds for the assistant; never assume a document preview can play them.
    (out/'chat-audio.md').write_text('\n\n'.join(f'**{name.title()}**\n\n![{name}](<{v["audition"]}>)' for name,v in data.items())+'\n')
    print('Listening report:',out/'Results.md',flush=True)
