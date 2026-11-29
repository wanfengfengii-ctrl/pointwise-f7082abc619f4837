import json

from catalog.intake import record_photo
from catalog.media import decode_image
from catalog.preview import get_anonymous_preview
from course.release import ReleaseStore, get_release, publish_course
from project import Problem
from tests.fixtures import ClassroomCase, NOTES_07, NOTES_08


class CourseTests(ClassroomCase):
    def test_publish_separate_views(self):
        review = json.loads(self.room.paths['review.blind-lin'].read_bytes())
        demo = json.loads(self.room.paths['demo.show-lin'].read_bytes())
        manifest = get_release(self.room.office, self.room.release_id)
        review_item, = review['items']
        demo_item, = demo['items']
        self.assertEqual(set(review_item), {'item', 'participant', 'image', 'questions'})
        self.assertEqual(review_item['item'], 'A01')
        self.assertEqual(decode_image(review_item['image']).content, self.image('07'))
        self.assertEqual(review_item['questions'][0]['accepted'], ['B10'])
        exported = self.room.paths['review.blind-lin'].read_text(encoding='utf-8')
        self.assertNotIn(NOTES_07, exported)
        self.assertNotIn(NOTES_08, exported)
        self.assertNotIn('photo_id', exported)
        self.assertEqual((demo_item['item'], demo_item['revision'], demo_item['notes']), ('08', 1, NOTES_08))
        self.assertEqual(decode_image(demo_item['image']).content, self.image('08'))
        self.assertEqual([(photo['photo_id'], photo['alias']) for photo in manifest.photos],
                         [('07', 'A01'), ('08', 'A02')])

    def test_photo_intake(self):
        revisions = self.room.office.revisions
        before = self.count(self.room.office, 'images')
        for image, notes in ((b'', '有效说明'), (self.image('07'), ''), (self.image('07')[:-9], '有效说明')):
            with self.subTest(image_size=len(image), notes=notes), self.assertRaises(Problem) as error:
                record_photo(revisions, '07', image, notes)
            self.assertEqual(error.exception.status, 422)
        self.assertEqual(self.count(self.room.office, 'images'), before)
        self.assertEqual(self.count(self.room.office, 'photo_revisions'), 2)
        result = record_photo(revisions, '07', self.image('08'), '教师新录入的图面')
        self.assertEqual(result['revision'], 2)
        self.assertEqual(set(result['preview']), {'media_type', 'base64'})
        self.assertEqual(decode_image(result['preview']).content, self.image('08'))
        old = get_anonymous_preview(revisions, '07', 1)
        self.assertEqual(old.image.content, self.image('07'))
        self.assertEqual(revisions.get_revision('07', 1).notes, NOTES_07)
        self.assertEqual(revisions.latest_revision('07').revision, 2)

    def test_pinned_revision(self):
        office = self.room.office
        record_photo(office.revisions, '08', self.image('08'), '再录说明：窗帘半开。')
        manifest = publish_course(office, self.room.manifest.course_id)
        new_paths = self.room.export(manifest.release_id)
        demo = json.loads(new_paths['demo.show-lin'].read_bytes())
        self.assertEqual(manifest.photo('08')['revision'], 1)
        self.assertEqual((demo['items'][0]['revision'], demo['items'][0]['notes']), (1, NOTES_08))

    def test_repeat_setup(self):
        office = self.room.office
        course_id = self.room.manifest.course_id
        draft = office.drafts.get_draft(course_id).to_dict()
        draft['title'] = '教师手改课稿，重开后保留'
        office.drafts.save_draft(draft)
        record_photo(office.revisions, '07', self.image('07'), '教师补记桥下反光。')
        for _ in range(2):
            office = ReleaseStore(office.path)
        self.assertEqual(office.drafts.get_draft(course_id).to_dict(), draft)
        self.assertEqual(office.revisions.latest_revision('07').revision, 2)
        self.assertEqual(office.revisions.get_revision('07', 1).notes, NOTES_07)
        self.assertEqual(self.count(office, 'drafts'), 1)
        self.assertEqual(self.count(office, 'photo_revisions'), 3)
        self.assertEqual(self.count(office, 'releases'), 1)
        self.assertEqual(self.count(office, 'release_packets'), 2)

    def test_reject_empty_rubric(self):
        office = self.room.office
        course_id = self.room.manifest.course_id
        good_draft = office.drafts.get_draft(course_id).to_dict()
        previous = {key: path.read_bytes() for key, path in self.room.paths.items()}
        cases = [('empty', []), ('unknown', ['B100']), ('missing-revision', 500), ('duplicate-code', 'B1')]
        for name, value in cases:
            with self.subTest(name=name):
                draft = json.loads(json.dumps(good_draft))
                question = draft['photos'][0]['questions'][0]
                if name == 'missing-revision':
                    draft['photos'][0]['revision'] = value
                elif name == 'duplicate-code':
                    question['options'][1]['code'] = value
                else:
                    question['accepted'] = value
                office.drafts.save_draft(draft)
                with self.assertRaises(Problem) as error:
                    publish_course(office, course_id)
                self.assertEqual(error.exception.status, 422)
                self.assertEqual(self.count(office, 'releases'), 1)
                self.assertEqual(self.count(office, 'release_packets'), 2)
        exported = self.room.export(self.room.release_id)
        self.assertEqual({key: path.read_bytes() for key, path in exported.items()}, previous)
