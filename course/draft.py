from dataclasses import asdict, dataclass, field

from project import Problem, database, fields_optional, identifier, install, json_object, json_text, text


DRAFT_TABLE = '''CREATE TABLE IF NOT EXISTS drafts (
    course_id TEXT PRIMARY KEY,
    body TEXT NOT NULL
)'''


@dataclass(frozen=True)
class CourseDraft:
    course_id: str
    title: str
    photos: list
    assignments: list
    guards: list = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


class DraftStore:
    def __init__(self, path):
        self.path = path
        install(path, DRAFT_TABLE)

    def save_draft(self, payload):
        draft = payload.to_dict() if isinstance(payload, CourseDraft) else json_object(payload)
        fields_optional(draft, 'course_id title photos assignments', 'guards', '课稿')
        identifier(draft['course_id'], '课稿号')
        text(draft['title'], '课名', 160)
        for key in ('photos', 'assignments'):
            if not isinstance(draft[key], list):
                raise Problem(422, '课稿照片及分席安排须为列表')
        if 'guards' not in draft:
            draft = dict(draft, guards=[])
        if not isinstance(draft['guards'], list):
            raise Problem(422, '同片保护须为列表')
        try:
            body = json_text(draft)
        except (ValueError, TypeError) as exc:
            raise Problem(422, '课稿包含无法保存的字段') from exc
        with database(self.path, write=True) as connection:
            connection.execute('''INSERT INTO drafts VALUES (?, ?)
                                  ON CONFLICT(course_id) DO UPDATE SET body = excluded.body''',
                               (draft['course_id'], body))
        return CourseDraft(**json_object(body))

    def get_draft(self, course_id, connection=None):
        if connection is None:
            with database(self.path) as reader:
                return self.get_draft(course_id, reader)
        row = connection.execute('SELECT body FROM drafts WHERE course_id = ?', (course_id,)).fetchone()
        if row is None:
            raise Problem(404, '课稿不存在')
        return CourseDraft(**json_object(row['body']))
