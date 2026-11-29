from dataclasses import dataclass

from course.manifest import expected_items
from course.sameframe import guard_for
from project import Problem


@dataclass(frozen=True)
class ReceiptProvenance:
    role: str
    packet_id: str
    item: str
    participant: str
    photo_id: str
    revision: int
    receipt_id: str
    operation: str

    @property
    def key(self):
        return self.role, self.packet_id, self.item


def resolve_receipt_item(manifest, receipt):
    key = (receipt.role, receipt.packet_id, receipt.item)
    for assignment in expected_items(manifest):
        if assignment.key == key and assignment.participant == receipt.participant:
            photo = manifest.photo(assignment.photo_id)
            return ReceiptProvenance(*key, receipt.participant, assignment.photo_id, photo['revision'],
                                     receipt.receipt_id, receipt.operation)
    raise Problem(409, '原执不对应发行中的分席事项')


def verify_receipt_scope(manifest, receipt):
    if (receipt.course_id, receipt.release_id) != (manifest.course_id, manifest.release_id):
        raise Problem(409, '原执所属课程或发行不符')
    source = resolve_receipt_item(manifest, receipt)
    if receipt.role == 'demo':
        if receipt.revision != source.revision:
            raise Problem(409, '示范原执修订与发行不符')
    else:
        questions = manifest.photo(source.photo_id)['questions']
        if len(receipt.results) != len(questions):
            raise Problem(409, '原执缺少冻结题目的分项')
        for result, question in zip(receipt.results, questions):
            codes = {entry['code'] for entry in question['options']}
            if result.question != question['question'] or result.answer not in codes:
                raise Problem(409, '分项原据与冻结题目不符')
    return source


def verify_report_scope(manifest, report):
    """Confirm a closure report names a guarded blind-review seat of this release."""
    if report['course_id'] != manifest.course_id:
        raise Problem(409, '同片关闭报告所属课程不符')
    key = ('review', report['packet_id'], report['item'])
    assignment = next((item for item in expected_items(manifest) if item.key == key), None)
    if assignment is None or assignment.participant != report['participant']:
        raise Problem(409, '同片关闭报告不对应发行中的盲评事项')
    guard = guard_for(manifest.guards, assignment.participant, assignment.photo_id)
    if guard is None:
        raise Problem(409, '该盲评事项没有同片保护')
    if report['method'] != guard.method:
        raise Problem(409, '同片关闭报告的方式与发行不符')
    if guard.closes_at is not None and report['closes_at'] != guard.closes_at:
        raise Problem(409, '同片关闭报告的到期与发行不符')
    return assignment
