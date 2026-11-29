from dataclasses import dataclass

from project import Problem, fields, identifier, members


@dataclass(frozen=True)
class SeatAssignment:
    role: str
    packet_id: str
    participant: str
    photo_id: str
    item: str

    @property
    def key(self):
        return self.role, self.packet_id, self.item

    def to_dict(self):
        return {'role': self.role, 'packet_id': self.packet_id, 'participant': self.participant,
                'photo_id': self.photo_id, 'item': self.item}


def allocate_photo_aliases(photo_ids):
    aliases = {}
    for index, photo_id in enumerate(photo_ids, start=1):
        identifier(photo_id, '原片号')
        if photo_id in aliases:
            raise Problem(422, '同一课稿只能选原片的一份修订')
        aliases[photo_id] = f'A{index:02d}'
    return aliases


def compile_assignments(entries, aliases):
    result = []
    keys = set()
    for entry in members(entries, '分席安排'):
        fields(entry, 'role packet_id participant photo_id', '分席安排')
        role, packet_id, participant, photo_id = (
            identifier(entry[key], key) for key in ('role', 'packet_id', 'participant', 'photo_id'))
        if role not in ('review', 'demo') or photo_id not in aliases:
            raise Problem(422, '分席安排引用无效角色或课外照片')
        item = aliases[photo_id] if role == 'review' else photo_id
        assignment = SeatAssignment(role, packet_id, participant, photo_id, item)
        if assignment.key in keys:
            raise Problem(422, '同一席单的办理项重复')
        keys.add(assignment.key)
        result.append(assignment)
    if {assignment.role for assignment in result} != {'review', 'demo'}:
        raise Problem(422, '课程须列盲评及示范事项')
    return tuple(result)
