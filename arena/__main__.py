"""Run locally with py -m arena."""
import json
import mimetypes
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .model import dashboard, rank, list_builds
from .sync import demo_provider, pob_status

HOST='127.0.0.1'
PORT=int(os.environ.get('POE2_WORKBENCH_PORT', '8754'))
URL=f'http://{HOST}:{PORT}'
HERE=Path(__file__).parent
FILES={('/' if name=='index.html' else '/'+name):HERE/name for name in
       ('index.html','main.js','style.css','shop.js','sim.js','campaign.html')}
FILES['/Campaign-Rewards.md']=HERE.parent/'Campaign-Rewards.md'
lock=threading.Lock()
MAX_BODY_BYTES=1_200_000

class Handler(BaseHTTPRequestHandler):
    def send(self,body,kind='application/json',status=200):
        self.send_response(status)
        self.send_header('Content-Type',kind+'; charset=utf-8')
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'self'; object-src 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        route=self.path.split('?')[0]
        if self.headers.get('Host')!=URL[7:]:
            return self.send_error(403)
        if route in ('/api/builds','/api/status'):
            if self.headers.get('Origin',URL)!=URL or self.headers.get('Sec-Fetch-Site','same-origin')=='cross-site':
                return self.send_error(403)
            result=list_builds() if route=='/api/builds' else {
                'trade':bool(os.environ.get('POE2_TRADE_ADAPTER')) or pob_status() == 'authenticated',
                'demo':demo_provider()}
            return self.send(json.dumps(result).encode())
        path=FILES.get(route)
        if not path or not path.is_file():
            return self.send_error(404)
        kind='text/javascript' if path.suffix=='.js' else mimetypes.guess_type(path)[0]
        self.send(path.read_bytes(),kind or 'text/plain')

    def do_POST(self):
        if (self.headers.get('Host')!=URL[7:] or self.headers.get('Origin')!=URL or
            self.headers.get_content_type()!='application/json'):
            self.send_error(403)
            # Unread POST bytes can reset the connection on Windows and hide
            # the 403. Discard only a bounded body, without parsing it.
            try:
                length=int(self.headers.get('Content-Length',0))
                if 0 < length < MAX_BODY_BYTES:
                    self.connection.settimeout(1)
                    self.rfile.read(length)
            except (OSError, ValueError):
                pass
            return
        try:
            length=int(self.headers.get('Content-Length',0))
            if not 0<length<MAX_BODY_BYTES:raise ValueError('Invalid request size')
            data=json.loads(self.rfile.read(length))
            if not isinstance(data,dict):raise ValueError('Expected a JSON object')
            with lock:
                if self.path=='/api/build':result=dashboard(data)
                elif self.path=='/api/rank':result=rank(data)
                elif self.path=='/api/trade':
                    from .trade import search
                    result=search(data)
                else:return self.send_error(404)
            self.send(json.dumps(result,allow_nan=False).encode())
        except Exception as e:
            message=str(e)[:240] if isinstance(e,(ValueError,RuntimeError)) else 'Unable to complete request. Check PoB installation and connection.'
            self.send(json.dumps({'error':message}).encode(),status=400)

if __name__=='__main__':
    try:server=ThreadingHTTPServer((HOST,PORT),Handler)
    except OSError:
        if '--no-browser' in sys.argv:raise
        import urllib.request
        try:
            with urllib.request.urlopen(URL,timeout=2) as reply:
                if b'<title>PoE2 AI assisted theory crafter with Autoshop 1.0</title>' in reply.read(1024):
                    webbrowser.open(URL)
                    sys.exit(0)
        except OSError:pass
        print('Port in use. If already running, open',URL)
        sys.exit(1)
    print('PoE2 AI assisted theory crafter with Autoshop 1.0',URL,'- Ctrl+C to stop',flush=True)
    if '--no-browser' not in sys.argv:webbrowser.open(URL)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
