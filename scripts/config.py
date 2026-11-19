"""Paths shared by the command-line tools and the local library browser."""
import os
from pathlib import Path


def cache_root():
    return Path(os.environ.get('SONG_ANALYSIS_CACHE') or '~/.cache/song-analysis').expanduser().resolve()


def library_root(value=None):
    return Path(value or os.environ.get('SONG_ANALYSIS_LIBRARY') or
                '~/Music/producing/Song Analysis').expanduser().resolve()


def runtime_python(feature):
    return cache_root() / 'runtime-v1' / f'{feature}-env' / 'bin/python'


def ui_port():
    value = int(os.environ.get('SONG_ANALYSIS_PORT') or '8765')
    if not 1 <= value <= 65535:
        raise ValueError('SONG_ANALYSIS_PORT must be between 1 and 65535.')
    return value


def ui_state(port):
    if port == 8765 and not os.environ.get('SONG_ANALYSIS_CACHE'):
        return Path.home() / 'Library/Caches/song-analysis/sound-library'
    return cache_root() / 'sound-library' / str(port)
