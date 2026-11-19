#!/usr/bin/env python3
"""Persistent song records, immutable analysis runs, and curated samples."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import uuid

from config import library_root
from separation_manifest import sha

DEFAULT_ROOT = library_root()
CATEGORIES = ('Drums/Kicks', 'Drums/Snares & Claps', 'Drums/Hats & Cymbals',
              'Drums/Percussion', 'Drums/Breaks & Loops', 'Bass', 'Keys & Synths',
              'Guitar & Strings', 'Vocals', 'FX & Textures', 'Unsorted')


def stamp():
    return datetime.now(timezone.utc).isoformat()


def run_id():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]


def slug(s):
    return re.sub(r'[^\w.-]+', '-', s, flags=re.UNICODE).strip('-.')[:100] or 'song'


def atomic_text(path, text):
    temp = path.with_name('.write-' + uuid.uuid4().hex)
    try:
        temp.write_text(text, encoding='utf-8')
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def write_json(path, data):
    atomic_text(path, json.dumps(data, indent=2, allow_nan=False) + '\n')


@contextmanager
def lock(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root/'.library.lock').open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def read_song(folder):
    record = json.loads((folder / 'song.json').read_text())
    if (not isinstance(record, dict)
            or any(not isinstance(record.get(key), str) or not record[key]
                   for key in ('id', 'title', 'sha256', 'source_file'))
            or not re.fullmatch(r'[0-9a-f]{64}', record['sha256'])
            or not isinstance(record.get('artist', ''), str)
            or not isinstance(record.get('provenance', {}), dict)):
        raise ValueError('Invalid song manifest')
    relative = Path(record['source_file'])
    if (relative.parent != Path('source') or (folder / relative).is_symlink()
            or not (folder / relative).resolve().is_relative_to((folder / 'source').absolute())):
        raise ValueError('Source path is outside its song folder')
    return record


def songs(root):
    for manifest in sorted((root / 'songs').glob('*/song.json')):
        try:
            folder = manifest.parent
            if folder.is_symlink() or manifest.is_symlink():
                continue
            yield folder, read_song(folder)
        except (OSError, ValueError, TypeError, RuntimeError):
            continue


def claim_run(out):
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError('--out must be a new or empty directory; earlier reports are preserved.')
    with (out / '.run.json').open('x', encoding='utf-8') as handle:
        json.dump({'status': 'running'}, handle)


def latest_report(run):
    try:
        marker = run / '.run.json'
        if marker.is_file() and json.loads(marker.read_text()).get('status') != 'complete':
            return None
        if (run / 'Results.md').is_file():
            listening = run / 'listening.json'
            if not listening.is_file() or json.loads(listening.read_text()).get('status', 'complete') == 'complete':
                return run / 'Results.md'
        elif (run / 'analysis.md').is_file() and (run / 'analysis.json').is_file():
            return run / 'analysis.md'
    except (OSError, ValueError, AttributeError):
        pass
    return None


def refresh(root):
    records = [dict(record, folder=str(folder.relative_to(root))) for folder, record in songs(root)]
    lines = ['# Song Analysis Library', '', 'Recordings, analysis history, findings and curated samples.', '']
    for item in records:
        folder = root / item['folder']
        reports = [report for run in (folder / 'analyses').iterdir()
                   if (report := latest_report(run))] if (folder / 'analyses').is_dir() else []
        report = max(reports, key=lambda path: path.stat().st_mtime_ns, default=None)
        latest = f' · [latest results](<{report}>)' if report else ''
        lines.append(f"- **{item['title']}** — {item.get('artist') or 'Unknown artist'} · [findings](<{folder / 'findings.md'}>) · [folder](<{folder}>){latest}")
    write_json(root / 'index.json', records)
    atomic_text(root / 'Library.md', '\n'.join(lines) + '\n')


def copy_verified(source, target, digest):
    temp = target.with_name('.copy-' + uuid.uuid4().hex)
    try:
        shutil.copy2(source, temp)
        if sha(temp) != digest:
            raise ValueError('Source changed while it was being copied. Retry with a stable file.')
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def register(source, metadata=None, root=None):
    root = library_root(root)
    source = Path(source).expanduser().resolve()
    metadata = {} if metadata is None else metadata
    if (not isinstance(metadata, dict)
            or any(metadata.get(key) is not None and not isinstance(metadata[key], str)
                   for key in ('id', 'title', 'artist', 'uploader'))):
        raise ValueError('Invalid source metadata')
    digest = sha(source)
    identity = 'youtube-' + metadata['id'] if metadata.get('id') else 'file-' + digest
    with lock(root):
        ids = set()
        for folder, existing in songs(root):
            ids.add(existing['id'])
            if existing['sha256'] == digest:
                target = folder / existing['source_file']
                if not target.is_file() or sha(target) != digest:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    copy_verified(source, target, digest)
                export_full_song(folder)
                refresh(root)
                return folder
        if identity in ids:
            identity += '-revision-' + digest[:12]
        title = metadata.get('title') or source.stem
        artist = metadata.get('artist') or metadata.get('uploader') or ''
        base = slug(f'{artist} - {title}').encode()[:110].decode('utf-8', errors='ignore')
        suffix = slug(identity).encode()[:90].decode('utf-8', errors='ignore')
        folder = root / 'songs' / (base + '--' + suffix)
        if folder.exists():
            folder = folder.with_name(folder.name + '-' + uuid.uuid4().hex[:12])
        folder.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.register-', dir=root) as work:
            staged = Path(work) / 'song'
            for sub in ('source', 'analyses', 'samples'):
                (staged / sub).mkdir(parents=True, exist_ok=True)
            relative = Path('source') / ('recording' + source.suffix)
            copy_verified(source, staged / relative, digest)
            record = dict(id=identity, title=title, artist=artist, sha256=digest,
                          added_at=stamp(), source_file=str(relative), provenance=metadata)
            write_json(staged / 'song.json', record)
            atomic_text(staged / 'findings.md', f'# {title}\n\n## Findings\n\nNo reviewed findings saved yet.\n\n## Open questions\n\nExact drum identities and sample sources remain unverified.\n')
            staged.rename(folder)
        export_full_song(folder)
        refresh(root)
        return folder


def archive(source, report, metadata=None, root=None):
    return archive_report(register(source, metadata, root), report)


def archive_report(folder, report):
    report = Path(report).resolve()
    if report.parent == folder / 'analyses':
        target = report
    else:
        target = folder / 'analyses' / run_id()
        with tempfile.TemporaryDirectory(prefix='.archive-', dir=folder) as work:
            staged = Path(work) / 'report'
            shutil.copytree(report, staged)
            for document in staged.rglob('*'):
                if document.is_file() and document.suffix in ('.md', '.json'):
                    document.write_text(document.read_text().replace(str(report), str(target)))
            info_file = staged / 'analysis.json'
            if info_file.exists():
                info = json.loads(info_file.read_text())
                info['original_analysis_source'] = info.get('source')
                info['source'] = str(folder / read_song(folder)['source_file'])
                write_json(info_file, info)
            staged.rename(target)
    root = folder.parent.parent
    with lock(root):
        refresh(root)
    return target


def append_note(folder, note_file, kind):
    folder = Path(folder).resolve()
    if not (folder/'song.json').is_file():
        raise ValueError('Choose a library song folder containing song.json')
    with lock(folder):
        with (folder/'findings.md').open('a') as f:
            f.write(f'\n## {kind} — {stamp()}\n\n'+Path(note_file).read_text().strip()+'\n')


def readable_name(value):
    return re.sub(r'\s+', ' ', re.sub(r'[/\\:<>"|?*\x00-\x1f]', '-', value)).strip(' .')[:70] or 'Unknown'


def full_song_path(song, root):
    name = ' - '.join(readable_name(v) for v in
                      (song.get('artist') or 'Unknown Artist', song['title']))
    while len(name.encode('utf-8')) > 180:
        name = name[:-1]
    suffix = '.wav' if Path(song['source_file']).suffix.lower() == '.wav' else '.mp3'
    return root / f"{name} [{song['sha256'][:12]}]{suffix}"


def verified_full_song(song, root, checksum=sha):
    target = full_song_path(song, root)
    try:
        if target.is_symlink() or not target.is_file():
            return None
        expected = song['sha256']
        if Path(song['source_file']).suffix.lower() not in ('.wav', '.mp3'):
            info = json.loads(target.with_suffix('.mp3.json').read_text())
            if info['source_sha256'] != expected:
                return None
            expected = info['sha256']
        return target if checksum(target) == expected else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def export_full_song(folder):
    """Expose an integrity-checked full recording with a readable filename."""
    folder = Path(folder).resolve()
    song = read_song(folder)
    source = folder / song['source_file']
    if sha(source) != song['sha256']:
        raise ValueError('Archived audio differs from its checksum. Re-import the original recording to repair it.')
    root = folder.parent.parent.parent / 'Full Songs'
    target = full_song_path(song, root)
    with lock(root):
        if verified_full_song(song, root):
            return target
        if source.suffix.lower() in ('.wav', '.mp3'):
            copy_verified(source, target, song['sha256'])
        else:
            temp = target.with_name('.encode-' + uuid.uuid4().hex + '.mp3')
            try:
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(source),
                                '-map', '0:a:0', '-vn', '-c:a', 'libmp3lame',
                                '-b:a', '320k', '-metadata', 'title=' + song['title'],
                                '-metadata', 'artist=' + song.get('artist', ''), str(temp)], check=True)
                info = {'source_sha256': song['sha256'], 'sha256': sha(temp)}
                temp.replace(target)
                write_json(target.with_suffix('.mp3.json'), info)
            finally:
                temp.unlink(missing_ok=True)
    return target


def export_sample(folder, source, category='Unsorted', sounds_root=None, label=None, artist=None):
    """Copy a curated archive sample into the instrument library, preserving provenance."""
    if category not in CATEGORIES:
        raise ValueError('Choose a supported sound category')
    folder, source = Path(folder).resolve(), Path(source).resolve()
    if source.parent != folder/'samples':
        raise ValueError('Export a curated file from this song\'s samples folder')
    song = json.loads((folder/'song.json').read_text())
    info = json.loads(source.with_suffix(source.suffix+'.json').read_text())
    if info['song_id'] != song['id']:
        raise ValueError('Sample provenance does not match the song')
    root = Path(sounds_root).expanduser().resolve() if sounds_root else folder.parent.parent.parent/'Extracted Sounds'
    digest = sha(source)
    if info.get('sha256', digest) != digest:
        raise ValueError('Archived sample differs from its checksum')
    start = info['original_song_start_seconds']
    minutes, seconds = divmod(start, 60)
    time_label = f'{int(minutes):02d}m{seconds:06.3f}'.rstrip('0').rstrip('.')+'s'
    name = ' - '.join(readable_name(v) for v in
                      (artist or song.get('artist') or 'Unknown Artist', song['title'], label or info['label'], time_label))
    # Leave room for a collision suffix within common filesystem filename limits.
    while len(name.encode('utf-8')) > 200:
        name = name[:-1]
    with lock(root):
        for item in CATEGORIES:
            (root/item).mkdir(parents=True, exist_ok=True)
        # Re-exporting the same archived sample is idempotent, even if its label changes.
        for sidecar in (root/category).glob('*.json'):
            try:
                existing = json.loads(sidecar.read_text())
                if not isinstance(existing, dict):
                    continue
            except (OSError, ValueError):
                continue
            audio = sidecar.with_suffix('')
            if (existing.get('archive_sample') == str(source) and existing.get('sha256') == digest
                    and audio.is_file() and sha(audio) == digest):
                return audio
        target = root/category/(name+source.suffix)
        while target.exists() or target.with_suffix(target.suffix+'.json').exists():
            target = root/category/(name+' - '+uuid.uuid4().hex[:8]+source.suffix)
        info.update(category=category, display_label=label or info['label'],
                    artist=artist or song.get('artist'), title=song['title'],
                    source_provenance=song.get('provenance', {}), archive_sample=str(source),
                    song_folder=str(folder), sha256=digest, exported_at=stamp())
        sidecar = target.with_suffix(target.suffix + '.json')
        write_json(sidecar, info)
        try:
            copy_verified(source, target, digest)
        except BaseException:
            sidecar.unlink(missing_ok=True)
            raise
    return target


def save_sample(folder, source, label, start, end, processing, evidence,
                category='Unsorted', sounds_root=None, artist=None):
    folder, source = Path(folder).resolve(), Path(source).resolve()
    if not (folder/'song.json').is_file() or not source.is_file():
        raise ValueError('A library song folder and existing sample are required')
    import math
    if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start:
        raise ValueError('Supply original-song timestamps with end > start >= 0')
    if category not in CATEGORIES:
        raise ValueError('Choose a supported sound category')
    (folder/'samples').mkdir(exist_ok=True)
    stem = slug(label).encode()[:120].decode('utf-8', errors='ignore')
    target = folder / 'samples' / (stem + '--' + run_id() + source.suffix)
    digest = sha(source)
    sidecar = target.with_suffix(target.suffix + '.json')
    write_json(sidecar, dict(label=label, saved_at=stamp(), sha256=digest,
               original_song_start_seconds=start, original_song_end_seconds=end,
               processing=processing, evidence=evidence, copied_from=str(source),
               song_id=json.loads((folder/'song.json').read_text())['id'],
               note='Recording-derived excerpt; not automatically an isolated or identified drum.'))
    try:
        copy_verified(source, target, digest)
    except BaseException:
        sidecar.unlink(missing_ok=True)
        raise
    return export_sample(folder, target, category, sounds_root, label, artist)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--library',type=Path,default=DEFAULT_ROOT)
    sub=p.add_subparsers(dest='action',required=True)
    imp=sub.add_parser('import')
    imp.add_argument('source',type=Path);imp.add_argument('--metadata',type=Path);imp.add_argument('--analysis',type=Path,action='append',default=[])
    note=sub.add_parser('note');note.add_argument('song_folder',type=Path);note.add_argument('note_file',type=Path)
    note.add_argument('--kind',choices=['Measured finding','Listening observation','Hypothesis','Correction','User observation'],required=True)
    sample=sub.add_parser('save-sample');sample.add_argument('song_folder',type=Path);sample.add_argument('file',type=Path)
    sample.add_argument('--label',required=True);sample.add_argument('--start',type=float,required=True);sample.add_argument('--end',type=float,required=True)
    sample.add_argument('--processing',required=True);sample.add_argument('--evidence',required=True)
    export=sub.add_parser('export-sample');export.add_argument('song_folder',type=Path);export.add_argument('file',type=Path)
    export.add_argument('--label')
    for command in (sample, export):
        command.add_argument('--category',choices=CATEGORIES,default='Unsorted')
        command.add_argument('--sounds-root',type=Path,help='Defaults to Extracted Sounds beside the song library')
        command.add_argument('--artist',help='Readable artist credit; original provenance remains intact')
    sub.add_parser('list')
    a=p.parse_args()
    a.library = library_root(a.library)
    if a.action=='import':
        meta=json.loads(a.metadata.read_text()) if a.metadata else None
        folder=register(a.source,meta,a.library)
        for report in a.analysis:archive(a.source,report,meta,a.library)
        print(folder)
    elif a.action=='note':append_note(a.song_folder,a.note_file,a.kind)
    elif a.action=='save-sample':print(save_sample(a.song_folder,a.file,a.label,a.start,a.end,a.processing,a.evidence,a.category,a.sounds_root,a.artist))
    elif a.action=='export-sample':print(export_sample(a.song_folder,a.file,a.category,a.sounds_root,a.label,a.artist))
    else:
        with lock(a.library):refresh(a.library)
        print((a.library/'Library.md').read_text())


if __name__=='__main__':main()
