from dataclasses import dataclass

from project import Problem, database, install
from catalog.media import IMAGE_TABLE


REVISION_TABLE = '''CREATE TABLE IF NOT EXISTS photo_revisions (
    photo_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    image_digest TEXT NOT NULL REFERENCES images(digest),
    notes TEXT NOT NULL,
    PRIMARY KEY (photo_id, revision)
)'''


@dataclass(frozen=True)
class PhotoRevision:
    photo_id: str
    revision: int
    image_digest: str
    notes: str


class RevisionStore:
    def __init__(self, path):
        self.path = path
        install(path, IMAGE_TABLE, REVISION_TABLE)

    def append_revision(self, connection, photo_id, image_digest, notes):
        previous = connection.execute(
            'SELECT MAX(revision) FROM photo_revisions WHERE photo_id = ?', (photo_id,)).fetchone()[0]
        revision = (previous or 0) + 1
        connection.execute('INSERT INTO photo_revisions VALUES (?, ?, ?, ?)',
                           (photo_id, revision, image_digest, notes))
        return PhotoRevision(photo_id, revision, image_digest, notes)

    def get_revision(self, photo_id, revision, connection=None):
        if connection is None:
            with database(self.path) as reader:
                return self.get_revision(photo_id, revision, reader)
        row = connection.execute('SELECT * FROM photo_revisions WHERE photo_id = ? AND revision = ?',
                                 (photo_id, revision)).fetchone()
        if row is None:
            raise Problem(404, '原片修订不存在')
        return PhotoRevision(**dict(row))

    def latest_revision(self, photo_id):
        with database(self.path) as connection:
            row = connection.execute('''SELECT * FROM photo_revisions WHERE photo_id = ?
                                        ORDER BY revision DESC LIMIT 1''', (photo_id,)).fetchone()
        if row is None:
            raise Problem(404, '原片不存在')
        return PhotoRevision(**dict(row))
