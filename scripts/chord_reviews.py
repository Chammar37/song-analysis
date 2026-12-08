"""Register built chord players in a local library without copying their audio."""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from song_library import songs, write_json

ID = re.compile(r'[0-9a-f]{20}')


def read_json(path):
    try:
        data = path.read_text()
        value = json.loads(data)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def preview_folder(archive, record):
    """Only expose preview directories that remain inside this archive."""
    relative = record.get('preview')
    if not isinstance(relative, str) or Path(relative).is_absolute():
        return None
    folder = (archive / relative).resolve()
    if not folder.is_relative_to(archive.resolve()) or not (folder / 'index.html').is_file():
        return None
    if not (folder / 'index.html').resolve().is_relative_to(folder):
        return None
    return folder


def get_review(archive, review_id):
    if not ID.fullmatch(review_id):
        return None
    path = archive / 'chord-reviews' / f'{review_id}.json'
    if not path.resolve().is_relative_to(archive.resolve()):
        return None
    record = read_json(path)
    if record.get('id') != review_id or not preview_folder(archive, record):
        return None
    if (not all(isinstance(record.get(k), str) for k in ('title', 'recording', 'saved', 'subtitle'))
            or not isinstance(record.get('song_id', ''), (str, type(None)))):
        return None
    folder = preview_folder(archive, record)
    recordings = read_json(folder / 'build-config.json').get('recordings', [])
    if (not isinstance(recordings, list)
            or not any(isinstance(r, dict) and r.get('id') == record['recording'] for r in recordings)):
        return None
    return record


def list_reviews(archive):
    records = []
    for path in sorted((archive / 'chord-reviews').glob('*.json')):
        if record := get_review(archive, path.stem):
            records.append({k: v for k, v in record.items() if k != 'preview'})
    return records


def register_reviews(archive, preview, recording=None, song_id=None, title=None):
    archive, preview = archive.resolve(), preview.resolve()
    if not preview.is_relative_to(archive):
        raise ValueError('Save the built preview inside the configured Song Analysis library first.')
    if not (preview / 'index.html').is_file():
        raise ValueError('Build the chord preview before registering it.')
    config = read_json(preview / 'build-config.json')
    entries = config.get('recordings', [])
    if not isinstance(entries, list):
        raise ValueError('Preview has no recording metadata.')
    entries = [r for r in entries if isinstance(r, dict) and (not recording or r.get('id') == recording)]
    if not entries:
        raise ValueError('Recording not found in the built preview.')
    if (song_id or title) and len(entries) != 1:
        raise ValueError('Choose --recording when linking a song or naming a multi-recording preview.')
    known_songs = {record['id'] for _, record in songs(archive)}
    validated = []
    relative = preview.relative_to(archive).as_posix()
    for entry in entries:
        rid = entry.get('id')
        if not isinstance(rid, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', rid):
            raise ValueError('Invalid recording ID in preview.')
        sid = song_id or entry.get('song_id')
        if sid and (not isinstance(sid, str) or sid not in known_songs):
            raise ValueError(f'Unknown song ID: {sid}')
        review_id = hashlib.sha256(f'{relative}\0{rid}'.encode()).hexdigest()[:20]
        old = get_review(archive, review_id) or {}
        if not isinstance(title or entry.get('title') or rid, str) or not isinstance(entry.get('subtitle', ''), str):
            raise ValueError('Review title and subtitle must be text.')
        record = dict(id=review_id, preview=relative, recording=rid,
                      title=title or entry.get('title') or rid,
                      subtitle=entry.get('subtitle', ''), song_id=sid or old.get('song_id'),
                      saved=old.get('saved') or datetime.now(timezone.utc).isoformat())
        validated.append(record)
    registry = archive / 'chord-reviews'
    if not registry.resolve().is_relative_to(archive):
        raise ValueError('Review registry must remain inside the library.')
    registry.mkdir(parents=True, exist_ok=True)
    for record in validated:
        write_json(registry / f"{record['id']}.json", record)
    return validated


def review_asset(archive, record, relative):
    """Serve only generated player assets, never config files or arbitrary paths."""
    parts = Path(relative).parts
    allowed = (relative in ('index.html', 'preview-audit.json')
               or len(parts) == 1 and relative.endswith('.mid')
               or len(parts) == 2 and parts[0] in ('audio', 'piano') and relative.endswith('.wav'))
    folder = preview_folder(archive, record)
    if not allowed or not folder or '..' in parts:
        return None
    path = (folder / relative).resolve()
    return path if path.is_relative_to(folder) and path.is_file() else None
