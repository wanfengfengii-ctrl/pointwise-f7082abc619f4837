from catalog.intake import record_photo
from course.release import publish_course
from demo.admission import import_demo_packet
from project import Problem
from tests.fixtures import NOTES_07, NOTES_08, ClassroomCase, api, form, request


class DemoTests(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.room.load()

    def test_show_frozen_revision(self):
        room = self.room
        record_photo(room.office.revisions, '08', self.image('08'), '新版只留侧窗，说明另写。')
        with room.demo_page() as base:
            code, choices = request(base, room.demo_url())
            self.assertEqual(code, 200)
            self.assertNotIn(NOTES_08, choices.decode())
            self.assertNotIn(NOTES_07, choices.decode())
            code, shown = form(base, room.demo_url(), [('item', '08'), ('operation', 'show-it')])
            self.assertEqual(code, 200)
            self.assertIn(NOTES_08, shown.decode())
            self.assertNotIn('说明另写', shown.decode())
            code, stored = api(base, '/presentation/show-it')
            self.assertEqual(code, 200)
            self.assertEqual((stored['revision'], stored['notes']), (1, NOTES_08))
            self.assertEqual(request(base, '/presentation/show-it/image'), (200, self.image('08')))

    def test_revision_isolation_and_replay_after_reopen(self):
        room = self.room
        draft = room.office.drafts.get_draft(room.manifest.course_id).to_dict()
        revised = record_photo(room.office.revisions, '08', self.image('07'), '新版 08 只使用窗框线条。')
        draft['photos'][1]['revision'] = revised['revision']
        room.office.drafts.save_draft(draft)
        new = publish_course(room.office, draft['course_id']).release_id
        room.load(room.export(new))
        room.reopen()
        with self.assertRaises(Problem) as error:
            import_demo_packet(room.demo, room.paths['review.blind-lin'].read_bytes())
        self.assertEqual(error.exception.status, 409)
        first_status, original = room.conduct_demo()
        self.assertEqual(first_status, 200)
        self.assertEqual((original['revision'], original['notes']), (1, NOTES_08))
        status, newer = room.conduct_demo(operation='new-08', release_id=new)
        self.assertEqual(status, 200)
        self.assertEqual((newer['revision'], newer['notes']), (2, '新版 08 只使用窗框线条。'))
        self.assertEqual(import_demo_packet(room.demo, room.paths['demo.show-lin'].read_bytes())['status'], 'duplicate')
        room.reopen()
        self.assertEqual(room.conduct_demo(), (200, original))
        self.assertEqual(room.conduct_demo(release_id=new)[0], 409)
        self.assertEqual(self.count(room.demo, 'demo_receipts'), 2)

    def test_reject_unlisted_photo(self):
        room = self.room
        draft = room.office.drafts.get_draft(room.manifest.course_id).to_dict()
        draft['assignments'].append({'role': 'demo', 'packet_id': 'another-demo',
                                     'participant': 'guest', 'photo_id': '07'})
        room.office.drafts.save_draft(draft)
        release_id = publish_course(room.office, draft['course_id']).release_id
        room.load(room.export(release_id))
        with room.demo_page() as base:
            active = room.demo_url(release_id)
            status, refused = form(base, active, [('item', '07'), ('operation', 'wrong-scope')])
            self.assertEqual(status, 409)
            self.assertNotIn(NOTES_07, refused.decode())
            self.assertNotIn(NOTES_08, refused.decode())
            self.assertEqual(self.count(room.demo, 'demo_receipts'), 0)
            self.assertEqual(api(base, active, {'item': '08', 'operation': 'right-scope'})[0], 200)
            other = room.demo_url(release_id, 'another-demo')
            self.assertEqual(api(base, other, {'item': '07', 'operation': 'right-scope'})[0], 409)
            self.assertEqual(self.count(room.demo, 'demo_receipts'), 1)
            self.assertEqual(api(base, other, {'item': '07', 'operation': 'separate'})[0], 200)
