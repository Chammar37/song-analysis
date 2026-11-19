#!/usr/bin/env python3
"""Stereo, padded neural drum extraction with verified resumable stage caching."""
import os
os.environ.setdefault('PYTORCH_ENABLE_MPS_FALLBACK','1')
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import random
import shutil
import subprocess
import time
import uuid

import numpy as np
import soundfile as sf
import torch
from demucs.apply import BagOfModels, apply_model
from demucs.hf import load_safetensors_model
from huggingface_hub import hf_hub_download
from huggingface_hub.errors import LocalEntryNotFoundError
import yaml

from config import cache_root
from separation_manifest import DRUMS, PARTS, SAMPLE_RATE as SR, completed_stage, sha
from demucs.pretrained import get_model
from song_library import lock, write_json

CACHE = cache_root()
DEMUCS_MODELS = json.loads(Path(__file__).with_name('demucs-models.json').read_text())
NEURAL_HASH='aefaa8543c9b9c75e22f5f32b53ab86dfe416457849af1383ff1aef83401423f'
NEURAL_URL='https://drive.google.com/uc?id=1-Dm666ScPkg8Gt2-lK3Ua0xOudWHZBGC'


def models_ready():
    repo=CACHE/'drumsep-model';repo.mkdir(parents=True,exist_ok=True)
    path=repo/'49469ca8.th'
    with lock(repo):
        if not path.exists() or sha(path)!=NEURAL_HASH:
            import gdown
            temp=repo/('download-'+uuid.uuid4().hex+'.part')
            try:
                gdown.download(NEURAL_URL,str(temp),quiet=False)
                if not temp.exists() or sha(temp)!=NEURAL_HASH:
                    raise ValueError('DrumSep download failed checksum verification; existing model was not replaced.')
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
    return repo


def load_model(name):
    if name == '49469ca8':
        return get_model(name, repo=models_ready())
    spec = DEMUCS_MODELS[name]
    paths = {}
    for filename, expected in spec['files'].items():
        options = dict(repo_id=spec['repo'], filename=filename, revision=spec['revision'])
        try:
            path = hf_hub_download(**options, local_files_only=True)
        except LocalEntryNotFoundError:
            path = hf_hub_download(**options)
        if sha(path) != expected:
            raise ValueError(f'Invalid checksum for {name}/{filename}. Remove the corrupted cache file and retry setup.')
        paths[filename] = Path(path)
    bag = yaml.safe_load(paths[f'{name}.yaml'].read_text())
    return BagOfModels(
        [load_safetensors_model(paths[f'{signature}.safetensors']) for signature in bag['models']],
        bag.get('weights'), bag.get('segment'),
    ).eval()


def device_name(request):
    if request=='auto':
        return 'cuda' if torch.cuda.is_available() else ('mps' if torch.backends.mps.is_available() else 'cpu')
    if request=='mps' and not torch.backends.mps.is_available():raise ValueError('MPS is unavailable; use --device cpu or auto.')
    if request=='cuda' and not torch.cuda.is_available():raise ValueError('CUDA is unavailable; use --device cpu or auto.')
    return request


def valid_cache(folder, settings):
    return completed_stage(folder, settings) is not None


def cache_stage(root,settings,produce):
    key=hashlib.sha256(json.dumps(settings,sort_keys=True).encode()).hexdigest()[:24]
    folder=root/key
    with lock(root/('lock-'+key)):
        if valid_cache(folder,settings):
            print('Reusing',settings['stage'],folder,flush=True)
            return folder,True
        # Invalid completed data is retained for inspection; never reused.
        if folder.exists():folder.rename(root/(key+'-invalid-'+uuid.uuid4().hex[:8]))
        work=root/(key+'-work-'+uuid.uuid4().hex[:8]);work.mkdir(parents=True)
        write_json(work/'status.json',{'status':'running','settings':settings})
        start=time.monotonic()
        try:
            details=produce(work)
            write_json(work/'status.json',{'status':'complete','elapsed_seconds':round(time.monotonic()-start,3)})
            files={str(p.relative_to(work)):sha(p) for p in work.rglob('*') if p.is_file()}
            write_json(work/'complete.json',{'settings':settings,'files':files,'details':details})
            if not valid_cache(work, settings):
                raise ValueError('Separation did not produce a valid completed stage.')
            work.rename(folder)
        except BaseException as e:
            write_json(work/'status.json',{'status':'failed','error':str(e),'settings':settings})
            raise
        return folder,False


def decode_stereo(path,start,duration,padding):
    begin=max(0,start-padding)
    r=subprocess.run(['ffmpeg','-nostdin','-v','error','-ss',str(begin),'-i',str(path),'-t',str(duration+start-begin+padding),'-map','0:a:0','-vn','-ar',str(SR),'-ac','2','-f','f32le','pipe:1'],capture_output=True,check=True)
    x=np.frombuffer(r.stdout,'<f4').reshape(-1,2).copy()
    offset=round((start-begin)*SR)
    count=min(round(duration*SR),len(x)-offset)
    if count<2*SR or not np.isfinite(x).all():raise ValueError('Selected passage must contain at least two seconds of finite audio.')
    if float(abs(x[offset:offset+count]).max())<1e-7:raise ValueError('The selected passage is silent.')
    gain=min(1.,.8/float(abs(x).max()))
    return x*gain,offset,count,gain,begin


def infer(model,x,device,seed):
    random.seed(seed)
    torch.manual_seed(seed)
    mix=torch.from_numpy(x.T.copy()).float()
    ref=mix.mean(0);mean=ref.mean();std=ref.std()
    # Anti-phase stereo can cancel the mono reference. Use total energy then.
    if std<1e-7:std=mix.std();mean=mix.mean()
    if std<1e-7:return {name:np.zeros_like(x) for name in model.sources}
    with torch.no_grad():
        result=apply_model(model,((mix-mean)/std)[None],device=device,shifts=1,split=True,overlap=.25,segment=7,progress=False)[0].cpu()*std+mean
    values={name:y.numpy().T for name,y in zip(model.sources,result,strict=True)}
    if not all(y.shape==x.shape and np.isfinite(y).all() for y in values.values()):raise ValueError('Invalid model output: shape or finite-value check failed.')
    return values


def verify_audio(folder, names, frames):
    for name in names:
        info = sf.info(folder / name)
        if (info.samplerate, info.channels, info.subtype, info.frames) != (SR, 2, 'FLOAT', frames):
            raise ValueError(f'Invalid separation audio format or frame count for {name}.')


def execute(job):
    source=Path(job['source']);song=Path(job['song_folder']);device=device_name(job.get('device','auto'))
    versions={p:importlib.metadata.version(p) for p in ['demucs','torch','numpy','soundfile']}
    common={'source_sha256':sha(source),'start':job['start'],'duration':job['duration'],'padding':2,'sr':SR,'channels':2,'seed':133,'device':device,'shifts':1,'overlap':.25,'segment':7,'versions':versions,'worker_sha256':sha(__file__)}
    common['ffmpeg'] = subprocess.check_output(['ffmpeg', '-version'], text=True).splitlines()[0]
    settings={**common,'stage':'drums','model':job['model'],'checkpoint':DEMUCS_MODELS[job['model']]}
    def first(work):
        x,offset,count,gain,begin=decode_stereo(source,job['start'],job['duration'],2)
        sf.write(work/'padded-input.wav',x,SR,subtype='FLOAT')
        sf.write(work/'original.wav',x[offset:offset+count],SR,subtype='FLOAT')
        model=load_model(job['model'])
        if set(model.sources) != {Path(name).stem for name in DRUMS} or model.samplerate != SR or model.audio_channels != 2:
            raise ValueError('Unexpected first-stage model sources, sample rate, or channel count.')
        values=infer(model,x,device,133)
        for name,y in values.items():
            sf.write(work/(name+'.wav'),y[offset:offset+count],SR,subtype='FLOAT')
        sf.write(work/'padded-drums.wav',values['drums'],SR,subtype='FLOAT')
        verify_audio(work, ('original.wav', *DRUMS), count)
        verify_audio(work, ('padded-input.wav', 'padded-drums.wav'), len(x))
        return {'offset_frames':offset,'frames':count,'input_gain':gain,'padded_start':begin,'actual_duration':count/SR,'model_sources':model.sources}
    drums,reused_drums=cache_stage(song/'separations',settings,first)
    record=json.loads((drums/'complete.json').read_text());details=record['details']
    parts=None;reused_parts=None
    if job['mode']=='parts':
        psettings={**common,'stage':'parts','parent':drums.name,'parent_sha256':sha(drums/'padded-drums.wav'),'model':'49469ca8','checkpoint_sha256':NEURAL_HASH}
        def second(work):
            x,sr=sf.read(drums/'padded-drums.wav',dtype='float32',always_2d=True)
            if sr != SR or x.shape[1] != 2 or not np.isfinite(x).all():
                raise ValueError('Invalid input audio for DrumSep.')
            model = load_model('49469ca8')
            names = dict(zip(('bombo', 'redoblante', 'platillos', 'toms'), (Path(p).stem for p in PARTS)))
            if set(model.sources) != set(names) or model.samplerate != SR or model.audio_channels != 2:
                raise ValueError('Unexpected DrumSep model sources, sample rate, or channel count.')
            values=infer(model,x,device,133)
            for name,y in values.items():
                sf.write(work/(names.get(name,name)+'.wav'),y[details['offset_frames']:details['offset_frames']+details['frames']],SR,subtype='FLOAT')
            verify_audio(work, PARTS, details['frames'])
            return {'sources':names,'input_stage':str(drums),'actual_duration':details['actual_duration']}
        parts,reused_parts=cache_stage(song/'separations',psettings,second)
    return {'drums_stage':str(drums),'parts_stage':str(parts) if parts else None,'reused_drums':reused_drums,'reused_parts':reused_parts,'device':device,'start':job['start'],**details}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--setup-models',action='store_true');p.add_argument('--job',type=Path);p.add_argument('--result',type=Path)
    p.add_argument('--model', choices=DEMUCS_MODELS, default='htdemucs_ft')
    p.add_argument('--mode', choices=['drums', 'parts'], default='parts')
    a=p.parse_args()
    if a.setup_models:
        for name in (a.model, '49469ca8') if a.mode == 'parts' else (a.model,):
            print('Checking model',name,flush=True);load_model(name)
        print('Models ready; hardware:',device_name('auto'));return
    if not a.job or not a.result:p.error('--job and --result are required')
    result=execute(json.loads(a.job.read_text()));write_json(a.result,result)

if __name__=='__main__':main()
