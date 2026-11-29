"""同片保护：同一学员同一原片的盲评首交资格与示范揭示门槛。

教师在发行时为单个“学员 + 原片”启用一条保护，并明示关闭方式：

* ``deadline`` —— 课前明示的到期：到点按各席本机时钟自动关闭；
* ``early``    —— 提前收卷：课上由馆务另发同片截止通知，装入各席后即按通知时刻关闭。

关闭状态只由各席已领材料推出，馆务离线后盲评席与示范席凭本机材料和本机时钟继续办理。
盲评席在关闭后可出具同片关闭报告，写明该项是否已交，作为讲评台“闭卷未交”或“待核”的依据。
盲评材料与页面保持匿名：通知只列本席事项，关闭报告只含席单坐标，不含原片号。
"""
from dataclasses import dataclass

from project import (Problem, database, fields, identifier, install, iso_time, json_object, json_text,
                     members, parse_time, utcnow)


METHODS = {'early': '提前收卷', 'deadline': '课前明示的到期'}
NOTICE_KIND = 'same-frame-closure-notice'
REPORT_KIND = 'same-frame-closure-report'
NOTICE_TABLE = '''CREATE TABLE IF NOT EXISTS closure_notices (
    release_id TEXT NOT NULL,
    role TEXT NOT NULL,
    packet_id TEXT NOT NULL,
    item TEXT NOT NULL,
    closes_at TEXT NOT NULL,
    PRIMARY KEY (release_id, role, packet_id, item)
)'''


@dataclass(frozen=True)
class FrameGuard:
    participant: str
    photo_id: str
    method: str
    closes_at: str = None

    @property
    def key(self):
        return self.participant, self.photo_id

    def to_dict(self):
        return {'participant': self.participant, 'photo_id': self.photo_id,
                'method': self.method, 'closes_at': self.closes_at}

    def view(self):
        """Per-seat view: closure method and its time, never the frame identity."""
        return {'method': self.method, 'closes_at': self.closes_at}


def basis_text(method, closes_at):
    label = METHODS.get(method, method)
    if closes_at is None:
        return f'{label} · 尚未收卷'
    return f'{label} · 到期 {closes_at}'


def normalize_guard(entry, label='同片保护'):
    fields(entry, 'method closes_at', label)
    method = entry['method']
    if method not in METHODS:
        raise Problem(422, '同片保护关闭方式无效')
    closes_at = entry['closes_at']
    if closes_at is None:
        if method == 'deadline':
            raise Problem(422, '课前明示的到期须给出到期时间')
    else:
        closes_at = iso_time(parse_time(closes_at, label + '到期时间'))
    return {'method': method, 'closes_at': closes_at}


def validate_same_frame(entries):
    if entries is None:
        return ()
    if not isinstance(entries, list):
        raise Problem(422, '同片保护须为列表')
    result = []
    seen = set()
    for entry in entries:
        fields(entry, 'participant photo_id method closes_at', '同片保护')
        participant = identifier(entry['participant'], '参与者')
        photo_id = identifier(entry['photo_id'], '原片号')
        normalized = normalize_guard({'method': entry['method'], 'closes_at': entry['closes_at']})
        guard = FrameGuard(participant, photo_id, normalized['method'], normalized['closes_at'])
        if guard.key in seen:
            raise Problem(422, '同一学员同一原片的同片保护重复')
        seen.add(guard.key)
        result.append(guard)
    return tuple(result)


def guard_for(guards, participant, photo_id):
    for guard in guards:
        if guard.key == (participant, photo_id):
            return guard
    return None


# ---------------------------------------------------------------------------
# Closure notices — one small per-seat artifact for early close
# ---------------------------------------------------------------------------

def build_notice(manifest, guard, closes_at, role):
    seats = [{'role': assignment.role, 'packet_id': assignment.packet_id, 'item': assignment.item}
             for assignment in manifest.assignments
             if (assignment.participant, assignment.photo_id) == guard.key and assignment.role == role]
    if not seats:
        raise Problem(404, '该发行没有面向本席的同片保护事项')
    notice = {'version': 1, 'kind': NOTICE_KIND, 'release_id': manifest.release_id,
              'method': guard.method, 'closes_at': iso_time(closes_at), 'seats': seats}
    return notice


def encode_notice(notice):
    return json_text(notice)


def is_closure_notice(payload):
    try:
        value = json_object(payload) if isinstance(payload, (str, bytes, bytearray)) else payload
    except Problem:
        return False
    return isinstance(value, dict) and value.get('kind') == NOTICE_KIND


def is_closure_report(payload):
    try:
        value = json_object(payload) if isinstance(payload, (str, bytes, bytearray)) else payload
    except Problem:
        return False
    return isinstance(value, dict) and value.get('kind') == REPORT_KIND


def decode_notice(payload):
    data = json_object(payload) if isinstance(payload, (str, bytes, bytearray)) else payload
    fields(data, 'version kind release_id method closes_at seats', '同片截止通知')
    if data['kind'] != NOTICE_KIND or type(data['version']) is not int or data['version'] != 1:
        raise Problem(422, '不是有效的同片截止通知')
    release_id = identifier(data['release_id'], '发行号')
    if data['method'] not in METHODS:
        raise Problem(422, '同片截止方式无效')
    closes_at = iso_time(parse_time(data['closes_at'], '同片截止时间'))
    seats = []
    seen = set()
    for entry in members(data['seats'], '通知事项'):
        fields(entry, 'role packet_id item', '通知事项')
        role = entry['role']
        if role not in ('review', 'demo'):
            raise Problem(422, '通知事项角色无效')
        seat = (role, identifier(entry['packet_id'], '席单号'), identifier(entry['item'], '片号'))
        if seat in seen:
            raise Problem(422, '通知事项重复')
        seen.add(seat)
        seats.append({'role': seat[0], 'packet_id': seat[1], 'item': seat[2]})
    return {'version': 1, 'kind': NOTICE_KIND, 'release_id': release_id, 'method': data['method'],
            'closes_at': closes_at, 'seats': seats}


def store_notice(path, notice, role, expected_release=None):
    install(path, NOTICE_TABLE)
    if expected_release is not None and notice['release_id'] != expected_release:
        raise Problem(409, '通知与已装入材料发行不符')
    seats = [seat for seat in notice['seats'] if seat['role'] == role]
    if not seats:
        raise Problem(409, '该通知不含本席事项')
    outcome = 'duplicate'
    with database(path, write=True) as connection:
        for seat in seats:
            key = (notice['release_id'], role, seat['packet_id'], seat['item'])
            row = connection.execute('''SELECT closes_at FROM closure_notices
                                        WHERE release_id = ? AND role = ? AND packet_id = ? AND item = ?''',
                                     key).fetchone()
            if row is None:
                connection.execute('INSERT INTO closure_notices VALUES (?, ?, ?, ?, ?)',
                                   (*key, notice['closes_at']))
                outcome = 'received'
            elif parse_time(notice['closes_at']) < parse_time(row['closes_at']):
                connection.execute('''UPDATE closure_notices SET closes_at = ?
                                      WHERE release_id = ? AND role = ? AND packet_id = ? AND item = ?''',
                                   (notice['closes_at'], *key))
                outcome = 'received'
    return outcome


def notice_closes_at(connection, release_id, role, packet_id, item):
    import sqlite3
    try:
        row = connection.execute('''SELECT closes_at FROM closure_notices
                                    WHERE release_id = ? AND role = ? AND packet_id = ? AND item = ?''',
                                 (release_id, role, packet_id, item)).fetchone()
    except sqlite3.OperationalError:
        return None
    return row['closes_at'] if row is not None else None


def closure_state(connection, guard_view, release_id, role, packet_id, item, when=None):
    """Resolve one seat item's status from that seat's own materials.

    Returns a dict with ``guarded``, ``state`` (``unguarded``/``open``/``closed``),
    the resolved ``closes_at``, ``method`` and a human-readable ``basis``.
    """
    if guard_view is None:
        return {'guarded': False, 'state': 'unguarded', 'closes_at': None, 'method': None, 'basis': None}
    when = when or utcnow()
    times = []
    if guard_view.get('closes_at'):
        times.append(guard_view['closes_at'])
    stored = notice_closes_at(connection, release_id, role, packet_id, item)
    if stored is not None:
        times.append(stored)
    closes_at = min(times, key=parse_time) if times else None
    state = 'closed' if closes_at is not None and parse_time(closes_at) <= when else 'open'
    return {'guarded': True, 'state': state, 'closes_at': closes_at,
            'method': guard_view.get('method'), 'basis': basis_text(guard_view.get('method'), closes_at)}


# ---------------------------------------------------------------------------
# Closure reports — the review seat's basis for the desk
# ---------------------------------------------------------------------------

def encode_report(report):
    return json_text(report)


def decode_report(payload):
    data = json_object(payload) if isinstance(payload, (str, bytes, bytearray)) else payload
    fields(data, 'version kind release_id course_id packet_id item participant method closes_at '
                 'submitted receipt_id basis', '同片关闭报告')
    if data['kind'] != REPORT_KIND or type(data['version']) is not int or data['version'] != 1:
        raise Problem(422, '不是有效的同片关闭报告')
    identity = {key: identifier(data[key], key)
                for key in ('release_id', 'course_id', 'packet_id', 'item', 'participant')}
    if data['method'] not in METHODS:
        raise Problem(422, '同片关闭方式无效')
    if type(data['submitted']) is not bool:
        raise Problem(422, '同片关闭报告的提交状态无效')
    receipt_id = data['receipt_id']
    if data['submitted']:
        receipt_id = identifier(receipt_id, '原执号')
    elif receipt_id is not None:
        raise Problem(422, '未交报告不应带原执号')
    closes_at = iso_time(parse_time(data['closes_at'], '同片关闭时间'))
    if not isinstance(data['basis'], str) or not data['basis'].strip():
        raise Problem(422, '同片关闭依据无效')
    return dict(identity, version=1, kind=REPORT_KIND, method=data['method'], closes_at=closes_at,
                submitted=data['submitted'], receipt_id=receipt_id, basis=data['basis'])
