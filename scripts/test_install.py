#!/usr/bin/env python3
"""Install into an empty cache and smoke-test the public commands without model downloads."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from urllib.request import urlopen
import wave

ROOT = Path(__file__).resolve().parent.parent


def run(*args, env, **options):
    return subprocess.run(args, cwd=ROOT, env=env, check=True, **options)


def main():
    with tempfile.TemporaryDirectory(prefix='song-analysis-smoke-') as work:
        scratch = Path(work)
        library = scratch / 'Custom library'
        source = scratch / 'Track $take.wav'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = {**os.environ, 'SONG_ANALYSIS_CACHE': str(scratch / 'cache'),
               'SONG_ANALYSIS_LIBRARY': str(scratch / 'env default library'),
               'SONG_ANALYSIS_PORT': str(port), 'PYTHONDONTWRITEBYTECODE': '1',
               'OPEN_UI': '0', 'START': '', 'DURATION': '', 'MODE': ''}
        run('make', 'setup', env=env)
        runtime = Path(env['SONG_ANALYSIS_CACHE']) / 'runtime-v1'
        assert {path.name for path in runtime.iterdir()} == {'analysis-env'}
        run('ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi',
            '-i', 'sine=frequency=120:duration=3', '-ac', '2', str(source), env=env)
        run('make', 'analyze', f'SONG={source}', f'LIBRARY={library}', env=env)
        manifest = next((library / 'songs').glob('*/song.json'))
        record = json.loads(manifest.read_text())
        assert record['title'] == source.stem
        assert '[latest results]' in (library / 'Library.md').read_text()
        assert not Path(env['SONG_ANALYSIS_LIBRARY']).exists()

        try:
            run('make', 'ui', f'LIBRARY={library}', 'VIEW=songs', f"SONG_ID={record['id']}", env=env)
            origin = f'http://127.0.0.1:{port}'
            with urlopen(f'{origin}/api/catalog', timeout=10) as handle:
                catalog = json.load(handle)
            (item,) = catalog['items']
            assert item['song_id'] == record['id']
            with urlopen(f"{origin}/api/info/{item['id']}", timeout=10) as handle:
                assert json.load(handle)['duration'] == 3
            with urlopen(f"{origin}/audio/{item['id']}", timeout=10) as handle:
                assert handle.status == 200 and handle.read(16)
        finally:
            run('make', 'ui-stop', env=env)

        run(sys.executable, 'scripts/setup.py', 'separation', '--packages-only', env=env)
        run('make', 'test', env=env)
        run(sys.executable, 'scripts/setup.py', 'listening', '--packages-only', env=env)
        run('make', 'test-listening', env=env)
        run('make', 'setup-chords', env=env)
        run('make', 'test-chords', env=env)
        run('make', 'test-preview', env=env)
        run('make', 'test-ui', env=env)

        # Verify the Make listening defaults with a silent file. A test snapshot
        # satisfies the readiness check, and silence keeps inference offline.
        sys.path.insert(0, str(ROOT / 'scripts'))
        metadata = subprocess.check_output([
            str(runtime / 'listening-env/bin/python'),
            '-c', 'import json; from listen_music import MODEL_REPO, MODEL_REVISION, MODEL_FILES; '
                  'print(json.dumps([MODEL_REPO, MODEL_REVISION, sorted(MODEL_FILES)]))',
        ], cwd=ROOT / 'scripts', env=env)
        repo, revision, expected = json.loads(metadata)
        from separation_manifest import sha
        snapshot = scratch / 'test-model'
        snapshot.mkdir()
        files = {}
        for name in expected:
            path = snapshot / name
            path.write_bytes(b'offline smoke fixture')
            files[name] = {'size': path.stat().st_size, 'sha256': sha(path)}
        (Path(env['SONG_ANALYSIS_CACHE']) / 'listening-model.json').write_text(json.dumps({
            'repo': repo, 'revision': revision, 'path': str(snapshot), 'files': files,
        }))
        silence = scratch / 'Silent passage.wav'
        with wave.open(str(silence), 'wb') as handle:
            handle.setparams((1, 2, 44100, 0, 'NONE', 'not compressed'))
            handle.writeframes(bytes(44100 * 2))
        run('make', 'listen', f'SONG={silence}', f'LIBRARY={library}', env=env)
        listening = next((library / 'songs').glob('*/analyses/listen-*/listening.json'))
        report = json.loads(listening.read_text())
        assert report['status'] == 'complete'
        assert 'interpretation' not in report['windows'][0]
        print('Clean-install smoke test passed.')


if __name__ == '__main__':
    main()
