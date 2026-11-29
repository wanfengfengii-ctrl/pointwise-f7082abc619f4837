from dataclasses import dataclass

from course.assignments import allocate_photo_aliases, compile_assignments
from course.rubric import freeze_rubric
from course.sameframe import validate_same_frame
from project import Problem, fields, fields_optional, identifier, json_object, json_text, members, text


@dataclass(frozen=True)
class ReleaseManifest:
    release_id: str
    course_id: str
    title: str
    photos: tuple
    assignments: tuple
    guards: tuple = ()

    def to_dict(self):
        body = {'version': 1, 'release_id': self.release_id, 'course_id': self.course_id,
                'title': self.title, 'photos': list(self.photos),
                'assignments': [item.to_dict() for item in self.assignments]}
        if self.guards:
            body['guards'] = [guard.to_dict() for guard in self.guards]
        return body

    def photo(self, photo_id):
        for photo in self.photos:
            if photo['photo_id'] == photo_id:
                return photo
        raise Problem(409, '发行中没有该原片')


def build_manifest(release_id, draft, revisions, rubrics, aliases, assignments, guards=()):
    photos = tuple({'photo_id': revision.photo_id, 'revision': revision.revision,
                    'alias': aliases[revision.photo_id],
                    'questions': [question.to_dict() for question in rubrics[revision.photo_id]]}
                   for revision in revisions)
    return ReleaseManifest(release_id, draft.course_id, draft.title, photos, assignments, tuple(guards))


def encode_manifest(manifest):
    return json_text(manifest.to_dict())


def decode_manifest(payload):
    data = fields_optional(json_object(payload),
                           'version release_id course_id title photos assignments', 'guards', '发行清单')
    if type(data['version']) is not int or data['version'] != 1:
        raise Problem(422, '不支持该发行清单版本')
    release_id = identifier(data['release_id'], '发行号')
    course_id = identifier(data['course_id'], '课稿号')
    title = text(data['title'], '课名', 160)
    photos = []
    for entry in members(data['photos'], '发行照片'):
        fields(entry, 'photo_id revision alias questions', '发行照片')
        if type(entry['revision']) is not int or entry['revision'] < 1:
            raise Problem(422, '修订号无效')
        questions = freeze_rubric(entry['questions'])
        photos.append(dict(entry, questions=[question.to_dict() for question in questions]))
    aliases = allocate_photo_aliases(photo['photo_id'] for photo in photos)
    if any(photo['alias'] != aliases[photo['photo_id']] for photo in photos):
        raise Problem(422, '发行匿名映射无效')
    entries = members(data['assignments'], '发行事项')
    for entry in entries:
        fields(entry, 'role packet_id participant photo_id item', '发行事项')
    assignments = compile_assignments([{k: v for k, v in row.items() if k != 'item'} for row in entries], aliases)
    if any(entry != item.to_dict() for entry, item in zip(entries, assignments)):
        raise Problem(422, '发行事项与匿名映射不符')
    guards = validate_same_frame(data.get('guards', []))
    review_seats = {(assignment.participant, assignment.photo_id)
                    for assignment in assignments if assignment.role == 'review'}
    for guard in guards:
        if guard.key not in review_seats:
            raise Problem(422, '同片保护须对应同一学员同一原片的盲评事项')
    return ReleaseManifest(release_id, course_id, title, tuple(photos), assignments, guards)


def expected_items(manifest):
    return manifest.assignments


def guarded_assignment(manifest, participant, photo_id):
    for assignment in manifest.assignments:
        if (assignment.participant, assignment.photo_id) == (participant, photo_id) and assignment.role == 'review':
            return assignment
    return None
