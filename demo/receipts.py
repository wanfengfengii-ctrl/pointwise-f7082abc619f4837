from dataclasses import dataclass

from project import Problem, fields_optional, identifier, json_object, json_text, text


DEMO_RECEIPT_TABLE = '''CREATE TABLE IF NOT EXISTS demo_receipts (
    operation TEXT PRIMARY KEY,
    release_id TEXT NOT NULL,
    packet_id TEXT NOT NULL,
    item TEXT NOT NULL,
    body TEXT NOT NULL,
    UNIQUE (release_id, packet_id, item)
)'''


@dataclass(frozen=True)
class DemoReceipt:
    receipt_id: str
    operation: str
    course_id: str
    release_id: str
    packet_id: str
    item: str
    participant: str
    revision: int
    notes: str
    basis: str = None
    role = 'demo'

    def to_dict(self):
        body = {'version': 1, 'role': self.role, 'receipt_id': self.receipt_id, 'operation': self.operation,
                'course_id': self.course_id, 'release_id': self.release_id, 'packet_id': self.packet_id,
                'item': self.item, 'participant': self.participant, 'revision': self.revision,
                'notes': self.notes}
        if self.basis is not None:
            body['basis'] = self.basis
        return body


def encode_demo_receipt(receipt):
    return json_text(receipt.to_dict())


def decode_demo_receipt(payload):
    keys = 'receipt_id operation course_id release_id packet_id item participant'
    data = fields_optional(json_object(payload), 'version role revision notes ' + keys, 'basis', '示范原执')
    if type(data['version']) is not int or data['version'] != 1 or data['role'] != 'demo':
        raise Problem(422, '无效的示范原执种类或版本')
    identity = {key: identifier(data[key], key) for key in keys.split()}
    if type(data['revision']) is not int or data['revision'] < 1:
        raise Problem(422, '示范原执修订号无效')
    basis = data.get('basis')
    if basis is not None:
        basis = text(basis, '同片保护依据', 200)
    return DemoReceipt(**identity, revision=data['revision'], notes=text(data['notes'], '实显说明'), basis=basis)


def find_demo_receipt(connection, operation):
    row = connection.execute('SELECT body FROM demo_receipts WHERE operation = ?', (operation,)).fetchone()
    return decode_demo_receipt(row['body']) if row is not None else None


def receipt_for_demo_item(connection, release_id, packet_id, item):
    row = connection.execute('''SELECT body FROM demo_receipts
                                WHERE release_id = ? AND packet_id = ? AND item = ?''',
                             (release_id, packet_id, item)).fetchone()
    return decode_demo_receipt(row['body']) if row is not None else None


def save_demo_receipt(connection, receipt):
    connection.execute('INSERT INTO demo_receipts VALUES (?, ?, ?, ?, ?)',
                       (receipt.operation, receipt.release_id, receipt.packet_id, receipt.item,
                        encode_demo_receipt(receipt)))
