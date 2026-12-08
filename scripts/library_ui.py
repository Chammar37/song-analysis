#!/usr/bin/env python3
"""Start the local sound library and produce links to its contents."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen
import webbrowser

from config import library_root, ui_port, ui_state

APP = Path(__file__).resolve().parent / 'library_ui'
PORT = ui_port()
STATE = ui_state(PORT)
ORIGIN = f'http://127.0.0.1:{PORT}'
VIEWS = ('ideas', 'sounds', 'songs', 'stems', 'chords', 'packs', 'favorites')

def fetch(path, timeout=5):
    with urlopen(ORIGIN+path, timeout=timeout) as response:
        return json.load(response)

def health():
    try:
        data=fetch('/api/health', timeout=1)
        if data.get('service')=='song-analysis-library' and data.get('app')==str(APP):
            return data
    except (URLError, OSError, ValueError): pass
    return None

def ensure_running(library):
    running = health()
    if running and running.get('archive') == str(library):
        return
    if running:
        raise RuntimeError('The library server is running for another configuration. Run make ui-stop first or use SONG_ANALYSIS_PORT.')
    # Do not replace another application that happens to use this port.
    import socket
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1',PORT))==0:
            raise RuntimeError(f'Port {PORT} is in use. Set SONG_ANALYSIS_PORT to an available port.')
    with (STATE/'server.log').open('ab') as log:
        process=subprocess.Popen([sys.executable, str(APP/'server.py'), '--library', str(library), '--port', str(PORT)],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=APP)
    deadline=time.monotonic()+15
    while time.monotonic()<deadline:
        state=health()
        if state and state.get('pid') == process.pid and state.get('archive') == str(library):
            (STATE/'server.pid').write_text(str(process.pid))
            return
        if process.poll() is not None: break
        time.sleep(.15)
    raise RuntimeError(f'Server did not start. See {STATE / "server.log"}')

def stop():
    state=health()
    if not state:
        print('Sound library is not running.'); return
    record=STATE/'server.pid'
    if not record.exists() or record.read_text().strip()!=str(state['pid']):
        raise RuntimeError('This server was started separately; stop it in its original terminal.')
    os.kill(state['pid'],signal.SIGTERM)
    deadline=time.monotonic()+5
    while health() and time.monotonic()<deadline: time.sleep(.1)
    if health(): raise RuntimeError('Server has not stopped yet.')
    record.unlink(missing_ok=True)
    print('Sound library stopped.')

def link(args, catalog):
    params={}
    view=args.view or 'sounds'
    item=args.item
    if args.file:
        item=hashlib.sha256(str(Path(args.file).expanduser().resolve()).encode()).hexdigest()[:20]
    if item:
        match=next((i for i in catalog['items'] if i['id']==item),None)
        if not match: raise RuntimeError('The requested file is not in the refreshed library.')
        view=match['collection']
        params['item']=item
    if args.song and not any(s['id']==args.song for s in catalog['songs']):
        raise RuntimeError(f'Unknown song ID: {args.song}')
    params={'view':view,**params}
    for name,value in [('song',args.song),('category',args.category),('q',args.search),('section',args.section)]:
        if value: params[name]=value
    return ORIGIN+'/#'+urlencode(params)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',nargs='?',default='start',choices=['start','status','stop','register-review'])
    parser.add_argument('--preview', type=Path, help='Built preview folder inside the library (register-review).')
    parser.add_argument('--recording', help='Recording ID within a built preview.')
    parser.add_argument('--title', help='Display title for a registered review.')
    parser.add_argument('--view',choices=VIEWS,default=os.environ.get('VIEW') or None)
    parser.add_argument('--song',default=os.environ.get('SONG_ID',''))
    parser.add_argument('--item',default=os.environ.get('ITEM',''))
    parser.add_argument('--file',default=os.environ.get('UI_FILE',''))
    parser.add_argument('--category',default=os.environ.get('CATEGORY',''))
    parser.add_argument('--search',default=os.environ.get('SEARCH',''))
    parser.add_argument('--section',choices=['notes','processing','waveform'],default=os.environ.get('SECTION') or None)
    parser.add_argument('--library', type=Path, default=os.environ.get('LIBRARY') or None)
    parser.add_argument('--open',action='store_true',help='Open in the default browser; otherwise print the URL.')
    args=parser.parse_args()
    if args.command == 'register-review':
        from chord_reviews import register_reviews
        if not args.preview:
            parser.error('register-review requires --preview')
        reviews = register_reviews(library_root(args.library), args.preview.expanduser(),
                                   args.recording, args.song or None, args.title)
        for review in reviews:
            print(ORIGIN + '/#' + urlencode(dict(view='chords', review=review['id'])))
        return
    STATE.mkdir(parents=True,exist_ok=True)
    with (STATE/'server.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if args.command=='stop': stop(); return
        if args.command=='status':
            if health(): print(ORIGIN); return
            print('Sound library is not running.'); raise SystemExit(1)
        ensure_running(library_root(args.library))
        catalog=fetch('/api/refresh',timeout=30)
    url=link(args,catalog)
    print(url)
    if args.open: webbrowser.open(url)

if __name__=='__main__':
    try: main()
    except (OSError,ValueError,URLError,RuntimeError) as exc:
        print(f'Sound library: {exc}',file=sys.stderr); raise SystemExit(1)
