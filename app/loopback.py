"""Serve only the two rendered files. Docker publishes this on host loopback."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

class Page(BaseHTTPRequestHandler):
    def respond(self, head=False):
        path = urlsplit(self.path).path
        if path not in ('/', '/index.html', '/charts.html'):
            self.send_error(404)
            return
        try:
            page = (Path('/site/current') / (path[1:] or 'index.html')).read_bytes()
        except FileNotFoundError:
            self.send_error(503, 'Waiting for a validated report')
            return
        self.send_response(200)
        self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('Content-Length',str(len(page)))
        self.send_header('Cache-Control','private, no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        if not head:
            self.wfile.write(page)

    def do_GET(self):
        self.respond()

    def do_HEAD(self):
        self.respond(True)

    def log_message(self,*args):
        pass

if __name__=='__main__':
    ThreadingHTTPServer(('0.0.0.0',8080),Page).serve_forever()
