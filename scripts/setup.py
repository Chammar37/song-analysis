#!/usr/bin/env python3
"""Install a locked feature environment and prepare its selected model."""
import argparse
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

from config import runtime_python

ROOT = Path(__file__).resolve().parent
MANIFESTS = {'analysis': 'requirements', 'separation': 'requirements-separation',
             'listening': 'requirements-listening', 'chords': 'requirements-chords'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('feature', nargs='?', default='analysis', choices=MANIFESTS)
    parser.add_argument('--listening', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--model', choices=['htdemucs', 'htdemucs_ft'],
                        default=os.environ.get('MODEL') or 'htdemucs_ft')
    parser.add_argument('--mode', choices=['drums', 'parts'],
                        default=os.environ.get('MODE') or 'parts')
    parser.add_argument('--packages-only', action='store_true', help='Install without fetching model files.')
    args = parser.parse_args()
    feature = 'listening' if args.listening else args.feature

    if sys.platform != 'darwin' or platform.machine() != 'arm64' or int(platform.mac_ver()[0].split('.')[0]) < 15:
        parser.exit(1, 'The supplied dependency locks target Apple Silicon with macOS 15 or newer.\n')
    tools = ('uv', 'xcrun') if feature == 'chords' else (('uv', 'ffmpeg', 'ffprobe') if feature == 'listening' else ('uv', 'ffmpeg'))
    for name in tools:
        if not shutil.which(name):
            parser.exit(1, f'Install {name} and put it on PATH before running setup.\n')

    features = ('analysis', 'separation') if feature == 'separation' else (feature,)
    for name in features:
        python = runtime_python(name)
        if not python.is_file():
            subprocess.run(['uv', 'venv', '--python', '3.11', str(python.parent.parent)], check=True)
        lockfile = ROOT / (MANIFESTS[name] + '-macos-arm64.lock')
        subprocess.run(['uv', 'pip', 'sync', '--require-hashes', '--python', str(python), str(lockfile)], check=True)

    python = runtime_python(feature)
    if feature == 'chords':
        subprocess.run(['xcrun', 'swiftc', '-O', str(ROOT / 'chordplay_native/PianoRender.swift'),
                        '-o', str(python.parent / 'piano-render')], check=True)
    if not args.packages_only and feature == 'separation':
        subprocess.run([str(python), str(ROOT / 'separate_drums.py'), '--setup-models',
                        '--model', args.model, '--mode', args.mode], check=True)
    if not args.packages_only and feature == 'listening':
        subprocess.run([str(python), str(ROOT / 'listen_music.py'), '--setup-model'], check=True)
    print(f'{feature.capitalize()} environment ready.')


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
