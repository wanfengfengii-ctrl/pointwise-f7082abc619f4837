from course.manifest import decode_manifest, encode_manifest
from course.sameframe import decode_report, is_closure_notice, is_closure_report
from demo.receipts import decode_demo_receipt
from feedback.provenance import verify_receipt_scope, verify_report_scope
from feedback.reconcile import reconcile_receipts
from project import Problem, database, install, json_object, json_text
from review.receipts import decode_review_receipt


MANIFEST_TABLE = '''CREATE TABLE IF NOT EXISTS registered_manifests (
    release_id TEXT PRIMARY KEY,
    body TEXT NOT NULL
)'''
RECEIVED_TABLE = '''CREATE TABLE IF NOT EXISTS received_receipts (
    receipt_id TEXT PRIMARY KEY,
    release_id TEXT NOT NULL REFERENCES registered_manifests(release_id),
    role TEXT NOT NULL,
    packet_id TEXT NOT NULL,
    item TEXT NOT NULL,
    body TEXT NOT NULL,
    UNIQUE (release_id, role, packet_id, item)
)'''
REPORTS_TABLE = '''CREATE TABLE IF NOT EXISTS closure_reports (
    release_id TEXT NOT NULL REFERENCES registered_manifests(release_id),
    packet_id TEXT NOT NULL,
    item TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (release_id, packet_id, item)
)'''


class ReceiptStore:
    def __init__(self, path):
        from feedback.booklet import BOOKLET_TABLE

        self.path = path
        install(path, MANIFEST_TABLE, RECEIVED_TABLE, REPORTS_TABLE, BOOKLET_TABLE)

    def release_ids(self):
        with database(self.path) as connection:
            return [row[0] for row in connection.execute('SELECT release_id FROM registered_manifests ORDER BY release_id')]


def register_release_manifest(store, payload):
    manifest = decode_manifest(payload)
    body = encode_manifest(manifest)
    with database(store.path, write=True) as connection:
        saved = connection.execute('SELECT body FROM registered_manifests WHERE release_id = ?',
                                   (manifest.release_id,)).fetchone()
        if saved and saved['body'] != body:
            raise Problem(409, '同发行号的清单内容冲突')
        if not saved:
            connection.execute('INSERT INTO registered_manifests VALUES (?, ?)', (manifest.release_id, body))
    return {'release_id': manifest.release_id, 'status': 'duplicate' if saved else 'registered'}


def read_manifest(connection, release_id):
    row = connection.execute('SELECT body FROM registered_manifests WHERE release_id = ?', (release_id,)).fetchone()
    if row is None:
        raise Problem(404, '讲评台未登记该发行')
    return decode_manifest(row['body'])


def _decode_receipt(payload):
    data = json_object(payload)
    if data.get('role') == 'review':
        return decode_review_receipt(data)
    if data.get('role') == 'demo':
        return decode_demo_receipt(data)
    raise Problem(422, '无法识别原执类别')


def list_received_receipts(store, release_id, connection=None):
    if connection is None:
        with database(store.path) as reader:
            return list_received_receipts(store, release_id, reader)
    rows = connection.execute('SELECT body FROM received_receipts WHERE release_id = ? ORDER BY receipt_id',
                              (release_id,))
    return [_decode_receipt(row['body']) for row in rows]


def list_closure_reports(store, release_id, connection=None):
    if connection is None:
        with database(store.path) as reader:
            return list_closure_reports(store, release_id, reader)
    rows = connection.execute('''SELECT body FROM closure_reports WHERE release_id = ?
                                 ORDER BY packet_id, item''', (release_id,))
    return [decode_report(row['body']) for row in rows]


def _status(store, connection, manifest):
    receipts = list_received_receipts(store, manifest.release_id, connection)
    reports = list_closure_reports(store, manifest.release_id, connection)
    completeness = reconcile_receipts(manifest, receipts, reports)
    return {'release_id': manifest.release_id, 'title': manifest.title, **completeness.to_dict()}


def read_receipt_status(store, release_id):
    with database(store.path) as connection:
        return _status(store, connection, read_manifest(connection, release_id))


def receive_receipt(store, release_id, payload):
    if is_closure_notice(payload):
        raise Problem(409, '同片截止通知只供席面装入，不能作为讲评原据')
    if is_closure_report(payload):
        return _receive_report(store, release_id, payload)
    receipt = _decode_receipt(payload)
    if receipt.release_id != release_id:
        raise Problem(409, '原执与当前收件发行不符')
    body = json_text(receipt.to_dict())
    with database(store.path, write=True) as connection:
        manifest = read_manifest(connection, release_id)
        saved = connection.execute('SELECT body FROM received_receipts WHERE receipt_id = ?',
                                   (receipt.receipt_id,)).fetchone()
        if saved:
            if saved['body'] != body:
                raise Problem(409, '同原执号异文')
            outcome = 'duplicate'
        else:
            source = verify_receipt_scope(manifest, receipt)
            key = (release_id, *source.key)
            covered = connection.execute('''SELECT receipt_id FROM received_receipts
                                            WHERE release_id = ? AND role = ? AND packet_id = ? AND item = ?''',
                                         key).fetchone()
            if covered:
                raise Problem(409, '该事项已有不同原执')
            _check_report_consistency(connection, release_id, receipt)
            connection.execute('INSERT INTO received_receipts VALUES (?, ?, ?, ?, ?, ?)',
                               (receipt.receipt_id, *key, body))
            outcome = 'received'
        return {'status': outcome, 'receipt_id': receipt.receipt_id, **_status(store, connection, manifest)}


def _check_report_consistency(connection, release_id, receipt):
    """A closure report and a blind receipt for the same seat must agree."""
    if receipt.role != 'review':
        return
    row = connection.execute('''SELECT body FROM closure_reports
                                WHERE release_id = ? AND packet_id = ? AND item = ?''',
                             (release_id, receipt.packet_id, receipt.item)).fetchone()
    if row is None:
        return
    report = decode_report(row['body'])
    if not report['submitted']:
        raise Problem(409, '同片关闭报告称未交，与该盲评原执冲突')
    if report['receipt_id'] != receipt.receipt_id:
        raise Problem(409, '同片关闭报告引用了另一份盲评原执')


def _receive_report(store, release_id, payload):
    report = decode_report(payload)
    if report['release_id'] != release_id:
        raise Problem(409, '同片关闭报告与当前收件发行不符')
    body = json_text(report)
    with database(store.path, write=True) as connection:
        manifest = read_manifest(connection, release_id)
        verify_report_scope(manifest, report)
        saved = connection.execute('''SELECT body FROM closure_reports
                                      WHERE release_id = ? AND packet_id = ? AND item = ?''',
                                   (release_id, report['packet_id'], report['item'])).fetchone()
        if saved:
            if saved['body'] != body:
                raise Problem(409, '该事项已有不同同片关闭报告')
            outcome = 'duplicate'
        else:
            _check_report_against_receipt(connection, release_id, report)
            connection.execute('INSERT INTO closure_reports VALUES (?, ?, ?, ?)',
                               (release_id, report['packet_id'], report['item'], body))
            outcome = 'received'
        return {'status': outcome, 'kind': 'closure-report', **_status(store, connection, manifest)}


def _check_report_against_receipt(connection, release_id, report):
    """A closure report must not contradict a receipt the desk already holds."""
    if report['submitted']:
        return
    row = connection.execute('''SELECT body FROM received_receipts
                                WHERE release_id = ? AND role = 'review' AND packet_id = ? AND item = ?''',
                             (release_id, report['packet_id'], report['item'])).fetchone()
    if row is None:
        return
    receipt = decode_review_receipt(row['body'])
    if receipt.participant != report['participant']:
        raise Problem(409, '同片关闭报告与已收原执冲突')
    raise Problem(409, '同片关闭报告称未交，但已收该盲评原执')


def receive_material(store, release_id, payload):
    """Desk accepts receipt files; a closure report may also be delivered by file."""
    return receive_receipt(store, release_id, payload)
