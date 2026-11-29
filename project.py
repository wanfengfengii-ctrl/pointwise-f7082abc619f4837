import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, quote, unquote, urlsplit


class Problem(Exception):
    def __init__(self, status, message, **details):
        super().__init__(message)
        self.status = status
        self.details = details


def identifier(value, label='标识'):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,95}', value):
        raise Problem(422, f'{label}格式无效')
    return value


def text(value, label, limit=4000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise Problem(422, f'{label}无效')
    return value


def members(value, label):
    if not isinstance(value, list) or not value:
        raise Problem(422, f'{label}须为非空列表')
    return value


def fields(value, names, label):
    if not isinstance(value, dict) or value.keys() != set(names.split()):
        raise Problem(422, f'{label}字段无效')
    return value


def fields_optional(value, required, optional, label):
    """Accept exactly the required keys plus an allowed set of optional keys."""
    want = set(required.split())
    allow = want | set(optional.split())
    if not isinstance(value, dict) or not want <= set(value) <= allow:
        raise Problem(422, f'{label}字段无效')
    return value


def utcnow():
    return datetime.now(timezone.utc)


def iso_time(value):
    return value.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_time(value, label='时间'):
    if not isinstance(value, str) or not value.strip():
        raise Problem(422, f'{label}无效')
    try:
        parsed = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError as exc:
        raise Problem(422, f'{label}无效') from exc
    if parsed.tzinfo is None:
        raise Problem(422, f'{label}须包含时区')
    return parsed.astimezone(timezone.utc)


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON field')
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError(value)


def json_object(payload):
    if isinstance(payload, dict):
        return payload
    try:
        value = json.loads(payload, object_pairs_hook=_unique_pairs, parse_constant=_invalid_constant)
    except (TypeError, ValueError, RecursionError) as exc:
        raise Problem(422, '无法读取 JSON') from exc
    if not isinstance(value, dict):
        raise Problem(422, '需要 JSON 对象')
    return value


@contextmanager
def database(path, *, write=False):
    connection = sqlite3.connect(path, isolation_level=None, timeout=5)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute('PRAGMA foreign_keys = ON')
        connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def install(path, *statements):
    with database(path, write=True) as connection:
        for statement in statements:
            connection.execute(statement)


def html(value):
    return escape(str(value), quote=True)


def url(*parts):
    return '/' + '/'.join(quote(str(part), safe='') for part in parts)


def link(title, *parts):
    return f'<a href="{html(url(*parts))}">{html(title)}</a>'


def frame(title, body):
    heading = html(title)
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{heading}</title><style>
body {{ font: 16px/1.6 system-ui,sans-serif; margin: 0; color: #202c2a; background: #f4f6f2 }}
main {{ max-width: 52rem; padding: 2rem 1rem 4rem; margin: auto }}
a {{ color: #15544d }} img {{ width: min(100%, 28rem); height: auto; display: block; border-radius: .4rem }}
fieldset, article {{ background: white; border: 1px solid #c7d0ca; padding: 1rem; margin: 1rem 0 }}
label {{ display: block; margin: .5rem 0 }} button {{ padding: .45rem .9rem; margin: .5rem 0 }}
.notes {{ white-space: pre-wrap }} code {{ overflow-wrap: anywhere }}
</style><main><nav><a href="/">工作台首页</a></nav><h1>{heading}</h1>{body}</main></html>'''


class LocalHandler(BaseHTTPRequestHandler):
    max_body = 2 * 1024 * 1024

    def log_message(self, format, *args):
        return None

    @property
    def store(self):
        return self.server.store

    @property
    def wants_json(self):
        return ('application/json' in self.headers.get('Accept', '') or
                self.headers.get_content_type() == 'application/json')

    def do_GET(self):
        self._dispatch(self.get)

    def do_POST(self):
        self._dispatch(self.post)

    def _dispatch(self, route):
        try:
            path = urlsplit(self.path).path.strip('/')
            parts = [unquote(piece) for piece in path.split('/')] if path else []
            route(parts)
        except Problem as exc:
            title = str(exc)
            missing = exc.details.get('missing', [])
            body = '<ul>' + ''.join(
                f'<li>{html(item["role"])} / {html(item["packet_id"])} / {html(item["item"])}</li>'
                for item in missing
            ) + '</ul>' if missing else ''
            self.answer({'error': title, **exc.details}, title, body, exc.status)

    def send_content(self, content, media_type, status=200, attachment=None):
        if isinstance(content, str):
            content = content.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', media_type)
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if attachment:
            self.send_header('Content-Disposition', f'attachment; filename="{attachment}"')
        self.end_headers()
        self.wfile.write(content)

    def answer(self, data, title, body, status=200):
        if self.wants_json:
            self.send_content(json_text(data), 'application/json; charset=utf-8', status)
        else:
            self.send_content(frame(title, body), 'text/html; charset=utf-8', status)

    def download(self, data, name):
        self.send_content(data, 'application/json; charset=utf-8', attachment=name)

    def read_body(self):
        try:
            length = int(self.headers.get('Content-Length', ''))
        except ValueError as exc:
            raise Problem(422, '请求缺少有效长度') from exc
        if not 0 <= length <= self.max_body:
            raise Problem(413, '表单太大')
        return self.rfile.read(length)

    def form(self):
        if self.headers.get_content_type() != 'application/x-www-form-urlencoded':
            raise Problem(422, '需要网页表单')
        try:
            return parse_qsl(self.read_body().decode('utf-8'), keep_blank_values=True,
                             strict_parsing=True, errors='strict', max_num_fields=200)
        except ValueError as exc:
            raise Problem(422, '表单格式无效') from exc

    def object_input(self):
        if self.headers.get_content_type() == 'application/json':
            return json_object(self.read_body())
        pairs = self.form()
        try:
            return _unique_pairs(pairs)
        except ValueError as exc:
            raise Problem(422, '表单字段重复') from exc

    def uploaded_file(self, name):
        if self.headers.get_content_type() != 'multipart/form-data':
            raise Problem(422, '需要上传原执文件')
        header = self.headers['Content-Type']
        try:
            message = BytesParser(policy=policy.default).parsebytes(
                b'Content-Type: ' + header.encode('ascii') + b'\r\n\r\n' + self.read_body())
        except ValueError as exc:
            raise Problem(422, '上传格式无效') from exc
        parts = list(message.iter_parts())
        if (message.defects or len(parts) != 1 or parts[0].defects or
                parts[0].get_content_disposition() != 'form-data' or
                parts[0].get_param('name', header='content-disposition') != name):
            raise Problem(422, '需要一份原执文件')
        payload = parts[0].get_payload(decode=True)
        if not payload:
            raise Problem(422, '原执文件为空')
        return payload


def local_server(handler, store, port=0):
    server = ThreadingHTTPServer(('127.0.0.1', port), handler)
    server.store = store
    return server


def workbench_main(description, file_command, open_store, import_document, serve):
    from argparse import ArgumentParser
    from pathlib import Path

    parser = ArgumentParser(description=description)
    parser.add_argument('--db', required=True)
    commands = parser.add_subparsers(dest='action', required=True)
    import_parser = commands.add_parser(file_command)
    import_parser.add_argument('file', type=Path)
    serve_parser = commands.add_parser('serve')
    serve_parser.add_argument('--port', type=int, required=True)
    args = parser.parse_args()
    try:
        store = open_store(args.db)
        if args.action == file_command:
            print(json_text(import_document(store, args.file.read_bytes())))
        else:
            with serve(store, args.port) as server:
                print(f'http://127.0.0.1:{server.server_port}/', flush=True)
                server.serve_forever()
    except (Problem, OSError) as exc:
        parser.exit(1, f'{exc}\n')
    except KeyboardInterrupt:
        return 0
    return 0
