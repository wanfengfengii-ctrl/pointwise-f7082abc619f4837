import json
import re
import unittest

from tests.fixtures import ANSWER_PAIRS, EXPECTED_RESULTS, NOTES_07, NOTES_08, ClassroomCase, api, form, request, upload


class WorkflowTests(ClassroomCase):
    def test_classroom_day(self):
        room = self.room
        room.load()
        with room.review_page() as blind, room.demo_page() as demo:
            status, page = request(blind, room.review_url())
            self.assertEqual(status, 200)
            operation = re.search(rb'name="operation" value="([a-f0-9]+)"', page)
            self.assertIsNotNone(operation)
            review_op = operation[1].decode('ascii')
            answers = [('answer.' + key, code) for key, code in ANSWER_PAIRS]
            status, result = form(blind, room.review_url(), [('operation', review_op)] + answers)
            self.assertEqual(status, 200)
            self.assertIn('B1 · 未命中', result.decode())
            review_file = room.save_download(blind, f'/review-receipts/{review_op}/download', 'review-held.json')
            review = json.loads(review_file.read_bytes())
            self.assertEqual(review['results'], EXPECTED_RESULTS)

            status, choices = request(demo, room.demo_url())
            self.assertEqual(status, 200)
            self.assertNotIn(NOTES_08, choices.decode())
            operation = re.search(rb'name="operation" value="([a-f0-9]+)"', choices)
            self.assertIsNotNone(operation)
            demo_op = operation[1].decode('ascii')
            status, shown = form(demo, room.demo_url(), [('operation', demo_op), ('item', '08')])
            self.assertEqual(status, 200)
            self.assertIn(NOTES_08, shown.decode())
            demo_file = room.save_download(demo, f'/presentation/{demo_op}/download', 'demo-held.json')
            demonstration = json.loads(demo_file.read_bytes())
            self.assertEqual((demonstration['notes'], demonstration['revision']), (NOTES_08, 1))
        room.reopen()
        with room.review_page() as blind, room.demo_page() as demo:
            self.assertEqual(api(blind, f'/review-receipts/{review_op}'), (200, review))
            self.assertEqual(api(demo, f'/presentation/{demo_op}'), (200, demonstration))

        path = room.class_url()
        with room.feedback_page() as desk:
            status, first = upload(desk, path + '/receipts', review_file)
            self.assertEqual(status, 200)
            self.assertIn('show-lin / 08', first.decode())
            self.assertEqual(api(desk, path + '/issue', method='POST')[0], 409)
            status, second = upload(desk, path + '/receipts', demo_file)
            self.assertEqual(status, 200)
            self.assertIn('原执齐全', second.decode())
            status, booklet = api(desk, path + '/issue', method='POST')
            self.assertEqual(status, 200)
        room.reopen()
        lookup = '/booklets/' + booklet['booklet_id']
        with room.feedback_page() as desk:
            status, recovered = api(desk, lookup)
            self.assertEqual((status, recovered), (200, booklet))
        review_source, = recovered['photos'][0]['reviews']
        demo_source, = recovered['photos'][1]['demonstrations']
        downstream = {'results': [{key: line[key] for key in ('question', 'answer', 'correct')}
                                  for line in review_source['results']], 'notes': demo_source['notes'],
                      'review_photo': review_source['source']['photo_id'], 'demo_revision': demo_source['source']['revision']}
        expected = {'results': EXPECTED_RESULTS, 'notes': NOTES_08, 'review_photo': '07', 'demo_revision': 1}
        self.assertEqual(downstream, expected)
        self.assertEqual(review_source['source']['receipt_id'], review['receipt_id'])
        self.assertEqual(demo_source['source']['receipt_id'], demonstration['receipt_id'])
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'normal-3.exact_option_codes',
            'input': {'photo': '07', 'submitted_pairs': ANSWER_PAIRS, 'accepted_codes': ['B10', 'C2'],
                      'demonstrated_photo': '08'},
            'expected': EXPECTED_RESULTS, 'actual': review['results'],
            'downstream_expected': expected, 'downstream_actual': downstream,
            'code_paths': ['review/evaluation.py', 'review/session.py', 'demo/presentation.py',
                           'feedback/intake.py', 'feedback/booklet.py'],
            'oracle': '冻结题序先亮度后构图。B1 与 B10 是不同精确码，C2 与 C2 相同，故依次未命中及命中。与两张原始输入、08 的文字和原号独立对照。'
        }, ensure_ascii=False), flush=True)
        print(f'讲评册 {recovered["booklet_id"]} 已按原号查回，含两张课内照片。', flush=True)

    def test_same_frame_day(self):
        room = self.room
        guard = {'participant': 'lin', 'photo_id': '07', 'method': 'early', 'closes_at': None}
        room.prepare_same_frame([guard])
        # 首交 07，扣住盲评回件。
        with room.review_page() as blind:
            status, page = request(blind, room.review_url())
            self.assertEqual(status, 200)
            self.assertIn('可交', page.decode())
            operation = re.search(rb'name="operation" value="([a-f0-9]+)"', page)
            self.assertIsNotNone(operation)
            review_op = operation[1].decode('ascii')
            answers = [('answer.' + key, code) for key, code in ANSWER_PAIRS]
            status, result = form(blind, room.review_url(), [('operation', review_op)] + answers)
            self.assertEqual(status, 200)
            self.assertIn('B1 · 未命中', result.decode())
            review_file = room.save_download(blind, f'/review-receipts/{review_op}/download', 'sf-review-held.json')
            review = json.loads(review_file.read_bytes())
        # 07 未关闭前，示范页显示待办且直接提交无说明。
        with room.demo_page() as demo:
            status, choices = request(demo, room.demo_url())
            self.assertEqual(status, 200)
            self.assertIn('待办', choices.decode())
            self.assertNotIn(NOTES_07, choices.decode())
            status, refused = form(demo, room.demo_url(), [('item', '07'), ('operation', 'too-early')])
            self.assertEqual(status, 409)
            self.assertNotIn(NOTES_07, refused.decode())
            status, shown08 = form(demo, room.demo_url(), [('item', '08'), ('operation', 'sf-08')])
            self.assertEqual(status, 200)
            self.assertIn(NOTES_08, shown08.decode())
            demo08_file = room.save_download(demo, '/presentation/sf-08/download', 'sf-demo-08.json')
        # 关闭资格，重开示范席装入通知后揭示 07。
        notice = room.close_same_frame()
        self.assertIn('closes_at', notice)
        with room.demo_page() as demo:
            status, revealed = form(demo, room.demo_url(), [('item', '07'), ('operation', 'sf-07')])
            self.assertEqual(status, 200)
            self.assertIn(NOTES_07, revealed.decode())
            demo07_file = room.save_download(demo, '/presentation/sf-07/download', 'sf-demo-07.json')
        demonstration = json.loads(demo07_file.read_bytes())
        self.assertEqual((demonstration['notes'], demonstration['revision']), (NOTES_07, 1))
        # 讲评台先收示范原据，实答尚缺显示待核；收到后按原题序核回。
        path = room.class_url()
        with room.feedback_page() as desk:
            for item in ('sf-07', 'sf-08'):
                passage = json.loads((room.directory / f'sf-demo-{item[-2:]}.json').read_bytes())
                self.assertEqual(api(desk, path + '/receipts', passage)[0], 200)
            status, pending = api(desk, path + '/receipts', json.loads(demo08_file.read_bytes()))
            self.assertEqual(status, 200)
            self.assertEqual([row['item'] for row in pending['pending']], ['A01'])
            self.assertEqual(api(desk, path + '/issue', method='POST')[0], 409)
            status, done = api(desk, path + '/receipts', review)
            self.assertEqual(status, 200)
            self.assertTrue(done['complete'])
            status, booklet = api(desk, path + '/issue', method='POST')
            self.assertEqual(status, 200)
        fresh, = booklet['photos'][0]['reviews']
        shown, = booklet['photos'][0]['demonstrations']
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'same-frame-1.reveal_before_answer',
            'input': {'review_photo': '07', 'shown_photo': '07', 'other_photo': '08',
                      'submitted_pairs': ANSWER_PAIRS},
            'expected': {'pending_until_answer': True, 'booklet_review': EXPECTED_RESULTS},
            'actual': {'pending': [row['item'] for row in pending['pending']],
                       'booklet_review': [{key: row[key] for key in ('question', 'answer', 'correct')}
                                          for row in fresh['results']]},
            'code_paths': ['course/sameframe.py', 'review/session.py', 'demo/presentation.py',
                           'feedback/reconcile.py', 'feedback/booklet.py'],
            'oracle': '同一学员同一原片 07 的首交资格关闭后才揭示；示范先到而实答后到，讲评先列待核，收齐后按冻结题序核回 B1 未命中、C2 命中。'
        }, ensure_ascii=False), flush=True)

    def test_same_frame_closed_unsubmitted(self):
        room = self.room
        guard = {'participant': 'lin', 'photo_id': '07', 'method': 'early', 'closes_at': None}
        room.prepare_same_frame([guard])
        with room.review_page() as blind:
            status, page = request(blind, room.review_url())
            self.assertEqual(status, 200)
            operation = re.search(rb'name="operation" value="([a-f0-9]+)"', page)
            self.assertIsNotNone(operation)
            stale = operation[1].decode('ascii')
        room.close_same_frame()
        # 重开盲评席后提交旧页首次请求，409 且无盲评原执。
        room.reopen()
        with room.review_page() as blind:
            status, refused = form(blind, room.review_url(),
                                   [('operation', stale)] + [('answer.' + key, code) for key, code in ANSWER_PAIRS])
            self.assertEqual(status, 409)
            status, report = api(blind, f'/closure-report/{room.release_id}/blind-lin/A01')
            self.assertEqual((status, report['submitted']), (200, False))
        self.assertEqual(self.count(room.review, 'review_receipts'), 0)
        with room.demo_page() as demo:
            for item, operation in (('07', 'cl-07'), ('08', 'cl-08')):
                status, shown = form(demo, room.demo_url(), [('item', item), ('operation', operation)])
                self.assertEqual(status, 200)
                room.save_download(demo, f'/presentation/{operation}/download', f'cl-demo-{item}.json')
        path = room.class_url()
        with room.feedback_page() as desk:
            self.assertEqual(api(desk, path + '/receipts', report)[0], 200)
            for item in ('07', '08'):
                passage = json.loads((room.directory / f'cl-demo-{item}.json').read_bytes())
                self.assertEqual(api(desk, path + '/receipts', passage)[0], 200)
            status, booklet = api(desk, path + '/issue', method='POST')
            self.assertEqual(status, 200)
        closed, = booklet['photos'][0]['closed']
        self.assertEqual((closed['item'], closed['status']), ('A01', '闭卷未交'))
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'same-frame-2.closed_unsubmitted',
            'input': {'review_photo': '07', 'late_first_submission': 'old-page operation'},
            'expected': {'late_status': 409, 'booklet_closed': '闭卷未交'},
            'actual': {'late_status': 409, 'booklet_closed': closed['status'],
                       'review_receipts': self.count(room.review, 'review_receipts')},
            'code_paths': ['course/sameframe.py', 'review/session.py', 'review/reports.py',
                           'feedback/reconcile.py', 'feedback/booklet.py'],
            'oracle': '首交资格关闭后迟到首交返回 409 且不留盲评；盲评席出具闭卷未交报告，齐备其余原据后册上列闭卷未交。'
        }, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
