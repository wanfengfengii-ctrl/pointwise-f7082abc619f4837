import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from catalog.media import read_image_file
from course.release import ReleaseStore, export_release_materials, prepare_sample
from demo.admission import DemoAdmissions, import_demo_packet
from demo.pages import serve_demo
from feedback.intake import ReceiptStore, register_release_manifest
from feedback.pages import serve_feedback
from project import database, json_text
from review.admission import ReviewAdmissions, import_review_packet
from review.pages import serve_review


SAMPLES = Path(__file__).resolve().parents[1] / 'samples'
NOTES_07 = '河桥暮色。压低曝光，保留桥灯周围的层次；斜向拉索把视线引向桥面。'
NOTES_08 = '活动室窗边。对窗框测光，在桌面保留柔和阴影；窗格形成偏左的视觉重心。'
ANSWER_PAIRS = [('composition', 'C2'), ('brightness', 'B1')]
EXPECTED_RESULTS = [{'question': 'brightness', 'answer': 'B1', 'correct': False},
                    {'question': 'composition', 'answer': 'C2', 'correct': True}]


@contextmanager
def running(server):
    with server:
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.025}, daemon=True)
        worker.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            worker.join(timeout=5)
            if worker.is_alive():
                raise RuntimeError('环回工作台未退出')


def request(base, path, *, method=None, data=None, headers=None):
    opener = build_opener(ProxyHandler({}))
    outgoing = Request(base + path, data=data, method=method, headers=headers or {})
    try:
        response = opener.open(outgoing, timeout=5)
    except HTTPError as exc:
        response = exc
    with response:
        return response.status, response.read()


def api(base, path, payload=None, *, method=None):
    headers = {'Accept': 'application/json'}
    data = None
    if payload is not None:
        data = json_text(payload).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    status, body = request(base, path, data=data, method=method, headers=headers)
    return status, json.loads(body)


def form(base, path, pairs):
    return request(base, path, data=urlencode(pairs).encode('ascii'),
                   headers={'Content-Type': 'application/x-www-form-urlencoded'})


def upload(base, path, file):
    boundary = 'PhotographyClassroomEvidence'
    data = (f'--{boundary}\r\nContent-Disposition: form-data; name="receipt"; filename="receipt.json"\r\n'
            'Content-Type: application/json\r\n\r\n').encode('ascii') + file.read_bytes()
    data += f'\r\n--{boundary}--\r\n'.encode('ascii')
    return request(base, path, data=data, headers={'Content-Type': f'multipart/form-data; boundary={boundary}'})


class Classroom:
    def __init__(self, directory):
        self.directory = directory
        self.office = ReleaseStore(directory / 'office.sqlite')
        self.review = ReviewAdmissions(directory / 'review.sqlite')
        self.demo = DemoAdmissions(directory / 'demo.sqlite')
        self.feedback = ReceiptStore(directory / 'feedback.sqlite')
        self.manifest = prepare_sample(self.office, SAMPLES / 'classroom.json')
        self.release_id = self.manifest.release_id
        self.paths = self.export(self.release_id)

    def export(self, release_id):
        return export_release_materials(self.office, release_id, self.directory / 'materials')

    def load(self, paths=None):
        paths = self.paths if paths is None else paths
        for key, path in paths.items():
            if key.startswith('review.'):
                import_review_packet(self.review, path.read_bytes())
            elif key.startswith('demo.'):
                import_demo_packet(self.demo, path.read_bytes())
            else:
                register_release_manifest(self.feedback, path.read_bytes())

    def reopen(self):
        self.review = ReviewAdmissions(self.review.path)
        self.demo = DemoAdmissions(self.demo.path)
        self.feedback = ReceiptStore(self.feedback.path)

    def review_page(self, store=None):
        return running(serve_review(self.review if store is None else store))

    def demo_page(self):
        return running(serve_demo(self.demo))

    def feedback_page(self):
        return running(serve_feedback(self.feedback))

    def review_url(self, release_id=None, packet='blind-lin', item='A01'):
        return f'/review/{release_id or self.release_id}/{packet}/{item}'

    def demo_url(self, release_id=None, packet='show-lin'):
        return f'/demo/{release_id or self.release_id}/{packet}'

    def class_url(self, release_id=None):
        return f'/class/{release_id or self.release_id}'

    def conduct_review(self, operation='review-07'):
        with self.review_page() as base:
            return api(base, self.review_url(), {'operation': operation, 'answers': ANSWER_PAIRS})

    def conduct_demo(self, item='08', operation='demo-08', packet='show-lin', release_id=None):
        with self.demo_page() as base:
            return api(base, self.demo_url(release_id, packet), {'operation': operation, 'item': item})

    def save_download(self, base, route, filename):
        status, body = request(base, route)
        if status != 200:
            raise RuntimeError(f'原执下载失败：{status}')
        destination = self.directory / filename
        destination.write_bytes(body)
        return destination


class ClassroomCase(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.room = Classroom(Path(temporary.name))

    def count(self, store, table):
        if table not in {'images', 'photo_revisions', 'drafts', 'releases', 'release_packets', 'local_packets',
                         'review_receipts', 'demo_receipts', 'received_receipts', 'booklets'}:
            raise ValueError(table)
        with database(store.path) as connection:
            return connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]

    @staticmethod
    def image(photo_id):
        return read_image_file(SAMPLES / f'{photo_id}.png.b64')
