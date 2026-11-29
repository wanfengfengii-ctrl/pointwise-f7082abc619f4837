from uuid import uuid4

from course.rubric import freeze_rubric
from course.sameframe import closure_state
from project import Problem, database, identifier
from review.admission import find_review_item
from review.evaluation import evaluate_answers, normalize_answers
from review.receipts import ReviewReceipt, find_review_receipt, receipt_for_review_item, save_review_receipt


def review_availability(connection, packet, entry, when=None):
    """Blind-seat status for one item: unguarded/open/closed, with closure basis."""
    return closure_state(connection, entry.get('guard'), packet['release_id'], 'review',
                         packet['packet_id'], entry['item'], when)


def get_review_form(store, release_id, packet_id, item):
    with database(store.path) as connection:
        packet, entry = find_review_item(connection, release_id, packet_id, item)
        original = receipt_for_review_item(connection, release_id, packet_id, item)
        state = review_availability(connection, packet, entry)
    questions = [{key: rule[key] for key in ('question', 'prompt', 'options')}
                 for rule in entry['questions']]
    if original is not None:
        status = 'submitted'
    elif state['state'] == 'closed':
        status = 'closed'
    else:
        status = 'open'
    return {'title': packet['title'], 'item': item, 'questions': questions,
            'receipt': original.to_dict() if original else None, 'status': status,
            'guard': state}


def submit_review(store, release_id, packet_id, item, operation, answers):
    identifier(operation, '办理号')
    scope = (release_id, packet_id, item)
    with database(store.path, write=True) as connection:
        original = find_review_receipt(connection, operation)
        if original and (original.release_id, original.packet_id, original.item) != scope:
            raise Problem(409, '办理号已绑定另一份盲评')
        packet, entry = find_review_item(connection, *scope)
        rubric = freeze_rubric(entry['questions'])
        if original:
            try:
                replay = normalize_answers(rubric, answers)
            except Problem as exc:
                raise Problem(409, '办理号已绑定另一份作答') from exc
            if replay != tuple((row.question, row.answer) for row in original.results):
                raise Problem(409, '办理号已绑定另一份作答')
            return original
        if receipt_for_review_item(connection, *scope):
            raise Problem(409, '该项已正式作答，请复领原执')
        state = review_availability(connection, packet, entry)
        if state['state'] == 'closed':
            raise Problem(409, '首交资格已关闭，迟到首交不予受理')
        results = evaluate_answers(rubric, answers)
        receipt = ReviewReceipt('R-' + uuid4().hex, operation, packet['course_id'], release_id,
                                packet_id, item, entry['participant'], results)
        save_review_receipt(connection, receipt)
        return receipt


def read_review_result(store, operation):
    with database(store.path) as connection:
        result = find_review_receipt(connection, operation)
    if result is None:
        raise Problem(404, '盲评办理号不存在')
    return result
