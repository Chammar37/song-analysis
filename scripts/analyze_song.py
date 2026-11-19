#!/usr/bin/env python3
"""Inspect a song excerpt; never synthesize audio or claim exact drum identification."""
import argparse
import csv
import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import re
import tempfile
from copy import copy
from config import library_root
from separation_manifest import sha
from song_library import archive_report, claim_run, lock, read_song, register, run_id, songs, write_json

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt, stft, find_peaks, correlate
from scipy.ndimage import median_filter

SR = 22050
HOP = 256
BANDS = {'low': (35, 180), 'mid': (180, 4000), 'high': (4000, 10000)}


def youtube_url(value):
    """Canonicalize a single video; never follow playlists or unrelated hosts."""
    parsed = urlparse(value)
    if parsed.scheme not in ('http', 'https'):
        raise ValueError('Use an HTTPS YouTube or YouTube Music link.')
    if parsed.hostname == 'youtu.be':
        video = parsed.path.strip('/')
    elif parsed.hostname in ('youtube.com', 'www.youtube.com', 'music.youtube.com', 'm.youtube.com'):
        video = parse_qs(parsed.query).get('v', [''])[0]
        if not video and parsed.path.startswith(('/shorts/', '/embed/')):
            video = parsed.path.split('/')[2]
    else:
        raise ValueError('Only YouTube and YouTube Music video URLs are supported.')
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video):
        raise ValueError('Provide a single-song/video URL, not a playlist or channel.')
    return f'https://www.youtube.com/watch?v={video}'


def download_song(url, folder):
    try:
        from yt_dlp import YoutubeDL
        from yt_dlp.utils import DownloadError
    except ImportError as exc:
        raise ValueError('Install URL support with: python -m pip install -U "yt-dlp[default]"') from exc
    canonical = youtube_url(url)
    video_id = parse_qs(urlparse(canonical).query)['v'][0]
    cache_record = folder / f'{video_id}.download.json'
    with lock(folder / '.locks' / video_id):
        try:
            entry = json.loads(cache_record.read_text())
            name = entry['file']
            if Path(name).name == name and name.startswith(video_id + '.'):
                path = folder / name
                if path.is_file() and not path.is_symlink() and sha(path) == entry['sha256']:
                    return path, {**entry['metadata'], 'input_url': url}
        except (OSError, ValueError, TypeError, KeyError):
            pass
        with tempfile.TemporaryDirectory(prefix='.download-', dir=folder) as work:
            options = {'format': 'bestaudio/best', 'noplaylist': True,
                       'outtmpl': str(Path(work) / '%(id)s.%(ext)s'),
                       'noprogress': True, 'socket_timeout': 30, 'retries': 2,
                       'js_runtimes': {name: {'path': shutil.which(name)}
                                       for name in ('deno', 'node') if shutil.which(name)}}
            try:
                with YoutubeDL(options) as downloader:
                    info = downloader.extract_info(canonical, download=True)
                    if not info or info.get('id') != video_id or info.get('_type') == 'playlist':
                        raise ValueError('The expected single video was not returned.')
                    path = Path(downloader.prepare_filename(info))
            except DownloadError as exc:
                raise ValueError(f'yt-dlp could not download this song: {exc}\n'
                                 'Use a local audio file or update the YouTube dependency lock.') from exc
            if not path.is_file() or not path.stat().st_size:
                raise ValueError('yt-dlp completed without a usable audio file.')
            target = folder / path.name
            metadata = {key: info.get(key) for key in ('id', 'title', 'artist', 'uploader', 'duration', 'webpage_url')}
            metadata['input_url'] = url
            digest = sha(path)
            path.replace(target)
            write_json(target.with_suffix('.source.json'), metadata)
            write_json(cache_record, {'sha256': digest, 'metadata': metadata, 'file': target.name})
            return target, metadata


def write_audio(path, audio):
    # Fixed attenuation only when needed. No normalization of individual hits.
    audio = audio / max(1., float(np.max(np.abs(audio))) / .98)
    wavfile.write(path, SR, (np.clip(audio, -1, 1)*32767).astype(np.int16))


def decode(path, start, duration):
    if not shutil.which('ffmpeg'):
        raise ValueError('ffmpeg is required to read WAV, MP3, FLAC, M4A and other audio formats.')
    result = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', str(start), '-i', str(path),
                             '-t', str(duration), '-map', '0:a:0', '-vn', '-ac', '1', '-ar', str(SR),
                             '-f', 'f32le', 'pipe:1'], capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors='replace'))
    x = np.frombuffer(result.stdout, dtype='<f4').astype(float)
    if len(x) < SR*2 or not np.isfinite(x).all():
        raise ValueError('Choose an excerpt with at least two seconds of valid audio.')
    if np.max(np.abs(x)) < 1e-7:
        raise ValueError('The selected excerpt is silent.')
    return x


def detect(flux, times):
    scale = max(float(np.percentile(flux, 95)), 1e-12)
    strength = flux/scale
    baseline = median_filter(strength, size=43)
    peaks, props = find_peaks(strength, height=baseline+.15, prominence=.12,
                             distance=max(1, round(.075*SR/HOP)))
    return [(int(i), float(times[i]), float(strength[i])) for i in peaks], strength


def tempo_candidates(flux):
    if np.max(flux) < 1e-12:
        return []
    centered = flux - flux.mean()
    ac = correlate(centered, centered, mode='full', method='fft')[len(flux)-1:]
    lags = np.arange(max(1, round(SR/HOP*60/180)), min(len(ac), round(SR/HOP*60/70)+1))
    if len(lags) < 3:
        return []
    score = ac[lags] / max(float(ac[0]), 1e-12)
    peaks, _ = find_peaks(score)
    # Candidates only; repeated hats and syncopation can dominate correlation.
    ranked = sorted(peaks, key=lambda i: score[i], reverse=True)[:3]
    return [{'bpm': round(float(60*SR/HOP/lags[i]), 1),
             'periodicity_score': round(float(score[i]), 3)} for i in ranked if score[i] > 0]


def analyze(args):
    x = decode(args.song, getattr(args, 'audio_start', args.start), args.duration)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    (out/'excerpts').mkdir(exist_ok=True)
    f, times, spectrum = stft(x, fs=SR, nperseg=1024, noverlap=1024-HOP,
                              boundary=None, padded=False)
    magnitude = np.abs(spectrum)
    power = magnitude**2
    flux = np.maximum(np.diff(magnitude, axis=1, prepend=magnitude[:, :1]), 0)
    # Compress bin magnitudes to make quiet high-frequency events visible.
    compressed = np.log1p(magnitude*100)
    compressed_flux = np.maximum(np.diff(compressed, axis=1, prepend=compressed[:, :1]), 0)
    full_flux = compressed_flux.sum(axis=0)
    tempo = tempo_candidates(full_flux)
    events = []
    bands = {}
    energy_total = max(float(power.sum()), 1e-12)
    for name, (low, high) in BANDS.items():
        mask = (f >= low) & (f < high)
        band_flux = compressed_flux[mask].sum(axis=0)
        hits, strength = detect(band_flux, times)
        filtered = sosfilt(butter(3, [low, high], btype='bandpass', fs=SR, output='sos'), x)
        write_audio(out/f'{name}-focus.wav', filtered)
        bands[name] = {'frequency_hz': [low, high],
                       'energy_fraction': round(float(power[mask].sum()/energy_total), 4),
                       'onset_count': len(hits),
                       'onsets_per_second': round(len(hits)/(len(x)/SR), 2)}
        chosen = []
        for i, seconds, strength_value in sorted(hits, key=lambda h: h[2], reverse=True):
            if all(abs(seconds-previous) > 1 for previous in chosen):
                chosen.append(seconds)
            if len(chosen) >= 4:
                break
        for index, seconds in enumerate(sorted(chosen), 1):
            begin = max(0, int((seconds-.12)*SR))
            end = min(len(x), int((seconds+.65)*SR))
            # Both files derive from the same recording, not synthesized samples.
            write_audio(out/'excerpts'/f'{name}-{index}-mix.wav', x[begin:end])
            write_audio(out/'excerpts'/f'{name}-{index}-focus.wav', filtered[begin:end])
        bands[name]['example_timestamps_seconds'] = [round(args.start+t, 3) for t in sorted(chosen)]
        for i, seconds, strength_value in hits:
            events.append({'band': name, 'song_seconds': round(args.start+seconds, 4),
                           'excerpt_seconds': round(seconds, 4), 'relative_strength': round(strength_value, 4)})
    write_audio(out/'reference-excerpt.wav', x)
    # Two-second summaries reveal changes in intensity and spectral balance.
    sections = []
    for begin in np.arange(0, len(x)/SR, 2):
        mask = (times >= begin) & (times < begin+2)
        chunk = x[int(begin*SR):int((begin+2)*SR)]
        if not len(chunk) or not mask.any():
            continue
        sections.append({'song_seconds': round(args.start+float(begin), 3),
                         'rms_dbfs': round(float(20*np.log10(max(np.sqrt(np.mean(chunk**2)), 1e-12))), 2),
                         **{name+'_energy': round(float(power[(f >= lo)&(f < hi)][:, mask].sum()), 6)
                            for name, (lo, hi) in BANDS.items()}})
    report = {'source': str(getattr(args, 'original_source', args.song).resolve()), 'analysis_input': str(args.song.resolve()), 'analysis_target': getattr(args, 'analysis_target', 'full mix'), 'download': getattr(args, 'download_metadata', None), 'excerpt_start_seconds': args.start,
              'excerpt_duration_seconds': round(len(x)/SR, 3), 'analysis_sample_rate': SR,
              'tempo_candidates': tempo, 'bands': bands,
              'limitations': ['Frequency filtering is not source separation.',
                              'Onsets are changes in spectral energy, not confirmed drum hits.',
                              'Tempo candidates may reflect half/double time or subdivisions.',
                              'No exact drum model, sample source, key, chord or instrument identification is performed.',
                              'Audio is downmixed to mono for analysis; stereo placement is not assessed.']}
    (out/'analysis.json').write_text(json.dumps(report, indent=2))
    for name, rows in [('onsets.csv', sorted(events, key=lambda e:e['song_seconds'])), ('timeline.csv', sections)]:
        with (out/name).open('w', newline='') as handle:
            fields = list(rows[0]) if rows else ['band', 'song_seconds', 'excerpt_seconds', 'relative_strength']
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    title = (getattr(args, 'download_metadata', None) or {}).get('title') or args.song.name
    lines = ['# Song building blocks', '', f'Source: **{title}**', '',
             f"Analyzed {args.start:.2f}–{args.start+len(x)/SR:.2f} seconds. Metrics and listening aids here are mono. Analysis target: {getattr(args, 'analysis_target', 'full mix')}.", '',
             '[Analyzed signal excerpt](reference-excerpt.wav)', '', '## Rhythm', '']
    if tempo:
        lines += ['Candidate tempos: '+', '.join(f"**{v['bpm']} BPM** (periodicity {v['periodicity_score']})" for v in tempo)+'.',
                  'These are hypotheses, not confidence percentages. Tap along to check half/double time.', '']
    else:
        lines += ['No useful periodicity candidate was found in the 70–180 BPM search range.', '']
    lines += ['## Listening layers', '', '| Layer | Energy share | Detected onsets | Possible contributors to check by ear |',
              '|---|---:|---:|---|']
    interpretations = {'low': 'Kick, bass notes, low toms; bass can dominate this band.',
                       'mid': 'Snare/clap body, rimshots, congas, vocals, chords.',
                       'high': 'Hats, shakers, cymbals, clap noise, vocal sibilance.'}
    for name, band in bands.items():
        lines.append(f"| [{name.title()} focus]({name}-focus.wav) | {band['energy_fraction']:.1%} | {band['onset_count']} | {interpretations[name]} |")
    lines += ['', 'Energy shares refer to the analyzed signal, not confirmed individual instruments. The selected bands exclude some frequencies.',
              'Filtered layers still contain overlapping instruments and are not isolated stems.', '',
              '## Transient examples', '', 'Each example includes context before the detected onset. Timestamps refer to the original song.', '']
    for name, band in bands.items():
        for index, seconds in enumerate(band['example_timestamps_seconds'], 1):
            lines.append(f'- {name.title()} at {seconds:.3f}s: [mix](excerpts/{name}-{index}-mix.wav) · [frequency focus](excerpts/{name}-{index}-focus.wav)')
    lines += ['', '## Questions to resolve together', '',
              '- Low hits: short kick thumps or sustained bass notes? Do both overlap?',
              '- Backbeat: noisy clap bursts, a pitched snare body, rimshot, or a combination?',
              '- Top end: metallic hats, softer shakers, open cymbal tails, or several layers?',
              '- Groove: which accents repeat, and which hits fall between the main beats?',
              '- Processing: how dry, distorted, filtered or reverberant are the sounds?', '',
              'Exact machine/sample identification needs listening evidence or documented production sources; these measurements cannot establish it.', '',
              'Detailed data: [analysis](analysis.json), [onsets](onsets.csv), [two-second timeline](timeline.csv).']
    document='\n'.join(lines)+'\n'
    document=re.sub(r'\]\(([^)]+)\)', lambda m: '](' + ('<' + str((out/m[1]).resolve()) + '>' if not m[1].startswith(('http:', 'https:')) else m[1]) + ')', document)
    (out/'analysis.md').write_text(document)
    print(out/'analysis.md')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('song', help='Local audio file or single-song YouTube/YouTube Music URL')
    parser.add_argument('--download-dir', type=Path, default=None, help='Downloaded audio cache')
    parser.add_argument('--start', type=float, default=0, help='Start time in seconds')
    parser.add_argument('--duration', type=float, default=60, help='Excerpt length, default 60 seconds, max 600')
    parser.add_argument('--out', type=Path, help='Empty report folder; default unique run in the song library')
    parser.add_argument('--separate', choices=['none','drums','parts'], default='none', help='Analyze the mix by default or select a separation mode')
    parser.add_argument('--model', choices=['htdemucs','htdemucs_ft'], default='htdemucs_ft')
    parser.add_argument('--device', choices=['auto','mps','cuda','cpu'], default='auto')
    parser.add_argument('--library', type=Path, help='Persistent library; defaults to SONG_ANALYSIS_LIBRARY or ~/Music/producing/Song Analysis')
    args = parser.parse_args()
    args.library = library_root(args.library)
    args.download_dir = (args.download_dir or args.library/'downloads').expanduser().resolve()
    if args.out:
        args.out = args.out.expanduser().resolve()
        if args.out.exists() and (not args.out.is_dir() or any(args.out.iterdir())):
            parser.error('--out must be an empty or new directory; earlier reports are preserved.')
    if not np.isfinite(args.start) or args.start < 0 or not np.isfinite(args.duration) or not 2 <= args.duration <= 600:
        parser.error('Start must be nonnegative; duration must be 2–600 seconds.')
    try:
        if not shutil.which('ffmpeg'):
            raise ValueError('Install ffmpeg before downloading or analyzing audio.')
        args.download_metadata = None
        if args.song.startswith(('http://', 'https://')):
            canonical = youtube_url(args.song)
            video_id = parse_qs(urlparse(canonical).query)['v'][0]
            existing = None
            for folder, item in songs(args.library):
                source = folder / item['source_file']
                if (item['id'] == 'youtube-' + video_id and source.is_file()
                        and sha(source) == item['sha256']):
                    existing = (source, item['provenance'])
                    break
            if existing:
                args.song, args.download_metadata = existing
                print('Using library recording:', args.song, flush=True)
            else:
                args.song, args.download_metadata = download_song(args.song, args.download_dir)
        else:
            args.song = Path(args.song).expanduser()
            if not args.song.is_file():
                raise ValueError('Provide an existing local audio file or YouTube Music URL.')
        if not args.download_metadata:
            sidecar = args.song.with_suffix('.source.json')
            if sidecar.is_file():
                args.download_metadata = json.loads(sidecar.read_text())
        song_folder = register(args.song, args.download_metadata, args.library)
        record = read_song(song_folder)
        args.song = song_folder/record['source_file']
        args.download_metadata = record['provenance'] or None
        args.out = args.out or song_folder/'analyses'/run_id()
        claim_run(args.out)
        args.original_source = args.song
        if args.separate != 'none':
            from pipeline import separate, listening_report
            result = separate(args, song_folder)
            measured = copy(args)
            measured.song = Path(result['drums_stage'])/'drums.wav'
            measured.audio_start = 0
            measured.analysis_target = 'estimated drums stem'
            analyze(measured)
            listening_report(args,result,record['title'])
        else:
            analyze(args)
        write_json(args.out / '.run.json', {'status': 'complete'})
        saved = archive_report(song_folder, args.out)
        print(f'Library analysis: {saved}')
    except KeyboardInterrupt:
        parser.exit(130, 'Interrupted. Completed separation stages remain reusable.\n')
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'Audio analysis failed: {exc}\n')


if __name__ == '__main__':
    main()
