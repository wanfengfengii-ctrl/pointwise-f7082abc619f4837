from uuid import uuid4

from catalog.media import decode_image
from project import LocalHandler, Problem, database, fields, html, json_object, link, local_server, url, workbench_main
from review.admission import ReviewAdmissions, find_review_item, import_review_packet
from review.receipts import encode_review_receipt
from review.session import get_review_form, read_review_result, submit_review


def render_review_form(release_id, packet_id, form):
    item = form['item']
    image = f'<img src="{url("image", release_id, packet_id, item)}" alt="匿名片 {html(item)}">'
    if form['receipt']:
        operation = form['receipt']['operation']
        return image + '<p>已交。' + link('领取原盲评结果', 'review-receipts', operation) + '</p>'
    action = url('review', release_id, packet_id, item)
    sections = []
    for question in form['questions']:
        name = html('answer.' + question['question'])
        inputs = ''.join(f'<label><input type="radio" name="{name}" value="{html(option["code"])}" required>'
                         f' {html(option["label"])}（{html(option["code"])}）</label>'
                         for option in question['options'])
        sections.append(f'<fieldset><legend>{html(question["prompt"])}</legend>{inputs}</fieldset>')
    return (image + f'<p>可交</p><form method="post" action="{action}">'
            f'<input type="hidden" name="operation" value="{uuid4().hex}">'
            + ''.join(sections) + '<button>正式提交</button></form>')


def render_review_result(receipt):
    rows = ''.join(f'<li>{html(row.question)} · {html(row.answer)} · {"命中" if row.correct else "未命中"}</li>'
                   for row in receipt.results)
    return (f'<p>匿名片 {html(receipt.item)}，原执 <code>{html(receipt.receipt_id)}</code></p><ol>{rows}</ol>'
            + link('按办理号查回', 'review-receipts', receipt.operation) + ' · '
            + link('下载盲评原执', 'review-receipts', receipt.operation, 'download'))


class ReviewHandler(LocalHandler):
    def get(self, parts):
        match parts:
            case []:
                packets = self.store.directory()
                listing = ''.join(f'<article><h2>{html(row["title"])}</h2>' + ''.join(
                    f'<p>{link(item, "review", row["release_id"], row["packet_id"], item)}</p>'
                    for item in row['items']) + '</article>' for row in packets)
                self.answer({'packets': packets}, '匿名盲评席', listing or '<p>尚未装入盲评单。</p>')
            case ['review', release_id, packet_id, item]:
                form = get_review_form(self.store, release_id, packet_id, item)
                self.answer(form, f'盲评 {item}', render_review_form(release_id, packet_id, form))
            case ['image', release_id, packet_id, item]:
                with database(self.store.path) as connection:
                    _, entry = find_review_item(connection, release_id, packet_id, item)
                asset = decode_image(entry['image'])
                self.send_content(asset.content, asset.media_type)
            case ['review-receipts', operation]:
                self._result(read_review_result(self.store, operation))
            case ['review-receipts', operation, 'download']:
                receipt = read_review_result(self.store, operation)
                self.download(encode_review_receipt(receipt), receipt.receipt_id + '.json')
            case _:
                raise Problem(404, '盲评页面不存在')

    def post(self, parts):
        match parts:
            case ['review', release_id, packet_id, item]:
                operation, answers = self._submission()
                self._result(submit_review(self.store, release_id, packet_id, item, operation, answers))
            case _:
                raise Problem(404, '盲评入口不存在')

    def _submission(self):
        if self.headers.get_content_type() == 'application/json':
            request = fields(json_object(self.read_body()), 'operation answers', '盲评提交')
            return request['operation'], request['answers']
        operation = None
        answers = []
        for name, value in self.form():
            if name == 'operation' and operation is None:
                operation = value
            elif name.startswith('answer.'):
                answers.append((name.removeprefix('answer.'), value))
            else:
                raise Problem(422, '盲评表单字段无效')
        return operation, answers

    def _result(self, receipt):
        self.answer(receipt.to_dict(), '盲评原结果', render_review_result(receipt))


def serve_review(store, port=0):
    return local_server(ReviewHandler, store, port)


if __name__ == '__main__':
    raise SystemExit(workbench_main('匿名盲评席', 'import', ReviewAdmissions, import_review_packet, serve_review))
