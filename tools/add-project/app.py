"""Launch the Fusion 360 portfolio editor in a local browser."""

from dataclasses import asdict
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from subprocess import Popen
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import unquote
import webbrowser

from portfolio import Project, add_project, draft_copy

ASSETS = Path(__file__).resolve().parent
REPO = ASSETS.parents[1]
LOOPBACK = '127.0.0.1'
MIB = 1024 * 1024
MAX_HEADER = 32768
UPLOADS = {
    '/save': {'step': 100 * MIB, 'stl': 100 * MIB, 'cover': 30 * MIB, 'thumbnail': MIB},
    '/draft': {'preview': 4 * MIB},
}
FIELDS = {'title': 100, 'caption': 160, 'overview': 1000, 'notes': 2500, 'alt': 200}
STATIC = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
          '/style.css': ('style.css', 'text/css')}


def repo_id(repo):
    return sha256(os.fsencode(os.path.normcase(repo))).hexdigest()


class PortfolioServer(ThreadingHTTPServer):
    def __init__(self, repo, port):
        super().__init__((LOOPBACK, port), Handler)
        self.repo = repo
        self.identity = repo_id(repo)
        self.host = f'{LOOPBACK}:{self.server_port}'
        self.origin = f'http://{self.host}'
        self.token = token_urlsafe(32)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def log_message(self, *_args):
        pass

    def send(self, status, body, content_type='application/json'):
        self.send_response(status)
        self.send_header('Content-Type', f'{content_type}; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy',
                         "default-src 'none'; script-src 'self'; style-src 'self'; img-src blob:; "
                         "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def result(self, status, **body):
        self.send(status, json.dumps(body).encode('utf-8'))

    def do_GET(self):
        if self.headers.get('Host') != self.server.host:
            self.result(403, error='Open the app through its launcher.')
        elif self.path == '/health':
            self.result(200, portfolio=self.server.identity)
        elif self.path not in STATIC:
            self.result(404, error='Page unavailable.')
        else:
            name, content_type = STATIC[self.path]
            body = (ASSETS / name).read_bytes()
            if self.path == '/':
                body = body.replace(b'{{TOKEN}}', self.server.token.encode('ascii'))
            self.send(200, body, content_type)

    def do_POST(self):
        token = self.headers.get('X-Portfolio-Token', '')
        if (self.headers.get('Host') != self.server.host
                or self.headers.get('Origin') != self.server.origin
                or not compare_digest(token.encode('latin-1'), self.server.token.encode('ascii'))):
            self.result(403, error='Reopen the app through its launcher and try again.')
            return
        if self.path == '/quit':
            self.result(200, stopped=True)
            Thread(target=self.server.shutdown, daemon=True).start()
            return
        if self.path.startswith('/open-folder/'):
            self.open_folder()
            return
        if self.path not in UPLOADS:
            self.result(404, error='Action unavailable.')
            return

        try:
            # Stage uploads on the checkout's drive so the final moves are local and atomic.
            with TemporaryDirectory(prefix='.add-project-', dir=self.server.repo) as directory:
                staging = Path(directory)
                project, key = self.read_upload(staging)
                if self.path == '/draft':
                    if not project.slug or not key or len(key) > 512:
                        raise ValueError('Enter a project name and a Gemini API key.')
                    response = {'draft': asdict(draft_copy(key, project, staging / 'preview'))}
                else:
                    folder = add_project(self.server.repo, project, staging)
                    response = {'folder': f'projects/{folder.name}'}
        except ValueError as error:
            self.result(400, error=str(error))
        except OSError:
            self.result(500, error='Could not read or write the portfolio files. Check that the checkout is writable.')
        else:
            self.result(200, **response)

    def open_folder(self):
        projects = (self.server.repo / 'projects').resolve()
        try:
            slug = unquote(self.path.removeprefix('/open-folder/'))
            folder = (projects / slug).resolve()
            if folder.parent != projects or not folder.is_dir():
                raise ValueError
            if os.name == 'nt':
                os.startfile(folder)
            else:
                Popen(['xdg-open', str(folder)])
        except (OSError, ValueError):
            self.result(400, error='Could not open the project folder.')
        else:
            self.result(200, opened=True)

    def read_upload(self, staging):
        limits = UPLOADS[self.path]
        if self.headers.get('Content-Type') != 'application/octet-stream':
            raise ValueError('Invalid upload. Select the files again.')
        length = self.headers.get('Content-Length', '')
        if not length.isascii() or not length.isdecimal() or len(length) > 10:
            raise ValueError('The upload size could not be read.')
        if not 0 < int(length) <= MAX_HEADER + sum(limits.values()):
            raise ValueError('The selected files are too large.')

        # One line of JSON carries text and byte counts, followed by the files in endpoint order.
        header = self.rfile.readline(min(MAX_HEADER, int(length)))
        if not header.endswith(b'\n'):
            raise ValueError('Invalid upload header.')
        try:
            metadata = json.loads(header)
            sizes = metadata['sizes']
            fields = metadata['project']
            key = metadata.get('key', '')
            if not isinstance(key, str) or set(sizes) != set(limits):
                raise ValueError
            for name, limit in limits.items():
                if type(sizes[name]) is not int or not 0 < sizes[name] <= limit:
                    raise ValueError
            if len(header) + sum(sizes.values()) != int(length):
                raise ValueError
            for name, limit in FIELDS.items():
                if not isinstance(fields[name], str) or len(fields[name]) > limit:
                    raise ValueError
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            raise ValueError('Check the form text and file sizes, then try again.') from error
        for name in limits:
            remaining = sizes[name]
            with (staging / name).open('wb') as target:
                while remaining:
                    chunk = self.rfile.read(min(remaining, MIB))
                    if not chunk:
                        raise ValueError('The upload was interrupted. Try again.')
                    target.write(chunk)
                    remaining -= len(chunk)
        return Project(**{name: fields[name].strip() for name in FIELDS}), key.strip()


def launch(repo=REPO):
    if not (repo / 'README.md').is_file() or not (repo / 'projects').is_dir():
        raise RuntimeError('Keep the launcher in tools/add-project inside the portfolio checkout.')
    identity = repo_id(repo)
    port = 20000 + int(identity[:8], 16) % 20000
    try:
        server = PortfolioServer(repo, port)
    except OSError as error:
        connection = HTTPConnection(LOOPBACK, port, timeout=2)
        try:
            connection.request('GET', '/health')
            response = connection.getresponse()
            already_running = response.status == 200 and json.loads(response.read()).get('portfolio') == identity
        except (OSError, ValueError, HTTPException, AttributeError):
            already_running = False
        finally:
            connection.close()
        if not already_running:
            raise RuntimeError('The portfolio app could not open its local port. Try restarting your computer.') from error
        webbrowser.open(f'http://{LOOPBACK}:{port}/')
        return
    with server:
        Thread(target=webbrowser.open, args=(f'{server.origin}/',), daemon=True).start()
        server.serve_forever()


if __name__ == '__main__':
    launch()
