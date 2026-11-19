"""Validate completed separation artifacts for the worker and the browser."""
import hashlib
import json
import math
from pathlib import Path

DRUMS = ('drums.wav', 'bass.wav', 'vocals.wav', 'other.wav')
PARTS = ('kick.wav', 'snare.wav', 'cymbals.wav', 'toms.wav')
REQUIRED = {'drums': {*DRUMS, 'padded-input.wav', 'original.wav', 'padded-drums.wav'},
            'parts': set(PARTS)}
SAMPLE_RATE = 44100
VISIBLE = {'drums': ('original.wav', *DRUMS), 'parts': PARTS}


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def completed_stage(folder, settings=None, checksum=sha):
    try:
        record = json.loads((folder / 'complete.json').read_text())
        recorded_settings = record['settings']
        if settings is not None and recorded_settings != settings:
            return None
        stage = recorded_settings['stage']
        files = record['files']
        details = record['details']
        if not isinstance(files, dict) or not files or not isinstance(details, dict):
            return None
        if stage in REQUIRED:
            duration = details['actual_duration']
            start = recorded_settings['start']
            requested = recorded_settings['duration']
            if (not REQUIRED[stage] <= files.keys()
                    or not all(math.isfinite(x) for x in (duration, start, requested))
                    or start < 0 or not 2 <= requested <= 600
                    or not 2 <= duration <= requested + .5 / SAMPLE_RATE):
                return None
            if stage == 'drums' and (
                type(details['frames']) is not int or type(details['offset_frames']) is not int
                or details['offset_frames'] < 0 or details['frames'] != round(duration * SAMPLE_RATE)
                or not 0 < details['input_gain'] <= 1 or not 0 <= details['padded_start'] <= start
                or set(details['model_sources']) != {Path(name).stem for name in DRUMS}
            ):
                return None
        elif settings is None:
            return None
        for name, digest in files.items():
            path = folder / name
            if (path.name != name or path.parent != folder or path.is_symlink() or not path.is_file()
                    or checksum(path) != digest):
                return None
        if ('status.json' not in files
                or json.loads((folder / 'status.json').read_text()).get('status') != 'complete'):
            return None
        return record
    except (OSError, ValueError, KeyError, TypeError, OverflowError, AttributeError):
        return None
