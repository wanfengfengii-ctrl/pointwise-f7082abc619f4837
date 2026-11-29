from uuid import uuid4

from catalog.media import decode_image
from demo.admission import DemoAdmissions, find_demo_item, import_demo_material
from demo.presentation import get_demo_choices, read_presentation, show_photo
from demo.receipts import encode_demo_receipt
from project import LocalHandler, Problem, database, fields, html, link, local_server, url, workbench_main


LABELS = {'pending': '待办', 'ready': '可揭示', 'shown': '已出示'}


def render_demo_choices(release_id, packet_id, choices):
    action = url('demo', release_id, packet_id)
    rows = []
    for entry in choices['items']:
        item = html(entry['item'])
        guard = entry.get('guard') or {}
        basis = ''
        if guard.get('guarded') and guard.get('basis'):
            basis = f'<p class="notes">同片保护：{html(guard["basis"])}</p>'
        label = LABELS.get(entry['status'], entry['status'])
        if entry['operation']:
            rows.append(f'<p>{item} · {label} · ' + link('领取原出示结果', 'presentation', entry['operation']) + '</p>')
        elif entry['status'] == 'pending':
            rows.append(f'<p>{item} · {label}</p>{basis}')
        else:
            rows.append(f'{basis}<form method="post" action="{action}">'
                        f'<input type="hidden" name="operation" value="{uuid4().hex}">'
                        f'<button name="item" value="{item}">出示 {item}（{label}）</button></form>')
    return ''.join(rows)


def render_presentation(receipt):
    image = url('presentation', receipt.operation, 'image')
    basis = (f'<p class="notes">同片保护依据：{html(receipt.basis)}</p>'
             if getattr(receipt, 'basis', None) else '')
    return (f'<p>原片 {html(receipt.item)} · 修订 {receipt.revision}</p>'
            f'<img src="{image}" alt="示范原片 {html(receipt.item)}">'
            f'<article class="notes">{html(receipt.notes)}</article>{basis}'
            f'<p>原执 <code>{html(receipt.receipt_id)}</code></p>'
            + link('按办理号查回', 'presentation', receipt.operation) + ' · '
            + link('下载示范原执', 'presentation', receipt.operation, 'download'))


class DemoHandler(LocalHandler):
    def get(self, parts):
        match parts:
            case []:
                packets = self.store.directory()
                links = ''.join('<p>' + link(f'{row["title"]} · {row["packet_id"]}',
                                             'demo', row['release_id'], row['packet_id']) + '</p>' for row in packets)
                self.answer({'packets': packets}, '摄影示范席', links or '<p>尚未装入示范单。</p>')
            case ['demo', release_id, packet_id]:
                choices = get_demo_choices(self.store, release_id, packet_id)
                self.answer(choices, '选择示范照片', render_demo_choices(release_id, packet_id, choices))
            case ['presentation', operation]:
                self._result(read_presentation(self.store, operation))
            case ['presentation', operation, 'download']:
                receipt = read_presentation(self.store, operation)
                self.download(encode_demo_receipt(receipt), receipt.receipt_id + '.json')
            case ['presentation', operation, 'image']:
                receipt = read_presentation(self.store, operation)
                with database(self.store.path) as connection:
                    _, entry = find_demo_item(connection, receipt.release_id, receipt.packet_id, receipt.item)
                asset = decode_image(entry['image'])
                self.send_content(asset.content, asset.media_type)
            case _:
                raise Problem(404, '示范页面不存在')

    def post(self, parts):
        match parts:
            case ['demo', release_id, packet_id]:
                data = fields(self.object_input(), 'item operation', '示范请求')
                self._result(show_photo(self.store, release_id, packet_id, data['item'], data['operation']))
            case _:
                raise Problem(404, '示范入口不存在')

    def _result(self, receipt):
        self.answer(receipt.to_dict(), '实际出示', render_presentation(receipt))


def serve_demo(store, port=0):
    return local_server(DemoHandler, store, port)


if __name__ == '__main__':
    raise SystemExit(workbench_main('摄影示范席', 'import', DemoAdmissions, import_demo_material, serve_demo))
