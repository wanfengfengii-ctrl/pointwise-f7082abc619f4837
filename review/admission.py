from course.sameframe import NOTICE_TABLE, decode_notice, is_closure_notice
from course.packets import PACKET_TABLE, decode_seat_packet, list_local_packets, local_item, store_local_packet
from project import database, install


class ReviewAdmissions:
    def __init__(self, path):
        from review.receipts import REVIEW_RECEIPT_TABLE
        from review.reports import REPORT_TABLE

        self.path = path
        install(path, PACKET_TABLE, REVIEW_RECEIPT_TABLE, REPORT_TABLE, NOTICE_TABLE)

    def directory(self):
        with database(self.path) as connection:
            packets = list_local_packets(connection, 'review')
        return [{'release_id': packet['release_id'], 'packet_id': packet['packet_id'],
                 'title': packet['title'], 'items': [item['item'] for item in packet['items']]}
                for packet in packets]


def import_review_material(store, payload):
    """Import either an anonymous blind packet or an anonymous closure notice."""
    if is_closure_notice(payload):
        notice = decode_notice(payload)
        from course.sameframe import store_notice
        status = store_notice(store.path, notice, 'review')
        return {'status': status, 'kind': 'closure-notice', 'release_id': notice['release_id'],
                'seats': [{'packet_id': seat['packet_id'], 'item': seat['item']}
                          for seat in notice['seats'] if seat['role'] == 'review']}
    packet = decode_seat_packet(payload, 'review')
    with database(store.path, write=True) as connection:
        status = store_local_packet(connection, packet)
    return {'status': status, 'release_id': packet['release_id'], 'packet_id': packet['packet_id']}


def import_review_packet(store, payload):
    """Backwards-compatible entry: blind packets only."""
    packet = decode_seat_packet(payload, 'review')
    with database(store.path, write=True) as connection:
        status = store_local_packet(connection, packet)
    return {'status': status, 'release_id': packet['release_id'], 'packet_id': packet['packet_id']}


def find_review_item(connection, release_id, packet_id, item):
    return local_item(connection, 'review', release_id, packet_id, item)
