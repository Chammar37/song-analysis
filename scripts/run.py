#!/usr/bin/env python3
"""Run a feature in its installed Python environment."""
import os
from pathlib import Path
import subprocess
import sys

from config import runtime_python

ROOT = Path(__file__).resolve().parent


def invoke(feature, script, args):
    python = runtime_python(feature)
    if not python.is_file():
        target = 'setup-listen' if feature == 'listening' else 'setup'
        raise SystemExit(f'Run make {target} in the song-analysis folder first.')
    return subprocess.call([str(python), str(ROOT / script), *args])


def make_run(listening):
    song = os.environ.get('SONG')
    if not song:
        target = 'listen' if listening else 'analyze'
        raise SystemExit(f'Use make {target} SONG="/absolute/path/to/recording.wav"')
    args = ['--start', os.environ.get('START') or '0',
            '--duration', os.environ.get('DURATION') or '30']
    library = os.environ.get('LIBRARY')
    if library:
        args += ['--library', library]
    if listening:
        status = invoke('listening', 'listen_music.py', [*args, '--', song])
    else:
        args += ['--separate', os.environ.get('MODE') or 'none',
                 '--model', os.environ.get('MODEL') or 'htdemucs_ft',
                 '--device', os.environ.get('DEVICE') or 'auto']
        status = invoke('analysis', 'analyze_song.py', [*args, '--', song])
    if status == 0 and os.environ.get('OPEN_UI') == '1':
        status = subprocess.call([sys.executable, str(ROOT / 'library_ui.py'), 'start', '--open'])
    return status


def main(args):
    if not args or args == ['--make-analyze']:
        return make_run(listening=False)
    if args == ['--make-listen']:
        return make_run(listening=True)
    if args == ['--test']:
        return invoke('analysis', 'test_workflow.py', [])
    if args == ['--test-listening']:
        return invoke('listening', 'test_listening.py', [])
    if args[0] == 'listen':
        return invoke('listening', 'listen_music.py', args[1:])
    return invoke('analysis', 'analyze_song.py', args)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
