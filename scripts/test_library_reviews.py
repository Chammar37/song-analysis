"""Exercise saved chord reviews through the real library HTTP server."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

from chord_reviews import get_review, list_reviews, register_reviews

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS / 'library_ui'))
from server import Handler, Library


class Reviews(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.archive = self.root / 'Song Analysis'
        self.preview = self.archive / 'reviews' / 'Player with spaces'
        (self.preview / 'audio').mkdir(parents=True)
        (self.preview / 'piano').mkdir()
        (self.preview / 'index.html').write_text('<html><body>Chord Check</body></html>')
        (self.preview / 'audio' / 'bossa-notes.wav').write_bytes(b'RIFF12345678')
        (self.preview / 'piano' / '60.wav').write_bytes(b'RIFFpiano')
        (self.preview / 'bossa-notes.mid').write_bytes(b'MThd1234')
        (self.preview / 'build-config.json').write_text(json.dumps(dict(recordings=[
            dict(id='bossa', title='Bossa <take>', subtitle='Try these notes'),
            dict(id='chopin', title='Chopin', subtitle='Captured reference')
        ])))
        song = self.archive / 'songs' / 'fixture'
        song.mkdir(parents=True)
        (song / 'song.json').write_text(json.dumps(dict(id='song-1', title='Source take',
            sha256='0'*64, source_file='source/recording.wav')))

    def tearDown(self):
        self.tmp.cleanup()

    def test_register_existing_preview_and_refresh(self):
        command = [sys.executable, str(SCRIPTS / 'library_ui.py'), 'register-review',
                   '--library', str(self.archive), '--preview', str(self.preview),
                   '--recording', 'bossa', '--song', 'song-1']
        result = subprocess.run(command, capture_output=True, text=True, check=True)
        self.assertIn('#view=chords&review=', result.stdout)
        first = list_reviews(self.archive)
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]['song_id'], 'song-1')
        self.assertNotIn('preview', first[0])
        subprocess.run(command, capture_output=True, check=True)
        self.assertEqual(list_reviews(self.archive), first)
        catalog = Library(self.archive).scan()
        self.assertEqual(catalog['reviews'], first)
        # Moving the library keeps relative registry links valid.
        moved = self.root / 'Moved archive'
        self.archive.rename(moved)
        self.assertEqual(list_reviews(moved), first)

    def test_invalid_registration_leaves_no_partial_entries(self):
        for kwargs in [dict(recording='missing'), dict(song_id='song-1'),
                       dict(recording='bossa', song_id='missing')]:
            with self.assertRaises(ValueError):
                register_reviews(self.archive, self.preview, **kwargs)
        with self.assertRaises(ValueError):
            register_reviews(self.archive, self.root)
        self.assertEqual(list_reviews(self.archive), [])

    def test_removed_preview_and_malformed_registry(self):
        review = register_reviews(self.archive, self.preview, 'bossa')[0]
        (self.archive / 'chord-reviews' / 'bad.json').write_text('[]')
        self.assertEqual(len(list_reviews(self.archive)), 1)
        (self.preview / 'index.html').unlink()
        self.assertEqual(list_reviews(self.archive), [])
        self.assertIsNone(get_review(self.archive, review['id']))

    def test_http_navigation_assets_ranges_and_boundaries(self):
        review = register_reviews(self.archive, self.preview, 'bossa', 'song-1')[0]
        library = Library(self.archive)
        library.scan()
        class QuietHandler(Handler):
            def log_message(self, *args):
                pass
        with ThreadingHTTPServer(('127.0.0.1', 0), QuietHandler) as server:
            server.library = library
            server.cache = self.root / 'cache'
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            origin = f'http://127.0.0.1:{server.server_port}'
            route = '/reviews/' + review['id']
            try:
                with urlopen(origin + route) as response:
                    self.assertTrue(response.url.endswith('/'))
                    html = response.read().decode()
                    self.assertIn('← Sound Library', html)
                    self.assertIn('view=songs', html)
                    self.assertIn('song=song-1', html)
                with urlopen(origin + '/api/catalog') as response:
                    self.assertEqual(json.load(response)['reviews'][0]['id'], review['id'])
                for asset in ('audio/bossa-notes.wav', 'piano/60.wav', 'bossa-notes.mid'):
                    with urlopen(origin + route + '/' + asset) as response:
                        self.assertEqual(response.status, 200)
                request = Request(origin + route + '/audio/bossa-notes.wav', headers={'Range': 'bytes=4-7'})
                with urlopen(request) as response:
                    self.assertEqual(response.status, 206)
                    self.assertEqual(response.read(), b'1234')
                outside = self.root / 'secret.wav'
                outside.write_text('private')
                (self.preview / 'audio' / 'escape.wav').symlink_to(outside)
                for asset in ('build-config.json', '../build-config.json', '%2e%2e/build-config.json',
                              'audio/escape.wav', 'audio/%2e%2e/%2e%2e/secret.wav'):
                    with self.assertRaises(HTTPError) as error:
                        urlopen(origin + route + '/' + asset)
                    self.assertEqual(error.exception.code, 404)
                    error.exception.close()
                (self.preview / 'index.html').unlink()
                with self.assertRaises(HTTPError) as error:
                    urlopen(origin + route + '/')
                self.assertEqual(error.exception.code, 404)
                error.exception.close()
            finally:
                server.shutdown()
                thread.join(timeout=3)


if __name__ == '__main__':
    unittest.main()
