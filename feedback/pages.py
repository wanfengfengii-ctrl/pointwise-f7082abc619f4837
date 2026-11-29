from feedback.booklet import get_booklet, issue_booklet
from feedback.intake import ReceiptStore, read_receipt_status, receive_receipt, register_release_manifest
from project import LocalHandler, Problem, fields, html, identifier, link, local_server, url, workbench_main


def _seat(assignment):
    return f'{html(assignment["role"])} / {html(assignment["packet_id"])} / {html(assignment["item"])}'


def render_receipt_status(status):
    release_id = status['release_id']
    missing = ''.join(f'<li>欠 {_seat(row)}</li>' for row in status['missing'])
    pending = ''.join(f'<li>待核 {_seat(row)}</li>' for row in status['pending'])
    closed = ''.join(f'<li>闭卷未交 {_seat(row)}</li>' for row in status['closed_unsubmitted'])
    notices = {'received': '已收原据。', 'duplicate': '已收过该原据。'}
    notice = notices.get(status.get('status'), '')
    items = missing + pending + closed
    summary = (f'<p>{notice}已收 {status["received"]} 项，欠 {len(status["missing"])} 项，'
               f'待核 {len(status["pending"])} 项，闭卷未交 {len(status["closed_unsubmitted"])} 项。</p>')
    progress = ('<ul>' + items + '</ul>') if items else '<p>原执齐全，可以签册。</p>'
    return (summary + progress
            + f'<form method="post" enctype="multipart/form-data" action="{url("class", release_id, "receipts")}">'
              '<label>原据文件 <input type="file" name="receipt" accept=".json,application/json" required></label>'
              '<button>收取原据</button></form>'
            + f'<form method="post" action="{url("class", release_id, "issue")}"><button>签出或领取讲评册</button></form>')


def _origin(source):
    return (f'<p>席单 {html(source["packet_id"])} · {html(source["participant"])} · '
            f'原执 <code>{html(source["receipt_id"])}</code> · 办理号 {html(source["operation"])}</p>')


def render_booklet(booklet):
    sections = []
    for photo in booklet.photos:
        rows = []
        for review in photo['reviews']:
            results = ''.join(f'<li>{html(row["prompt"])} · {html(row["answer"])} · '
                              f'{"命中" if row["correct"] else "未命中"}</li>' for row in review['results'])
            rows.append(f'<h3>实际作答</h3>{_origin(review["source"])}<ol>{results}</ol>')
        for demo in photo['demonstrations']:
            rows.append(f'<h3>实际示范</h3>{_origin(demo["source"])}<p class="notes">{html(demo["notes"])}</p>')
        for closed in photo.get('closed', []):
            rows.append(f'<h3>闭卷未交</h3><p>席单 {html(closed["packet_id"])} · '
                        f'{html(closed["participant"])} · {html(closed["basis"])}</p>')
        sections.append(f'<article><h2>原片 {html(photo["photo_id"])} · 修订 {photo["revision"]}</h2>'
                        + ''.join(rows) + '</article>')
    return (f'<p>{html(booklet.title)} · 发行 {html(booklet.release_id)}</p>'
            + link(booklet.booklet_id, 'booklets', booklet.booklet_id) + ''.join(sections))


class FeedbackHandler(LocalHandler):
    def get(self, parts):
        match parts:
            case []:
                releases = self.store.release_ids()
                links = ''.join('<p>' + link(release_id, 'class', release_id) + '</p>' for release_id in releases)
                form = ('<form method="post" action="/lookup"><label>原册号 <input name="booklet_id" required>'
                        '</label><button>查回讲评册</button></form>')
                self.answer({'releases': releases}, '摄影讲评台', links + form)
            case ['class', release_id]:
                self._status(read_receipt_status(self.store, release_id))
            case ['booklets', booklet_id]:
                self._booklet(get_booklet(self.store, booklet_id))
            case _:
                raise Problem(404, '讲评页面不存在')

    def post(self, parts):
        match parts:
            case ['class', release_id, 'receipts']:
                payload = (self.read_body() if self.headers.get_content_type() == 'application/json'
                           else self.uploaded_file('receipt'))
                self._status(receive_receipt(self.store, release_id, payload))
            case ['class', release_id, 'issue']:
                self._booklet(issue_booklet(self.store, release_id))
            case ['lookup']:
                request = fields(self.object_input(), 'booklet_id', '册号查询')
                self._booklet(get_booklet(self.store, identifier(request['booklet_id'], '册号')))
            case _:
                raise Problem(404, '讲评入口不存在')

    def _status(self, status):
        self.answer(status, status['title'] + ' · 收件', render_receipt_status(status))

    def _booklet(self, booklet):
        self.answer(booklet.to_dict(), '课堂讲评册', render_booklet(booklet))


def serve_feedback(store, port=0):
    return local_server(FeedbackHandler, store, port)


if __name__ == '__main__':
    raise SystemExit(workbench_main('摄影讲评台', 'register', ReceiptStore, register_release_manifest, serve_feedback))
