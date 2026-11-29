import argparse
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

from catalog.intake import record_photo
from catalog.media import read_image_file
from catalog.preview import get_anonymous_preview
from catalog.revisions import RevisionStore
from course.assignments import allocate_photo_aliases, compile_assignments
from course.draft import DraftStore
from course.manifest import build_manifest, decode_manifest, encode_manifest
from course.packets import build_demo_packet, build_review_packet, encode_packet
from course.rubric import freeze_rubric
from course.sameframe import build_notice, encode_notice, guard_for, validate_same_frame
from project import Problem, database, fields, identifier, install, iso_time, json_object, json_text, members, utcnow


RELEASE_TABLE = '''CREATE TABLE IF NOT EXISTS releases (
    release_id TEXT PRIMARY KEY,
    manifest TEXT NOT NULL
)'''
PACKET_TABLE = '''CREATE TABLE IF NOT EXISTS release_packets (
    release_id TEXT NOT NULL REFERENCES releases(release_id),
    role TEXT NOT NULL,
    packet_id TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (release_id, role, packet_id)
)'''


class ReleaseStore:
    def __init__(self, path):
        self.path = path
        self.revisions = RevisionStore(path)
        self.drafts = DraftStore(path)
        install(path, RELEASE_TABLE, PACKET_TABLE)


def _freeze_photos(store, connection, entries):
    revisions = {}
    rubrics = {}
    for entry in members(entries, '课稿照片'):
        fields(entry, 'photo_id revision questions', '课稿照片')
        photo_id = identifier(entry['photo_id'], '原片号')
        revision = entry['revision']
        if type(revision) is not int or revision < 1 or photo_id in revisions:
            raise Problem(422, '课稿须为每张原片指定一份确切修订')
        try:
            revisions[photo_id] = store.revisions.get_revision(photo_id, revision, connection)
        except Problem as exc:
            if exc.status != 404:
                raise
            raise Problem(422, f'课稿指定的原片修订不存在：{photo_id}/{revision}') from exc
        rubrics[photo_id] = freeze_rubric(entry['questions'])
    return revisions, rubrics


def _checked_guards(guards, assignments):
    review_seats = {(assignment.participant, assignment.photo_id)
                    for assignment in assignments if assignment.role == 'review'}
    for guard in guards:
        if guard.key not in review_seats:
            raise Problem(422, '同片保护须对应同一学员同一原片的盲评事项')
    return tuple(guards)


def publish_course(store, course_id):
    identifier(course_id, '课稿号')
    with database(store.path, write=True) as connection:
        draft = store.drafts.get_draft(course_id, connection)
        revisions, rubrics = _freeze_photos(store, connection, draft.photos)
        aliases = allocate_photo_aliases(revisions)
        assignments = compile_assignments(draft.assignments, aliases)
        guards = _checked_guards(validate_same_frame(draft.guards), assignments)
        release_id = 'L-' + uuid4().hex
        manifest = build_manifest(release_id, draft, revisions.values(), rubrics, aliases, assignments, guards)
        groups = defaultdict(list)
        for assignment in assignments:
            groups[assignment.role, assignment.packet_id].append(assignment)
        connection.execute('INSERT INTO releases VALUES (?, ?)', (release_id, encode_manifest(manifest)))
        for (role, packet_id), group in groups.items():
            builder = build_review_packet if role == 'review' else build_demo_packet
            packet = builder(connection, manifest, group, revisions)
            connection.execute('INSERT INTO release_packets VALUES (?, ?, ?, ?)',
                               (release_id, role, packet_id, encode_packet(packet)))
        return manifest


def get_release(store, release_id):
    with database(store.path) as connection:
        row = connection.execute('SELECT manifest FROM releases WHERE release_id = ?', (release_id,)).fetchone()
        if row is None:
            raise Problem(404, '发行号不存在')
        return decode_manifest(row['manifest'])


def export_closure_notices(store, release_id, participant, photo_id, directory, now=None):
    """提前收卷：为已随发行装入的席面各发一份同片截止通知。

    通知只带本席事项、关闭方式与到期时刻，不含原片号，可离线装入盲评席和示范席。
    """
    manifest = get_release(store, release_id)
    guard = guard_for(manifest.guards, participant, photo_id)
    if guard is None:
        raise Problem(404, '该发行没有这条同片保护')
    if guard.method != 'early':
        raise Problem(409, '该保护的关闭方式不是提前收卷')
    moment = now if now is not None else utcnow()
    closes_at = iso_time(moment)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    artifacts = {}
    for role in ('review', 'demo'):
        try:
            notice = build_notice(manifest, guard, moment, role)
        except Problem:
            continue
        if role == 'review' and notice['seats']:
            seat = notice['seats'][0]
            label = f'{seat["packet_id"]}.{seat["item"]}'
        else:
            label = f'{participant}.{photo_id}'
        path = directory / f'{release_id}.{role}.{label}.closure.json'
        path.write_text(encode_notice(notice) + '\n', encoding='utf-8')
        artifacts[role] = path
    return {'release_id': release_id, 'participant': participant, 'photo_id': photo_id,
            'closes_at': closes_at, 'files': {role: str(path) for role, path in artifacts.items()}}


def export_release_materials(store, release_id, directory):
    manifest = get_release(store, release_id)
    with database(store.path) as connection:
        packets = connection.execute('''SELECT role, packet_id, body FROM release_packets
                                        WHERE release_id = ? ORDER BY role, packet_id''', (release_id,)).fetchall()
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    artifacts = {'manifest': directory / f'{release_id}.manifest.json'}
    artifacts['manifest'].write_text(encode_manifest(manifest) + '\n', encoding='utf-8')
    for row in packets:
        key = f'{row["role"]}.{row["packet_id"]}'
        artifacts[key] = directory / f'{release_id}.{key}.json'
        artifacts[key].write_text(row['body'] + '\n', encoding='utf-8')
    return artifacts


def prepare_sample(store, filename):
    source = Path(filename)
    sample = fields(json_object(source.read_bytes()), 'images draft', '样例材料')
    recorded = {}
    for entry in members(sample['images'], '样例图面'):
        fields(entry, 'photo_id image notes', '样例图面')
        result = record_photo(store.revisions, entry['photo_id'],
                              read_image_file(source.parent / entry['image']), entry['notes'])
        recorded[result['photo_id']] = result['revision']
    raw_draft = sample['draft']
    photos = [dict(photo, revision=recorded[photo['photo_id']]) for photo in raw_draft['photos']]
    draft = store.drafts.save_draft(dict(raw_draft, photos=photos))
    return publish_course(store, draft.course_id)


def main(argv=None):
    parser = argparse.ArgumentParser(description='摄影课堂备课与正式发行')
    parser.add_argument('--db', required=True)
    commands = parser.add_subparsers(dest='command', required=True)
    record = commands.add_parser('record-photo')
    record.add_argument('photo_id')
    record.add_argument('image', type=Path)
    record.add_argument('notes')
    preview = commands.add_parser('preview')
    preview.add_argument('photo_id')
    preview.add_argument('revision', type=int)
    draft = commands.add_parser('save-draft')
    draft.add_argument('file', type=Path)
    publish = commands.add_parser('release-course')
    publish.add_argument('course_id')
    close = commands.add_parser('close-guard')
    close.add_argument('release_id')
    close.add_argument('participant')
    close.add_argument('photo_id')
    close.add_argument('directory', type=Path)
    export = commands.add_parser('export')
    export.add_argument('release_id')
    export.add_argument('directory', type=Path)
    sample = commands.add_parser('prepare-sample')
    sample.add_argument('file', type=Path)
    sample.add_argument('directory', type=Path)
    args = parser.parse_args(argv)
    try:
        store = ReleaseStore(args.db)
        if args.command == 'record-photo':
            result = record_photo(store.revisions, args.photo_id, read_image_file(args.image), args.notes)
        elif args.command == 'preview':
            result = get_anonymous_preview(store.revisions, args.photo_id, args.revision).to_dict()
        elif args.command == 'save-draft':
            result = store.drafts.save_draft(args.file.read_bytes()).to_dict()
        elif args.command == 'release-course':
            result = publish_course(store, args.course_id).to_dict()
        elif args.command == 'close-guard':
            result = export_closure_notices(store, args.release_id, args.participant, args.photo_id,
                                            args.directory)
        else:
            release_id = (prepare_sample(store, args.file).release_id
                          if args.command == 'prepare-sample' else args.release_id)
            paths = export_release_materials(store, release_id, args.directory)
            result = {'release_id': release_id, 'files': {key: str(value) for key, value in paths.items()}}
        print(json_text(result))
    except (Problem, OSError) as exc:
        parser.exit(1, f'{exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
