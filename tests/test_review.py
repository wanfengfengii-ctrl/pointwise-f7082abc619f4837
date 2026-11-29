import json

from course.packets import decode_seat_packet
from project import Problem
from review.admission import import_review_packet
from tests.fixtures import ANSWER_PAIRS, EXPECTED_RESULTS, NOTES_07, ClassroomCase, api, form, request


class ReviewTests(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.room.load()

    def test_evaluate_frozen_answers(self):
        with self.room.review_page() as base:
            status, raw = request(base, self.room.review_url())
            self.assertEqual(status, 200)
            self.assertIn('可交', raw.decode())
            self.assertNotIn(NOTES_07, raw.decode())
            self.assertNotIn(b'accepted', raw)
            form_status, browser_form = api(base, self.room.review_url())
            self.assertEqual(form_status, 200)
            self.assertEqual(set(browser_form['questions'][0]), {'question', 'prompt', 'options'})
            operation = [('operation', 'review-07')]
            answers = [('answer.' + key, value) for key, value in ANSWER_PAIRS]
            status, result = form(base, self.room.review_url(), operation + answers)
            self.assertEqual(status, 200)
            self.assertIn('brightness · B1 · 未命中', result.decode())
            self.assertIn('composition · C2 · 命中', result.decode())
            self.assertLess(result.index(b'brightness'), result.index(b'composition'))
            status, stored = api(base, '/review-receipts/review-07')
            self.assertEqual(status, 200)
            self.assertEqual(stored['item'], 'A01')
            self.assertEqual(stored['results'], EXPECTED_RESULTS)
            status, downloaded = request(base, '/review-receipts/review-07/download')
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(downloaded), stored)
            self.assertIn('已交', request(base, self.room.review_url())[1].decode())

    def test_local_import_and_scope(self):
        room = self.room
        review_file = room.paths['review.blind-lin'].read_bytes()
        self.assertEqual(import_review_packet(room.review, review_file)['status'], 'duplicate')
        with self.assertRaises(Problem) as wrong:
            import_review_packet(room.review, room.paths['demo.show-lin'].read_bytes())
        self.assertEqual(wrong.exception.status, 409)
        packet = decode_seat_packet(review_file, 'review')
        packet['items'][0]['participant'] = 'other'
        with self.assertRaises(Problem) as conflict:
            import_review_packet(room.review, packet)
        self.assertEqual(conflict.exception.status, 409)
        room.reopen()
        with room.review_page() as base:
            status, image = request(base, f'/image/{room.release_id}/blind-lin/A01')
            self.assertEqual((status, image), (200, self.image('07')))
            for url in (room.review_url(item='A02'), room.review_url(packet='show-lin')):
                status, _ = api(base, url, {'operation': 'wrong', 'answers': ANSWER_PAIRS})
                self.assertEqual(status, 409)
        self.assertEqual(self.count(room.review, 'review_receipts'), 0)
        self.assertEqual(self.count(room.review, 'local_packets'), 1)

    def test_invalid_answers_leave_item_open(self):
        invalid = [[], [('brightness', 'B1')], [('brightness', ''), ('composition', 'C2')],
                   [('brightness', 'B1'), ('brightness', 'B10'), ('composition', 'C2')],
                   [('brightness', 'B100'), ('composition', 'C2')],
                   ANSWER_PAIRS + [('another', 'C2')]]
        with self.room.review_page() as base:
            for answers in invalid:
                with self.subTest(answers=answers):
                    status, _ = api(base, self.room.review_url(), {'operation': 'same-id', 'answers': answers})
                    self.assertEqual(status, 422)
                    self.assertEqual(self.count(self.room.review, 'review_receipts'), 0)
            status, _ = form(base, self.room.review_url(), [('operation', 'same-id'), ('answer.brightness', 'B1'),
                                                           ('answer.brightness', 'B10'), ('answer.composition', 'C2')])
            self.assertEqual(status, 422)
            self.assertEqual(self.count(self.room.review, 'review_receipts'), 0)
            status, receipt = api(base, self.room.review_url(), {'operation': 'same-id', 'answers': ANSWER_PAIRS})
            self.assertEqual((status, receipt['results']), (200, EXPECTED_RESULTS))

    def test_replay_and_conflict(self):
        room = self.room
        status, original = room.conduct_review()
        self.assertEqual(status, 200)
        room.reopen()
        self.assertEqual(import_review_packet(room.review, room.paths['review.blind-lin'].read_bytes())['status'],
                         'duplicate')
        request_body = {'operation': 'review-07', 'answers': list(reversed(ANSWER_PAIRS))}
        with room.review_page() as base:
            self.assertEqual(api(base, room.review_url(), request_body), (200, original))
            changed = dict(request_body, answers=[('brightness', 'B10'), ('composition', 'C2')])
            self.assertEqual(api(base, room.review_url(), changed)[0], 409)
            self.assertEqual(api(base, room.review_url(), dict(request_body, operation='new-id'))[0], 409)
            self.assertEqual(api(base, '/review-receipts/review-07'), (200, original))
        self.assertEqual(self.count(room.review, 'review_receipts'), 1)
