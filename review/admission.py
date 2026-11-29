from course.packets import PACKET_TABLE, decode_seat_packet, list_local_packets, local_item, store_local_packet
from project import database, install


class ReviewAdmissions:
    def __init__(self, path):
        from review.receipts import REVIEW_RECEIPT_TABLE

        self.path = path
        install(path, PACKET_TABLE, REVIEW_RECEIPT_TABLE)

    def directory(self):
        with database(self.path) as connection:
            packets = list_local_packets(connection, 'review')
        return [{'release_id': packet['release_id'], 'packet_id': packet['packet_id'],
                 'title': packet['title'], 'items': [item['item'] for item in packet['items']]}
                for packet in packets]


def import_review_packet(store, payload):
    packet = decode_seat_packet(payload, 'review')
    with database(store.path, write=True) as connection:
        status = store_local_packet(connection, packet)
    return {'status': status, 'release_id': packet['release_id'], 'packet_id': packet['packet_id']}


def find_review_item(connection, release_id, packet_id, item):
    return local_item(connection, 'review', release_id, packet_id, item)
