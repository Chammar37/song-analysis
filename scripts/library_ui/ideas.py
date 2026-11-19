"""Mix previews and lightweight review notes; Logic projects stay read-only."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

STAGES = ('Inbox', 'Develop', 'Parked', 'Finished')
AUDIO = {'.wav', '.aif', '.aiff', '.mp3', '.m4a', '.flac'}


def read_reviews(root):
    try:
        value = json.loads((root / 'My Ideas' / 'reviews.json').read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def project_key(name):
    return hashlib.sha256(name.encode()).hexdigest()[:20]


def scan(root, add):
    previews = root / 'My Ideas' / 'Previews'
    reviews = read_reviews(root)
    latest = {}
    for path in previews.glob('*'):
        if path.suffix.lower() not in AUDIO or not path.is_file() or path.is_symlink():
            continue
        name = path.stem.split('__')[0]
        if name not in latest or path.stat().st_mtime_ns > latest[name].stat().st_mtime_ns:
            latest[name] = path
    for name, path in latest.items():
        key = project_key(name)
        review = reviews.get(key, {})
        if not isinstance(review, dict):
            review = {}
        stage = review.get('stage', 'Inbox')
        stage = stage if stage in STAGES else 'Inbox'
        project = root.parent / 'Logic' / (name + '.logicx')
        project_data = project / 'Alternatives' / '000' / 'ProjectData'
        newer = project_data.is_file() and project_data.stat().st_mtime_ns > path.stat().st_mtime_ns
        next_step = str(review.get('next_step', ''))[:500]
        add(path, previews, collection='ideas', category=stage, label=name, title=name,
            artist='Marc', song_id=None, start=None, end=None,
            processing='Initial mix excerpt from the saved project. Section chosen for browsing; review it on listening.',
            evidence='', estimated=False,
            saved=datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
            idea_key=key, project_name=name,
            project_path=str(project) if project.is_dir() and not project.is_symlink() else None,
            preview_stale=bool(newer), next_step=next_step)


def save_review(root, key, stage, next_step):
    if stage not in STAGES or not isinstance(next_step, str) or len(next_step) > 500:
        raise ValueError('Choose a valid stage and a next step of 500 characters or fewer.')
    reviews = read_reviews(root)
    reviews[key] = {'stage': stage, 'next_step': next_step,
                    'updated_at': datetime.now(timezone.utc).isoformat()}
    path = root / 'My Ideas' / 'reviews.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp.json')
    tmp.write_text(json.dumps(reviews, indent=2, ensure_ascii=False) + '\n')
    tmp.replace(path)
    return reviews[key]
