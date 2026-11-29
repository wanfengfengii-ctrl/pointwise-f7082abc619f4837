from catalog.media import decode_image, encode_image, load_image
from catalog.preview import build_anonymous_preview
from course.rubric import freeze_rubric
from course.sameframe import guard_for, normalize_guard
from project import (Problem, fields, fields_optional, identifier, json_object, json_text, members, text)


PACKET_TABLE = '''CREATE TABLE IF NOT EXISTS local_packets (
    release_id TEXT NOT NULL,
    packet_id TEXT NOT NULL,
    role TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (release_id, packet_id, role)
)'''


def _guard_view(manifest, assignment):
    guard = guard_for(manifest.guards, assignment.participant, assignment.photo_id)
    return guard.view() if guard is not None else None


def _item_guard(manifest, assignment):
    view = _guard_view(manifest, assignment)
    return {'guard': view} if view is not None else {}


def _packet(manifest, assignments, role, items):
    return {'version': 1, 'role': role, 'release_id': manifest.release_id,
            'course_id': manifest.course_id, 'title': manifest.title,
            'packet_id': assignments[0].packet_id, 'items': items}


def build_review_packet(connection, manifest, assignments, revisions):
    items = []
    for assignment in assignments:
        revision = revisions[assignment.photo_id]
        preview = build_anonymous_preview(connection, revision)
        items.append({'item': assignment.item, 'participant': assignment.participant,
                      **_item_guard(manifest, assignment),
                      'image': preview.to_dict(),
                      'questions': manifest.photo(assignment.photo_id)['questions']})
    return _packet(manifest, assignments, 'review', items)


def build_demo_packet(connection, manifest, assignments, revisions):
    items = []
    for assignment in assignments:
        revision = revisions[assignment.photo_id]
        items.append({'item': assignment.item, 'participant': assignment.participant,
                      **_item_guard(manifest, assignment),
                      'revision': revision.revision, 'notes': revision.notes,
                      'image': encode_image(load_image(connection, revision.image_digest))})
    return _packet(manifest, assignments, 'demo', items)


def encode_packet(packet):
    return json_text(packet)


def _decode_guard(value):
    if value is None:
        return None
    return normalize_guard(value, '同片保护')


def decode_seat_packet(payload, role):
    data = fields(json_object(payload), 'version role release_id course_id title packet_id items', '分席单')
    if type(data['version']) is not int or data['version'] != 1:
        raise Problem(422, '不支持该分席单版本')
    if data['role'] != role or role not in ('review', 'demo'):
        raise Problem(409, '材料不属于本席')
    for key in ('release_id', 'course_id', 'packet_id'):
        identifier(data[key], key)
    text(data['title'], '课名', 160)
    normalized = []
    seen = set()
    for item in members(data['items'], '分席事项'):
        base = 'item participant image questions' if role == 'review' else 'item participant image revision notes'
        fields_optional(item, base, 'guard', '分席事项')
        code = identifier(item['item'], '片号')
        identifier(item['participant'], '参与者')
        if code in seen:
            raise Problem(422, '同一材料含重复事项')
        seen.add(code)
        row = dict(item, guard=_decode_guard(item.get('guard')),
                   image=encode_image(decode_image(item['image'])))
        if role == 'review':
            row['questions'] = [question.to_dict() for question in freeze_rubric(item['questions'])]
        else:
            if type(item['revision']) is not int or item['revision'] < 1:
                raise Problem(422, '示范修订号无效')
            text(item['notes'], '拍摄说明')
        normalized.append(row)
    return dict(data, items=normalized)


def store_local_packet(connection, packet):
    key = (packet['release_id'], packet['packet_id'], packet['role'])
    body = encode_packet(packet)
    previous = connection.execute('''SELECT body FROM local_packets
                                     WHERE release_id = ? AND packet_id = ? AND role = ?''', key).fetchone()
    if previous is not None:
        if previous['body'] != body:
            raise Problem(409, '同一席单与已装入材料不同')
        return 'duplicate'
    connection.execute('INSERT INTO local_packets VALUES (?, ?, ?, ?)', (*key, body))
    return 'imported'


def local_packet(connection, role, release_id, packet_id):
    row = connection.execute('''SELECT body FROM local_packets
                                WHERE release_id = ? AND packet_id = ? AND role = ?''',
                             (release_id, packet_id, role)).fetchone()
    if row is None:
        raise Problem(409, '本席没有该发行的席单')
    return json_object(row['body'])


def local_item(connection, role, release_id, packet_id, item):
    packet = local_packet(connection, role, release_id, packet_id)
    for entry in packet['items']:
        if entry['item'] == item:
            return packet, entry
    raise Problem(409, '片号不在本席单内')


def list_local_packets(connection, role):
    rows = connection.execute('SELECT body FROM local_packets WHERE role = ? ORDER BY release_id, packet_id', (role,))
    return [json_object(row['body']) for row in rows]
