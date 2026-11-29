from course.packets import PACKET_TABLE, decode_seat_packet, list_local_packets, local_item, local_packet, store_local_packet
from project import database, install


class DemoAdmissions:
    def __init__(self, path):
        from demo.receipts import DEMO_RECEIPT_TABLE

        self.path = path
        install(path, PACKET_TABLE, DEMO_RECEIPT_TABLE)

    def directory(self):
        with database(self.path) as connection:
            packets = list_local_packets(connection, 'demo')
        return [{'release_id': entry['release_id'], 'packet_id': entry['packet_id'], 'title': entry['title']}
                for entry in packets]


def import_demo_packet(store, payload):
    packet = decode_seat_packet(payload, 'demo')
    with database(store.path, write=True) as connection:
        status = store_local_packet(connection, packet)
    return {'status': status, 'release_id': packet['release_id'], 'packet_id': packet['packet_id']}


def list_demo_items(connection, release_id, packet_id):
    packet = local_packet(connection, 'demo', release_id, packet_id)
    return packet['title'], [entry['item'] for entry in packet['items']]


def find_demo_item(connection, release_id, packet_id, item):
    return local_item(connection, 'demo', release_id, packet_id, item)
