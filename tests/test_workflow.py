import json
import re
import unittest

from tests.fixtures import ANSWER_PAIRS, EXPECTED_RESULTS, NOTES_08, ClassroomCase, api, form, request, upload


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


if __name__ == '__main__':
    unittest.main(verbosity=2)
