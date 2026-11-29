from dataclasses import dataclass

from project import Problem, fields, identifier, json_object, json_text, members
from review.evaluation import QuestionResult


REVIEW_RECEIPT_TABLE = '''CREATE TABLE IF NOT EXISTS review_receipts (
    operation TEXT PRIMARY KEY,
    release_id TEXT NOT NULL,
    packet_id TEXT NOT NULL,
    item TEXT NOT NULL,
    body TEXT NOT NULL,
    UNIQUE (release_id, packet_id, item)
)'''


@dataclass(frozen=True)
class ReviewReceipt:
    receipt_id: str
    operation: str
    course_id: str
    release_id: str
    packet_id: str
    item: str
    participant: str
    results: tuple
    role = 'review'

    def to_dict(self):
        return {'version': 1, 'role': self.role, 'receipt_id': self.receipt_id,
                'operation': self.operation, 'course_id': self.course_id, 'release_id': self.release_id,
                'packet_id': self.packet_id, 'item': self.item, 'participant': self.participant,
                'results': [result.to_dict() for result in self.results]}


def encode_review_receipt(receipt):
    return json_text(receipt.to_dict())


def decode_review_receipt(payload):
    keys = 'receipt_id operation course_id release_id packet_id item participant'
    data = fields(json_object(payload), 'version role results ' + keys, '盲评原执')
    if type(data['version']) is not int or data['version'] != 1 or data['role'] != 'review':
        raise Problem(422, '无效的盲评原执种类或版本')
    identity = {key: identifier(data[key], key) for key in keys.split()}
    results = []
    seen = set()
    for row in members(data['results'], '盲评结果'):
        fields(row, 'question answer correct', '分项结果')
        question = identifier(row['question'], '题号')
        answer = identifier(row['answer'], '实答码')
        if type(row['correct']) is not bool or question in seen:
            raise Problem(422, '盲评分项无效')
        seen.add(question)
        results.append(QuestionResult(question, answer, row['correct']))
    return ReviewReceipt(**identity, results=tuple(results))


def find_review_receipt(connection, operation):
    row = connection.execute('SELECT body FROM review_receipts WHERE operation = ?', (operation,)).fetchone()
    return decode_review_receipt(row['body']) if row is not None else None


def receipt_for_review_item(connection, release_id, packet_id, item):
    row = connection.execute('''SELECT body FROM review_receipts
                                WHERE release_id = ? AND packet_id = ? AND item = ?''',
                             (release_id, packet_id, item)).fetchone()
    return decode_review_receipt(row['body']) if row is not None else None


def save_review_receipt(connection, receipt):
    connection.execute('INSERT INTO review_receipts VALUES (?, ?, ?, ?, ?)',
                       (receipt.operation, receipt.release_id, receipt.packet_id, receipt.item,
                        encode_review_receipt(receipt)))
