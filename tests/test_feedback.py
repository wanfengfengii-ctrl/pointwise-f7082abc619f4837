from catalog.intake import record_photo
from course.release import publish_course
from tests.fixtures import EXPECTED_RESULTS, NOTES_08, ClassroomCase, api, request


class FeedbackTests(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.room.load()

    def test_report_missing_demo(self):
        room = self.room
        status, review = room.conduct_review()
        self.assertEqual(status, 200)
        with room.feedback_page() as base:
            path = room.class_url()
            self.assertEqual(api(base, path + '/receipts', review)[0], 200)
            status, refused = api(base, path + '/issue', method='POST')
            self.assertEqual(status, 409)
            self.assertEqual(refused['missing'], [{'role': 'demo', 'packet_id': 'show-lin', 'participant': 'lin',
                                                   'photo_id': '08', 'item': '08'}])
            self.assertNotIn('booklet_id', refused)
        self.assertEqual(self.count(room.feedback, 'booklets'), 0)

    def test_partial_demo_coverage(self):
        room = self.room
        draft = room.office.drafts.get_draft(room.manifest.course_id).to_dict()
        draft['assignments'].append({'role': 'demo', 'packet_id': 'show-guest',
                                     'participant': 'guest', 'photo_id': '08'})
        room.office.drafts.save_draft(draft)
        release_id = publish_course(room.office, draft['course_id']).release_id
        room.load(room.export(release_id))
        with room.review_page() as base:
            status, review = api(base, room.review_url(release_id), {'operation': 'other-review',
                                                                   'answers': [('brightness', 'B1'), ('composition', 'C2')]})
        self.assertEqual(status, 200)
        status, demo = room.conduct_demo(release_id=release_id)
        self.assertEqual(status, 200)
        with room.feedback_page() as base:
            path = room.class_url(release_id)
            self.assertEqual(api(base, path + '/receipts', review)[0], 200)
            status, partial = api(base, path + '/receipts', demo)
            self.assertEqual(status, 200)
            self.assertEqual((partial['received'], partial['complete']), (2, False))
            self.assertEqual([(item['packet_id'], item['item']) for item in partial['missing']], [('show-guest', '08')])
            self.assertEqual(api(base, path + '/issue', method='POST')[0], 409)
            self.assertEqual(self.count(room.feedback, 'booklets'), 0)
            status, other = room.conduct_demo(release_id=release_id, operation='guest-08', packet='show-guest')
            self.assertEqual(status, 200)
            self.assertEqual(api(base, path + '/receipts', other)[0], 200)
            status, booklet = api(base, path + '/issue', method='POST')
            self.assertEqual(status, 200)
            self.assertEqual([row['source']['packet_id'] for row in booklet['photos'][1]['demonstrations']],
                             ['show-lin', 'show-guest'])

    def test_booklet_round_trip(self):
        room = self.room
        status, review = room.conduct_review()
        self.assertEqual(status, 200)
        status, demo = room.conduct_demo()
        self.assertEqual(status, 200)
        path = room.class_url()
        with room.feedback_page() as base:
            self.assertEqual(api(base, path + '/receipts', demo)[0], 200)
            self.assertEqual(api(base, path + '/receipts', review)[0], 200)
            status, duplicate = api(base, path + '/receipts', demo)
            self.assertEqual((status, duplicate['status'], duplicate['received']), (200, 'duplicate', 2))
            self.assertEqual(api(base, path + '/receipts', dict(demo, notes='同号异文'))[0], 409)
            self.assertEqual(api(base, path + '/receipts', dict(review, course_id='another-course'))[0], 409)
            self.assertEqual(api(base, path + '/receipts', dict(demo, release_id='other-release'))[0], 409)
            self.assertEqual(api(base, path + '/receipts', dict(demo, receipt_id='different-id'))[0], 409)
            self.assertEqual(self.count(room.feedback, 'received_receipts'), 2)
            status, booklet = api(base, path + '/issue', method='POST')
            self.assertEqual(status, 200)
            self.assertEqual([photo['photo_id'] for photo in booklet['photos']], ['07', '08'])
            blind, = booklet['photos'][0]['reviews']
            shown, = booklet['photos'][1]['demonstrations']
            self.assertEqual([{key: row[key] for key in ('question', 'answer', 'correct')} for row in blind['results']],
                             EXPECTED_RESULTS)
            self.assertEqual((blind['source']['item'], blind['source']['revision'], blind['source']['receipt_id']),
                             ('A01', 1, review['receipt_id']))
            self.assertEqual((shown['notes'], shown['source']['revision'], shown['source']['receipt_id']),
                             (NOTES_08, 1, demo['receipt_id']))
        draft = room.office.drafts.get_draft(room.manifest.course_id).to_dict()
        record_photo(room.office.revisions, '08', self.image('08'), '第二次课改用窗面高光。')
        draft['photos'][1]['revision'] = 2
        draft['title'] = '第二次课'
        room.office.drafts.save_draft(draft)
        other = publish_course(room.office, draft['course_id']).release_id
        room.load(room.export(other))
        room.reopen()
        lookup = '/booklets/' + booklet['booklet_id']
        with room.feedback_page() as base:
            self.assertEqual(api(base, lookup), (200, booklet))
            self.assertEqual(api(base, path + '/issue', method='POST'), (200, booklet))
            self.assertEqual(api(base, room.class_url(other) + '/receipts', demo)[0], 409)
            self.assertEqual(api(base, '/booklets/unknown')[0], 404)
            status, page = request(base, lookup)
            self.assertEqual(status, 200)
            self.assertIn(NOTES_08, page.decode())
            self.assertNotIn('第二次课', page.decode())
        self.assertEqual(self.count(room.feedback, 'booklets'), 1)
