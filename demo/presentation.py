from uuid import uuid4

from course.sameframe import closure_state
from demo.admission import find_demo_item, list_demo_items
from demo.receipts import DemoReceipt, find_demo_receipt, receipt_for_demo_item, save_demo_receipt
from project import Problem, database, identifier


def demo_item_state(connection, release_id, packet_id, entry):
    return closure_state(connection, entry.get('guard'), release_id, 'demo', packet_id, entry['item'])


def get_demo_choices(store, release_id, packet_id):
    with database(store.path) as connection:
        title, items = list_demo_items(connection, release_id, packet_id)
        choices = []
        for entry in items:
            original = receipt_for_demo_item(connection, release_id, packet_id, entry['item'])
            state = demo_item_state(connection, release_id, packet_id, entry)
            if original is not None:
                status = 'shown'
            elif state['guarded'] and state['state'] != 'closed':
                status = 'pending'
            else:
                status = 'ready'
            choices.append({'item': entry['item'], 'operation': original.operation if original else None,
                            'status': status, 'guard': state})
    return {'title': title, 'items': choices}


def show_photo(store, release_id, packet_id, item, operation):
    identifier(operation, '办理号')
    scope = (release_id, packet_id, item)
    with database(store.path, write=True) as connection:
        packet, entry = find_demo_item(connection, *scope)
        original = find_demo_receipt(connection, operation)
        if original:
            if (original.release_id, original.packet_id, original.item) != scope:
                raise Problem(409, '办理号已绑定另一份示范')
            return original
        if receipt_for_demo_item(connection, *scope):
            raise Problem(409, '该项已出示，请复领原执')
        state = demo_item_state(connection, release_id, packet_id, entry)
        if state['guarded'] and state['state'] != 'closed':
            raise Problem(409, '同一学员同一原片的首交资格尚未关闭，暂不能出示拍摄说明')
        basis = state['basis'] if state['guarded'] else None
        receipt = DemoReceipt('D-' + uuid4().hex, operation, packet['course_id'], release_id,
                              packet_id, item, entry['participant'], entry['revision'], entry['notes'],
                              basis=basis)
        save_demo_receipt(connection, receipt)
        return receipt


def read_presentation(store, operation):
    with database(store.path) as connection:
        receipt = find_demo_receipt(connection, operation)
    if receipt is None:
        raise Problem(404, '示范办理号不存在')
    return receipt
