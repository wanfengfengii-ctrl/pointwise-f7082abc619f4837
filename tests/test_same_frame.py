import json
from datetime import timedelta

from course.release import export_closure_notices, get_release, publish_course
from course.sameframe import iso_time, utcnow
from project import Problem
from tests.fixtures import EXPECTED_RESULTS, NOTES_07, NOTES_08, ClassroomCase, api, form, request


GUARD_EARLY = {'participant': 'lin', 'photo_id': '07', 'method': 'early', 'closes_at': None}


class SameFrameTests(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.room.prepare_same_frame([GUARD_EARLY])

    # --发行时按单人单片启用保护，材料匿名 -------------------------------------
    def test_release_guard_is_anonymous(self):
        room = self.room
        manifest = get_release(room.office, room.release_id)
        self.assertEqual([guard.to_dict() for guard in manifest.guards], [GUARD_EARLY])
        review_file = room.paths['review.blind-lin'].read_text(encoding='utf-8')
        self.assertNotIn('photo_id', review_file)
        self.assertNotIn(NOTES_07, review_file)
        self.assertNotIn('/07/', json.dumps(json.loads(review_file)))
        review_packet = json.loads(review_file)
        self.assertEqual(set(review_packet['items'][0]), {'item', 'participant', 'image', 'questions', 'guard'})
        self.assertNotIn('07', review_packet['items'][0]['guard'])
        self.assertEqual(set(room.paths['review.blind-lin'].read_text()), set(review_file))

    def test_guard_must_match_review_seat(self):
        room = self.room
        draft = room.office.drafts.get_draft(room.manifest.course_id).to_dict()
        draft['guards'] = [{'participant': 'lin', 'photo_id': '08', 'method': 'early', 'closes_at': None}]
        room.office.drafts.save_draft(draft)
        with self.assertRaises(Problem) as error:
            publish_course(room.office, draft['course_id'])
        self.assertEqual(error.exception.status, 422)

    def test_deadline_guard_requires_time(self):
        room = self.room
        draft = room.office.drafts.get_draft(room.manifest.course_id).to_dict()
        draft['guards'] = [{'participant': 'lin', 'photo_id': '07', 'method': 'deadline', 'closes_at': None}]
        room.office.drafts.save_draft(draft)
        with self.assertRaises(Problem) as error:
            publish_course(room.office, draft['course_id'])
        self.assertEqual(error.exception.status, 422)

    def test_other_seat_unaffected(self):
        room = self.room
        with room.demo_page() as base:
            status, choices = api(base, room.demo_url())
            self.assertEqual(status, 200)
            items = {entry['item']: entry['status'] for entry in choices['items']}
            self.assertEqual(items, {'07': 'pending', '08': 'ready'})
            self.assertNotIn(NOTES_07, json.dumps(choices))
            status, shown = api(base, room.demo_url(), {'item': '08', 'operation': 'show-08'})
            self.assertEqual(status, 200)
            self.assertEqual(shown['notes'], NOTES_08)

    def test_open_seat_shows_pending_and_blocks_notes(self):
        room = self.room
        with room.demo_page() as base:
            status, refused = api(base, room.demo_url(), {'item': '07', 'operation': 'leak'})
            self.assertEqual(status, 409)
            self.assertNotIn('notes', refused)
        with room.review_page() as base:
            status, blind = api(base, room.review_url())
            self.assertEqual((status, blind['status']), (200, 'open'))
            self.assertIn('可交', request(base, room.review_url())[1].decode())

    # --先交 07，再关闭，示范先到讲评台 -> 待核 --------------------------------
    def test_reveal_without_answer_is_pending(self):
        room = self.room
        status, review = room.conduct_review()
        self.assertEqual(status, 200)
        room.close_same_frame()
        with room.demo_page() as base:
            status, choices = api(base, room.demo_url())
            items = {entry['item']: entry['status'] for entry in choices['items']}
            self.assertEqual(items, {'07': 'ready', '08': 'ready'})
            self.assertNotIn(NOTES_07, json.dumps(choices))
            status, demo = api(base, room.demo_url(), {'item': '07', 'operation': 'show-07'})
            self.assertEqual(status, 200)
            self.assertEqual(demo['notes'], NOTES_07)
            self.assertIn('提前收卷', demo['basis'])
            status, demo08 = api(base, room.demo_url(), {'item': '08', 'operation': 'show-08'})
            self.assertEqual(status, 200)
        path = room.class_url()
        with room.feedback_page() as base:
            self.assertEqual(api(base, path + '/receipts', demo)[0], 200)
            status, pending = api(base, path + '/receipts', demo08)
            self.assertEqual(status, 200)
            self.assertEqual([row['item'] for row in pending['pending']], ['A01'])
            self.assertTrue(pending['pending'])
            self.assertEqual(api(base, path + '/issue', method='POST')[0], 409)
            status, done = api(base, path + '/receipts', review)
            self.assertEqual(status, 200)
            self.assertTrue(done['complete'])
            self.assertEqual(done['pending'], [])
            status, booklet = api(base, path + '/issue', method='POST')
            self.assertEqual(status, 200)
        fresh, = booklet['photos'][0]['reviews']
        self.assertEqual([{key: row[key] for key in ('question', 'answer', 'correct')} for row in fresh['results']],
                         EXPECTED_RESULTS)
        shown, = booklet['photos'][0]['demonstrations']
        self.assertEqual((shown['notes'], shown['source']['item']), (NOTES_07, '07'))
        self.assertEqual(booklet['photos'][0]['closed'], [])

    def test_duplicate_receipt_counts_once(self):
        room = self.room
        status, review = room.conduct_review()
        room.close_same_frame()
        status, demo = room.conduct_demo(item='07', operation='demo-07')
        self.assertEqual((status, demo['notes']), (200, NOTES_07))
        path = room.class_url()
        with room.feedback_page() as base:
            self.assertEqual(api(base, path + '/receipts', review)[0], 200)
            self.assertEqual(api(base, path + '/receipts', demo)[0], 200)
            status, again = api(base, path + '/receipts', review)
            self.assertEqual((status, again['status'], again['received']), (200, 'duplicate', 2))

    # --未提交即关闭，旧页首交 -> 409 且无原执；闭卷未交可签册 --------------------
    def test_late_first_submission_rejected_then_closed_unsubmitted(self):
        room = self.room
        with room.review_page() as base:
            status, page = request(base, room.review_url())
            self.assertEqual(status, 200)
            operation = 'old-page-first-submit'
            answers = [('answer.brightness', 'B1'), ('answer.composition', 'C2')]
        room.close_same_frame()
        with room.review_page() as base:
            status, body = form(base, room.review_url(), [('operation', operation)] + answers)
            self.assertEqual(status, 409)
            status, again = api(base, room.review_url(), {'operation': operation,
                                                          'answers': [['brightness', 'B1'],
                                                                      ['composition', 'C2']]})
            self.assertEqual(status, 409)
            status, blind = api(base, room.review_url())
            self.assertEqual((status, blind['status']), (200, 'closed'))
            self.assertIsNone(blind['receipt'])
            self.assertIn('已关闭', request(base, room.review_url())[1].decode())
        self.assertEqual(self.count(room.review, 'review_receipts'), 0)
        with room.review_page() as base:
            status, report = api(base, f'/closure-report/{room.release_id}/blind-lin/A01')
            self.assertEqual(status, 200)
            self.assertEqual((report['submitted'], report['receipt_id']), (False, None))
            self.assertIn('提前收卷', report['basis'])
        with room.demo_page() as base:
            demos = {}
            for item, operation in (('07', 'reveal'), ('08', 'reveal-08')):
                status, demo = api(base, room.demo_url(), {'item': item, 'operation': operation})
                self.assertEqual(status, 200)
                demos[item] = demo
        path = room.class_url()
        with room.feedback_page() as base:
            status, closed = api(base, path + '/receipts', report)
            self.assertEqual(status, 200)
            self.assertEqual([row['item'] for row in closed['closed_unsubmitted']], ['A01'])
            self.assertEqual([row['item'] for row in closed['missing']], ['07', '08'])
            self.assertEqual(api(base, path + '/issue', method='POST')[0], 409)
            for item in ('07', '08'):
                self.assertEqual(api(base, path + '/receipts', demos[item])[0], 200)
            status, booklet = api(base, path + '/issue', method='POST')
            self.assertEqual(status, 200)
        cl, = booklet['photos'][0]['closed']
        self.assertEqual((cl['item'], cl['status']), ('A01', '闭卷未交'))
        self.assertEqual(booklet['photos'][0]['reviews'], [])

    def test_reopen_recovers_by_original_number(self):
        room = self.room
        status, review = room.conduct_review()
        room.close_same_frame()
        with room.demo_page() as base:
            status, demo = api(base, room.demo_url(), {'item': '07', 'operation': 'show-07'})
        room.reopen()
        with room.review_page() as base:
            self.assertEqual(api(base, '/review-receipts/review-07'), (200, review))
            status, report = api(base, f'/closure-report/{room.release_id}/blind-lin/A01')
            self.assertEqual((status, report['submitted']), (200, True))
            self.assertEqual(report['receipt_id'], review['receipt_id'])
        with room.demo_page() as base:
            self.assertEqual(api(base, '/presentation/show-07'), (200, demo))

    def test_replay_same_params_but_changed_params_conflict(self):
        room = self.room
        status, review = room.conduct_review()
        room.close_same_frame()
        with room.review_page() as base:
            replay = api(base, room.review_url(), {'operation': 'review-07',
                                                   'answers': [['composition', 'C2'], ['brightness', 'B1']]})
            self.assertEqual(replay, (200, review))
            changed = api(base, room.review_url(), {'operation': 'review-07',
                                                    'answers': [['brightness', 'B10'], ['composition', 'C2']]})
            self.assertEqual(changed[0], 409)

    def test_report_scope_and_notice_rejected_at_desk(self):
        room = self.room
        room.close_same_frame()
        with room.review_page() as base:
            status, report = api(base, f'/closure-report/{room.release_id}/blind-lin/A01')
        with room.demo_page() as base:
            status, demo = api(base, room.demo_url(), {'item': '07', 'operation': 'show-07'})
        path = room.class_url()
        notice = json.loads((room.directory / 'closed' /
                             f'{room.release_id}.review.blind-lin.A01.closure.json').read_bytes())
        with room.feedback_page() as base:
            self.assertEqual(api(base, path + '/receipts', notice)[0], 409)
            self.assertEqual(api(base, path + '/receipts', dict(report, item='A02'))[0], 409)
            self.assertEqual(api(base, path + '/receipts', dict(report, participant='other'))[0], 409)
            self.assertEqual(api(base, path + '/receipts', dict(report, method='deadline'))[0], 409)
            self.assertEqual(api(base, path + '/receipts', dict(report, submitted=True))[0], 422)
            self.assertEqual(api(base, path + '/receipts', report)[0], 200)
            self.assertEqual(api(base, path + '/receipts', dict(report, submitted=True,
                                                                receipt_id='R-x'))[0], 409)

    def test_report_contradicting_receipt_rejected(self):
        room = self.room
        status, review = room.conduct_review()
        room.close_same_frame()
        with room.review_page() as base:
            status, report = api(base, f'/closure-report/{room.release_id}/blind-lin/A01')
        self.assertTrue(report['submitted'])
        forged = dict(report, submitted=False, receipt_id=None)
        with room.feedback_page() as base:
            path = room.class_url()
            self.assertEqual(api(base, path + '/receipts', review)[0], 200)
            rejected = api(base, path + '/receipts', forged)
            self.assertEqual(rejected[0], 409)
            self.assertEqual(self.count(room.feedback, 'closure_reports'), 0)
            # A consistent "not submitted" report stands only before the receipt arrives.
            self.assertEqual(api(base, path + '/receipts', dict(report, submitted=True,
                                                                receipt_id=review['receipt_id']))[0], 200)


class DeadlineGuardTests(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.before = utcnow() - timedelta(hours=1)

    def _deadline_release(self, minutes):
        room = self.room
        closes = utcnow() + timedelta(minutes=minutes)
        guard = {'participant': 'lin', 'photo_id': '07', 'method': 'deadline',
                 'closes_at': iso_time(closes)}
        room.prepare_same_frame([guard])
        return closes

    def test_closed_deadline_blocks_and_reveals(self):
        room = self.room
        closes = self._deadline_release(-1)  # already past
        with room.review_page() as base:
            status, blind = api(base, room.review_url())
            self.assertEqual(blind['status'], 'closed')
            self.assertEqual(api(base, room.review_url(), {'operation': 'late',
                                                           'answers': [['brightness', 'B1'],
                                                                       ['composition', 'C2']]})[0], 409)
        with room.demo_page() as base:
            status, choices = api(base, room.demo_url())
            self.assertEqual({row['item']: row['status'] for row in choices['items']}['07'], 'ready')
            self.assertEqual(api(base, room.demo_url(), {'item': '07', 'operation': 'show'})[0], 200)
            status, home = api(base, '/')
            self.assertEqual(status, 200)

    def test_future_deadline_still_open(self):
        room = self.room
        self._deadline_release(5)
        with room.review_page() as base:
            status, blind = api(base, room.review_url())
            self.assertEqual(blind['status'], 'open')
            self.assertEqual(api(base, room.review_url(), {'operation': 'on-time',
                                                           'answers': [['brightness', 'B1'],
                                                                       ['composition', 'C2']]})[0], 200)
        with room.demo_page() as base:
            status, refused = api(base, room.demo_url(), {'item': '07', 'operation': 'early'})
            self.assertEqual(status, 409)

    def test_early_close_notice_required_for_deadline(self):
        room = self.room
        self._deadline_release(5)
        with self.assertRaises(Problem) as error:
            export_closure_notices(room.office, room.release_id, 'lin', '07', room.directory / 'x')
        self.assertEqual(error.exception.status, 409)
