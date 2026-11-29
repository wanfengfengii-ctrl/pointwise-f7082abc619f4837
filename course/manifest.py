from dataclasses import dataclass

from course.assignments import allocate_photo_aliases, compile_assignments
from course.rubric import freeze_rubric
from project import Problem, fields, identifier, json_object, json_text, members, text


@dataclass(frozen=True)
class ReleaseManifest:
    release_id: str
    course_id: str
    title: str
    photos: tuple
    assignments: tuple

    def to_dict(self):
        return {'version': 1, 'release_id': self.release_id, 'course_id': self.course_id,
                'title': self.title, 'photos': list(self.photos),
                'assignments': [item.to_dict() for item in self.assignments]}

    def photo(self, photo_id):
        for photo in self.photos:
            if photo['photo_id'] == photo_id:
                return photo
        raise Problem(409, '发行中没有该原片')


def build_manifest(release_id, draft, revisions, rubrics, aliases, assignments):
    photos = tuple({'photo_id': revision.photo_id, 'revision': revision.revision,
                    'alias': aliases[revision.photo_id],
                    'questions': [question.to_dict() for question in rubrics[revision.photo_id]]}
                   for revision in revisions)
    return ReleaseManifest(release_id, draft.course_id, draft.title, photos, assignments)


def encode_manifest(manifest):
    return json_text(manifest.to_dict())


def decode_manifest(payload):
    data = fields(json_object(payload), 'version release_id course_id title photos assignments', '发行清单')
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
    return ReleaseManifest(release_id, course_id, title, tuple(photos), assignments)


def expected_items(manifest):
    return manifest.assignments
