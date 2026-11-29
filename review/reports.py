"""盲评席的同片关闭报告：关闭资格后核对该项是否已有正式作答。

报告只含席单坐标与关闭依据，不含原片号，可随原执一起交到讲评台。
首次出具后留存，重开工作台可按同一席单坐标查回当时依据。
"""
from course.sameframe import REPORT_KIND, basis_text, closure_state, encode_report
from course.packets import local_item
from project import Problem, database, identifier, json_object
from review.receipts import receipt_for_review_item


REPORT_TABLE = '''CREATE TABLE IF NOT EXISTS closure_reports (
    release_id TEXT NOT NULL,
    packet_id TEXT NOT NULL,
    item TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (release_id, packet_id, item)
)'''


def build_closure_report(packet, entry, closes_at, receipt):
    method = (entry.get('guard') or {}).get('method') or 'deadline'
    return {'version': 1, 'kind': REPORT_KIND, 'release_id': packet['release_id'],
            'course_id': packet['course_id'], 'packet_id': packet['packet_id'],
            'item': entry['item'], 'participant': entry['participant'], 'method': method,
            'closes_at': closes_at, 'submitted': receipt is not None,
            'receipt_id': receipt.receipt_id if receipt is not None else None,
            'basis': basis_text(method, closes_at)}


def _stored(connection, release_id, packet_id, item):
    row = connection.execute('''SELECT body FROM closure_reports
                                WHERE release_id = ? AND packet_id = ? AND item = ?''',
                             (release_id, packet_id, item)).fetchone()
    return json_object(row['body']) if row is not None else None


def read_closure_report(store, release_id, packet_id, item):
    identifier(release_id, '发行号')
    identifier(packet_id, '席单号')
    identifier(item, '片号')
    with database(store.path, write=True) as connection:
        stored = _stored(connection, release_id, packet_id, item)
        if stored is not None:
            return stored
        packet, entry = local_item(connection, 'review', release_id, packet_id, item)
        state = closure_state(connection, entry.get('guard'), release_id, 'review', packet_id, item)
        receipt = receipt_for_review_item(connection, release_id, packet_id, item)
        if not state['guarded']:
            raise Problem(404, '该项没有同片保护')
        if state['state'] != 'closed':
            raise Problem(409, '首交资格尚未关闭，暂不能出具关闭报告')
        report = build_closure_report(packet, entry, state['closes_at'], receipt)
        connection.execute('INSERT INTO closure_reports VALUES (?, ?, ?, ?)',
                           (release_id, packet_id, item, encode_report(report)))
        return report
