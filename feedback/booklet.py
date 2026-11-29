from dataclasses import asdict, dataclass
from uuid import uuid4

from course.manifest import expected_items
from feedback.intake import list_closure_reports, list_received_receipts, read_manifest
from feedback.provenance import verify_receipt_scope
from feedback.reconcile import reconcile_receipts
from project import Problem, database, json_object, json_text


BOOKLET_TABLE = '''CREATE TABLE IF NOT EXISTS booklets (
    booklet_id TEXT PRIMARY KEY,
    release_id TEXT NOT NULL UNIQUE REFERENCES registered_manifests(release_id),
    body TEXT NOT NULL
)'''


@dataclass(frozen=True)
class ClassBooklet:
    booklet_id: str
    release_id: str
    course_id: str
    title: str
    photos: list

    def to_dict(self):
        return asdict(self)


def assemble_booklet(booklet_id, manifest, receipts, reports=()):
    status = reconcile_receipts(manifest, receipts, reports)
    if not status.complete:
        raise Problem(409, '原据尚欠或待核，暂不能签册', missing=status.to_dict()['missing'],
                      pending=status.to_dict()['pending'])
    photos = {}
    for photo in manifest.photos:
        photos[photo['photo_id']] = {'photo_id': photo['photo_id'], 'revision': photo['revision'],
                                    'reviews': [], 'demonstrations': [], 'closed': []}
    by_item = {(receipt.role, receipt.packet_id, receipt.item): receipt for receipt in receipts}
    by_report = {(report['packet_id'], report['item']): report for report in reports}
    for assignment in expected_items(manifest):
        receipt = by_item.get(assignment.key)
        if receipt is None:
            report = by_report.get((assignment.packet_id, assignment.item))
            if report is not None and not report['submitted']:
                photos[assignment.photo_id]['closed'].append({
                    'packet_id': assignment.packet_id, 'item': assignment.item,
                    'participant': assignment.participant,
                    'photo_id': assignment.photo_id, 'status': '闭卷未交',
                    'closes_at': report['closes_at'], 'basis': report['basis']})
            continue
        source = verify_receipt_scope(manifest, receipt)
        photo = photos[source.photo_id]
        origin = asdict(source)
        if receipt.role == 'review':
            rules = manifest.photo(source.photo_id)['questions']
            photo['reviews'].append({'source': origin, 'results': [dict(result.to_dict(), prompt=rule['prompt'])
                                                                    for rule, result in zip(rules, receipt.results)]})
        else:
            demonstration = {'source': origin, 'notes': receipt.notes}
            if getattr(receipt, 'basis', None):
                demonstration['basis'] = receipt.basis
            photo['demonstrations'].append(demonstration)
    return ClassBooklet(booklet_id, manifest.release_id, manifest.course_id, manifest.title, list(photos.values()))


def issue_booklet(store, release_id):
    with database(store.path, write=True) as connection:
        existing = connection.execute('SELECT body FROM booklets WHERE release_id = ?', (release_id,)).fetchone()
        if existing is not None:
            return ClassBooklet(**json_object(existing['body']))
        manifest = read_manifest(connection, release_id)
        receipts = list_received_receipts(store, release_id, connection)
        reports = list_closure_reports(store, release_id, connection)
        booklet = assemble_booklet('B-' + uuid4().hex, manifest, receipts, reports)
        connection.execute('INSERT INTO booklets VALUES (?, ?, ?)',
                           (booklet.booklet_id, release_id, json_text(booklet.to_dict())))
        return booklet


def get_booklet(store, booklet_id):
    with database(store.path) as connection:
        row = connection.execute('SELECT body FROM booklets WHERE booklet_id = ?', (booklet_id,)).fetchone()
    if row is None:
        raise Problem(404, '讲评册号不存在')
    return ClassBooklet(**json_object(row['body']))
