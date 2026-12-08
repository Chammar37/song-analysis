#!/usr/bin/env python3
"""Read-only local browser for Marc's production library. No extra Python packages."""
import argparse, collections, hashlib, html, json, math, mimetypes, os, re, struct, subprocess, sys, threading
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlencode, urlparse
import ideas

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP.parent))
from config import library_root, ui_port, ui_state
from separation_manifest import VISIBLE, completed_stage, sha
from song_library import songs, verified_full_song, write_json
from chord_reviews import get_review, list_reviews, review_asset

AUDIO = {'.wav', '.aif', '.aiff', '.mp3', '.m4a', '.flac', '.ogg', '.webm'}
CATEGORIES = {'kick': 'Drums/Kicks', 'snare': 'Drums/Snares & Claps', 'cymbals': 'Drums/Hats & Cymbals',
              'toms': 'Drums/Percussion', 'drums': 'Drums/Breaks & Loops', 'bass': 'Bass',
              'vocals': 'Vocals', 'piano': 'Keys & Synths', 'guitar': 'Guitar & Strings'}
CATALOG_LOCK = threading.Lock()
MEDIA_LOCKS = collections.defaultdict(threading.Lock)
MEDIA_POOL = threading.Semaphore(4)


def read_json(path):
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def clean_title(value, artist=''):
    if artist and value.lower().startswith(artist.lower()+' - '):
        value = value[len(artist)+3:]
    return re.sub(r'\s*\((?:Audio|Official Audio)\)', '', value, flags=re.I).strip()


@lru_cache(maxsize=4096)
def cached_sha(path, signature):
    return sha(path)


def file_signature(path):
    stat = path.stat()
    return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


def checksum(path):
    return cached_sha(path, file_signature(path))


def within(path, base):
    return path.resolve().is_relative_to(base.resolve())


class Library:
    def __init__(self, archive):
        self.archive = archive
        self.root = archive.parent
        self.snapshot = ({}, {}, self.catalog({}, []))

    def catalog(self, songs_by_id, items):
        songs_public = [{k: v for k, v in song.items() if k != 'folder'} for song in songs_by_id.values()]
        return dict(items=items, songs=songs_public, reviews=list_reviews(self.archive), root=str(self.root),
                    counts=dict(collections.Counter(i['collection'] for i in items)))

    def scan(self):
        with CATALOG_LOCK:
            files, songs_by_id, items = {}, {}, []

            def add(path, base, **meta):
                try:
                    if (path.suffix.lower() not in AUDIO or not within(base, self.root)
                            or not within(path, base) or not path.is_file()):
                        return
                    path = path.resolve()
                    stat = path.stat()
                except (OSError, RuntimeError):
                    return
                key = hashlib.sha256(str(path).encode()).hexdigest()[:20]
                files[key] = (path, base, file_signature(path))
                items.append(dict(id=key, filename=path.name, size=stat.st_size, format=path.suffix[1:].upper(),
                                  modified=stat.st_mtime, **meta))

            for folder, record in songs(self.archive):
                sid = record['id']
                if sid in songs_by_id:
                    continue
                credit = record.get('artist', '')
                title = clean_title(record['title'], credit)
                artist = credit or 'Unknown artist'
                source_url = record.get('provenance', {}).get('webpage_url')
                added = record.get('added_at', '')
                song = dict(id=sid, title=title, artist=artist, folder=folder,
                            source=source_url if isinstance(source_url, str) else None,
                            added=added if isinstance(added, str) else '')
                songs_by_id[sid] = song
                source = folder / record['source_file']
                export_root = self.root / 'Full Songs'
                export = verified_full_song(record, export_root, checksum)
                try:
                    source_valid = source.is_file() and checksum(source) == record['sha256']
                except OSError:
                    source_valid = False
                if export or source_valid:
                    add(export or source, export_root if export else folder, collection='songs', category='Full song',
                        label=title, title=title, artist=artist, song_id=sid, start=0, end=None,
                        processing='Complete source recording', evidence='', estimated=False, saved=song['added'])
                stages = {}
                for complete in sorted((folder / 'separations').glob('*/complete.json')):
                    stage_dir = complete.parent
                    if (stage_dir.is_symlink() or not within(stage_dir, folder)
                            or not re.fullmatch('[0-9a-f]{24}', stage_dir.name)):
                        continue
                    stage = completed_stage(stage_dir, checksum=checksum)
                    if stage and stage['settings'].get('source_sha256') == record['sha256']:
                        stages[stage_dir.name] = stage

                for stage_name, stage in stages.items():
                    stage_dir = folder / 'separations' / stage_name
                    settings = stage['settings']
                    if settings['stage'] == 'parts':
                        parent = stages.get(settings.get('parent'), {})
                        if not parent or parent['files'].get('padded-drums.wav') != settings.get('parent_sha256'):
                            continue
                    for name in VISIBLE[settings['stage']]:
                        stem = Path(name).stem
                        start = settings['start']
                        add(stage_dir / name, folder, collection='stems', category=CATEGORIES.get(stem, 'Unsorted'),
                            label=stem.title(), title=title, artist=artist, song_id=sid, start=start,
                            end=start + stage['details']['actual_duration'],
                            processing=(f"Preserved excerpt · {stage_dir.name}" if stem == 'original'
                                        else f"Estimated source · {settings.get('model')} · {stage_dir.name}"),
                            evidence=str((stage_dir / 'complete.json').relative_to(self.archive)), estimated=stem != 'original', saved='')

            sounds_root = self.root / 'Extracted Sounds'
            for path in sorted(sounds_root.rglob('*')):
                if path.suffix.lower() not in AUDIO or not within(path, sounds_root):
                    continue
                meta = read_json(Path(str(path) + '.json'))
                sid = meta.get('song_id')
                sid = sid if isinstance(sid, str) else None
                if meta.get('sha256'):
                    try:
                        if checksum(path) != meta['sha256']:
                            continue
                    except OSError:
                        continue
                elif sid:
                    continue
                song = songs_by_id.get(sid, {})
                artist = meta.get('artist') if isinstance(meta.get('artist'), str) else ''
                cat = meta.get('category')
                cat = cat if isinstance(cat, str) else str(path.parent.relative_to(sounds_root))
                title = meta.get('title')
                title = clean_title(title if isinstance(title, str) else path.stem, artist)
                label = meta.get('display_label') or meta.get('label')
                processing = meta.get('processing')
                processing = processing if isinstance(processing, str) else ''
                saved = meta.get('saved_at')
                add(path, sounds_root, collection='sounds', category=cat, title=title,
                    label=label if isinstance(label, str) else path.stem,
                    artist=artist or song.get('artist', 'Unknown artist'), song_id=sid,
                    start=meta.get('original_song_start_seconds'), end=meta.get('original_song_end_seconds'),
                    processing=processing, evidence=meta.get('evidence', ''), saved=saved if isinstance(saved, str) else '',
                    estimated='estimat' in (processing + ' ' + str(label)).lower())

            packs = self.root / 'packs'
            for path in sorted(packs.rglob('*')):
                relative = path.relative_to(packs)
                category = relative.parts[0]
                add(path, packs, collection='packs', category=category, label=path.stem, title=category,
                    artist='Sample pack', song_id=None, start=None, end=None, processing=str(relative),
                    evidence='', estimated=False, saved='')
            ideas.scan(self.root, add)
            catalog = self.catalog(songs_by_id, items)
            self.snapshot = (files, songs_by_id, catalog)
            return catalog


def media_info(key, p, cache):
    stamp = '-'.join(map(str, file_signature(p)))
    dest = cache / f'v3-{key}-{stamp}.json'
    with MEDIA_LOCKS[key], MEDIA_POOL:
        if saved := read_json(dest):
            return saved
        probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(p)],timeout=45))
        stream=next((s for s in probe.get('streams',[]) if s.get('codec_type')=='audio'),{})
        duration=float(probe.get('format',{}).get('duration',stream.get('duration',0)))
        raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(p),'-vn','-af','aformat=channel_layouts=mono,aeval=abs(val(0))','-ac','1','-ar','200','-f','f32le','-'],timeout=90)
        samples=struct.unpack('<'+'f'*(len(raw)//4),raw)
        count = max(1, min(480, len(samples)))
        peaks = [max((abs(v) for v in samples[i*len(samples)//count:(i+1)*len(samples)//count]), default=0)
                 for i in range(count)]
        top=max(peaks,default=1) or 1
        info=dict(duration=duration,sample_rate=int(stream.get('sample_rate',0)),channels=stream.get('channels',0),bits=stream.get('bits_per_raw_sample') or stream.get('bits_per_sample'),codec=stream.get('codec_name'),peaks=[round(v/top,4) for v in peaks])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError('No valid audio duration')
        write_json(dest, info)
        return info

def preview(key, p, cache):
    stamp = '-'.join(map(str, file_signature(p)))
    dest = cache / f'{key}-{stamp}.mp3'
    with MEDIA_LOCKS['preview-'+key], MEDIA_POOL:
        if not dest.exists():
            tmp=dest.with_suffix('.tmp.mp3')
            try:
                subprocess.run(['ffmpeg','-v','error','-y','-i',str(p),'-vn','-codec:a','libmp3lame','-b:a','192k',str(tmp)],check=True,timeout=180)
                tmp.replace(dest)
            finally: tmp.unlink(missing_ok=True)
    return dest

class Handler(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):
        if args and str(args[1] if len(args)>1 else '') not in ('200','206','304'): super().log_message(fmt,*args)
    def json(self,data,status=200):
        raw=json.dumps(data).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',len(raw)); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(raw)
    def local_request(self):
        return self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}'

    def media_path(self, files, key):
        entry = files.get(key)
        if entry:
            path, root, signature = entry
            try:
                if within(path, root) and file_signature(path) == signature:
                    return path
            except OSError:
                pass
        return None

    def do_POST(self):
        origin = f'http://127.0.0.1:{self.server.server_port}'
        if not self.local_request() or self.headers.get('Origin') != origin:
            return self.json({'error': 'Local requests only'}, 403)
        parts = urlparse(self.path).path.strip('/').split('/')
        if len(parts) == 3 and parts[:2] in (['api', 'idea'], ['api', 'project']):
            with CATALOG_LOCK:
                item = next((i for i in self.server.library.snapshot[2]['items']
                             if i['id'] == parts[2] and i['collection'] == 'ideas'), None)
                if not item:
                    return self.json({'error': 'Idea not found'}, 404)
                if parts[1] == 'idea':
                    try:
                        length = int(self.headers.get('Content-Length', 0))
                        if not 0 < length <= 4096:
                            raise ValueError('Invalid review size')
                        body = json.loads(self.rfile.read(length))
                        review = ideas.save_review(self.server.library.root, item['idea_key'],
                                                   body.get('stage'), body.get('next_step', ''))
                        for entry in self.server.library.snapshot[2]['items']:
                            if entry.get('idea_key') == item['idea_key']:
                                entry['category'] = review['stage']
                                entry['next_step'] = review['next_step']
                        return self.json(review)
                    except (ValueError, TypeError, AttributeError):
                        return self.json({'error': 'Choose a stage and a next step of up to 500 characters.'}, 400)
                project = Path(item.get('project_path') or '')
                base = self.server.library.root.parent / 'Logic'
                if not project.is_dir() or project.is_symlink() or not within(project, base):
                    return self.json({'error': 'Source project not found'}, 404)
                subprocess.run(['open', '-R', str(project)], check=True)
                return self.json({'ok': True})
        if len(parts) != 3 or parts[:2] != ['api', 'reveal']:
            return self.json({'error': 'Not found'}, 404)
        path = self.media_path(self.server.library.snapshot[0], parts[2])
        if not path:
            return self.json({'error': 'File not found'}, 404)
        try:
            subprocess.run(['open', '-R', str(path)], check=True)
            return self.json({'ok': True})
        except (OSError, subprocess.CalledProcessError):
            return self.json({'error': 'Could not open Finder'}, 500)

    def do_GET(self):
        if not self.local_request():
            return self.json({'error': 'Local requests only'}, 403)
        url = urlparse(self.path)
        parts = url.path.strip('/').split('/')
        library = self.server.library
        files, songs_by_id, catalog = library.snapshot
        try:
            if url.path == '/api/health':
                return self.json({'service': 'song-analysis-library', 'pid': os.getpid(), 'app': str(APP),
                                  'root': str(library.root), 'archive': str(library.archive)})
            if url.path == '/api/catalog':
                return self.json(catalog)
            if url.path == '/api/refresh':
                return self.json(library.scan())
            if len(parts) >= 2 and parts[0] == 'reviews':
                review = get_review(library.archive, parts[1])
                if not review:
                    return self.json({'error': 'Review no longer available. Refresh Sound Library.'}, 404)
                if len(parts) == 2 and not url.path.endswith('/'):
                    self.send_response(302)
                    self.send_header('Location', url.path + '/' + ('?' + url.query if url.query else ''))
                    self.end_headers()
                    return
                relative = unquote('/'.join(parts[2:])) or 'index.html'
                path = review_asset(library.archive, review, relative)
                if not path:
                    return self.json({'error': 'Review file not found'}, 404)
                if relative != 'index.html':
                    return self.send_file(path)
                back = '/#' + urlencode(dict(view='chords', review=review['id']))
                song = songs_by_id.get(review.get('song_id'))
                song_link = ('<a href="/#' + html.escape(urlencode(dict(view='songs', song=song['id'])))
                             + '">Song in library</a>') if song else ''
                navigation = ('<nav aria-label="Sound Library" style="display:flex;gap:24px;align-items:center;'
                              'padding:12px 24px;border-bottom:1px solid #d8e3dd;font:14px system-ui">'
                              f'<a href="{html.escape(back)}">← Sound Library</a>{song_link}</nav>')
                recording = json.dumps(review['recording']).replace('<', '\\u003c')
                focus = ('<script>(()=>{const s=document.getElementById("recording");'
                         f'if(s&&[...s.options].some(o=>o.value==={recording})){{'
                         f's.value={recording};s.dispatchEvent(new Event("change"));'
                         'for(const o of [...s.options])if(o.value!==s.value)o.remove();'
                         '}})();</script>')
                raw = path.read_text().replace('<body>', '<body>' + navigation, 1)
                raw = raw.replace('</body>', focus + '</body>', 1).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', len(raw))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(raw)
                return
            if len(parts) == 3 and parts[:2] == ['api', 'info']:
                path = self.media_path(files, parts[2])
                if not path:
                    return self.json({'error': 'File no longer in library'}, 404)
                return self.json(media_info(parts[2], path, self.server.cache))
            if len(parts) == 3 and parts[:2] == ['api', 'song']:
                song = songs_by_id.get(unquote(parts[2]))
                if not song:
                    return self.json({'error': 'Song not found'}, 404)
                path = song['folder'] / 'findings.md'
                findings = path.read_text() if path.is_file() and within(path, song['folder']) else 'No saved findings for this song.'
                return self.json({'findings': findings, 'source': song['source']})
            if len(parts) == 2 and parts[0] in ('audio', 'download'):
                path = self.media_path(files, parts[1])
                if not path:
                    return self.json({'error': 'File not found'}, 404)
                served = preview(parts[1], path, self.server.cache) if parts[0] == 'audio' else path
                return self.send_file(served, download=parts[0] == 'download', filename=path.name)
            path = (APP / 'static' / ('index.html' if url.path == '/' else url.path.lstrip('/'))).resolve()
            if not path.is_relative_to(APP / 'static') or not path.is_file():
                return self.json({'error': 'Not found'}, 404)
            return self.send_file(path)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            self.json({'error': str(exc)}, 500)

    def send_file(self,path,download=False,filename=None):
        size=path.stat().st_size; start=0; end=size-1; ranged=False
        if self.headers.get('Range'):
            m=re.fullmatch(r'bytes=(\d*)-(\d*)',self.headers['Range'])
            if not m: self.send_error(416); return
            if m[1]: start=int(m[1]); end=min(int(m[2]) if m[2] else end,end)
            elif m[2]: start=max(0,size-int(m[2]))
            if start>=size or end<start: self.send_response(416); self.send_header('Content-Range',f'bytes */{size}'); self.end_headers(); return
            ranged=True
        self.send_response(206 if ranged else 200)
        self.send_header('Content-Type',mimetypes.guess_type(path)[0] or 'application/octet-stream')
        self.send_header('Accept-Ranges','bytes'); self.send_header('Content-Length',end-start+1)
        if ranged: self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        if download: self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(filename or path.name))
        self.end_headers()
        with path.open('rb') as f:
            f.seek(start); remaining=end-start+1
            while remaining:
                chunk=f.read(min(256*1024,remaining))
                if not chunk: break
                self.wfile.write(chunk); remaining-=len(chunk)

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=ui_port())
    parser.add_argument('--library', type=Path)
    args = parser.parse_args()
    library = Library(library_root(args.library))
    library.scan()
    with ThreadingHTTPServer(('127.0.0.1', args.port), Handler) as server:
        server.library = library
        server.cache = ui_state(args.port)
        server.cache.mkdir(parents=True, exist_ok=True)
        print(f'Sound Library ready at http://127.0.0.1:{args.port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
