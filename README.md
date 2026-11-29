# 桥东社区摄影课堂

教师课前录入课堂图面和拍摄说明，以匿名预览核对图面，选定确切的照片修订，写好判读题并发布。盲评席用匿名单受理实答，示范席用具名单出示拍摄说明。讲评台收两席原执、列欠件，齐件后签册。教师可以凭原号查回当时的分项结果和实际出示内容。

## 回归与演示

在仓库根目录用 Python 3.11 运行。项目依赖 Python 标准库及其 SQLite 支持。

```sh
python3 -B check_project.py
python3 -B -m tests.test_workflow
```

第一条是物化环境提供的完整回归入口。第二条通过真实环回 HTTP 办理样例、下载原执、上传签册并重开查册，在测试临时目录中保存库和交接文件。样例的亮度实答 B1 不等于接受码 B10，构图实答 C2 命中。课堂讲评按冻结题序显示这两项，并列出原片 08 的固定说明。命令在业务断言失败时退出非零。

## 浏览器办理

在空的本地工作目录路径上准备样例。以下命令均从仓库根目录运行，样例及运行产生的文件留在项目内。`prepare-sample` 走普通录入、备课、发布和导出入口，每次显式执行都会录入新的修订并发布一课。

```sh
mkdir -p classroom-run
python3 -B -m course.release --db classroom-run/office.sqlite prepare-sample samples/classroom.json classroom-run/materials
```

命令输出发行号及三个材料路径。将下列命令中的 `<发行号>` 替换为该值再执行。

```sh
python3 -B -m review.pages --db classroom-run/review.sqlite import classroom-run/materials/<发行号>.review.blind-lin.json
python3 -B -m demo.pages --db classroom-run/demo.sqlite import classroom-run/materials/<发行号>.demo.show-lin.json
python3 -B -m feedback.pages --db classroom-run/feedback.sqlite register classroom-run/materials/<发行号>.manifest.json
```

在三个终端各运行一个工作台，用浏览器打开各命令打印的环回地址。两席办理只使用已装入的本地材料，讲评台可晚些启动。

```sh
python3 -B -m review.pages --db classroom-run/review.sqlite serve --port 8761
python3 -B -m demo.pages --db classroom-run/demo.sqlite serve --port 8762
python3 -B -m feedback.pages --db classroom-run/feedback.sqlite serve --port 8763
```

1. 在盲评席打开 A01，选 B1 和 C2 并提交，下载原执。在示范席选择 08，查看正文与图片并下载示范原执。
2. 在讲评台选择同一发行，先上传一份原执，查看具体欠项。再上传另一份并签册。
3. 关闭再启动讲评台，在首页输入原册号。册内的原片、原执、题序和实显说明保持签出时的内容。

## 录入、课稿与材料

`course.release` 提供 `record-photo PHOTO FILE NOTES`、`preview PHOTO REVISION`、`save-draft FILE`、`release-course COURSE`、`close-guard RELEASE PARTICIPANT PHOTO_ID DIRECTORY`、`export RELEASE DIRECTORY`。均需先给出 `--db`。照片文件接受最多 1 MiB 的 PNG，支持每边最多 1024 像素的 8 位非交错灰度或真彩图面，可带透明通道。样例的 `.b64` 文件是同样的 PNG 字节经 Base64 存储。教师应在录入前准备好可匿名使用的可见图面。录入校验像素流并去除可省略的附加块。匿名预览返回图面媒体类型和 Base64，盲评材料只包含匿名片、参与者及冻结题目，网页作答前显示题目和候选项。

`save-draft` 读入一个含 `course_id`、`title`、`photos`、`assignments` 的 JSON 对象，可另带 `guards` 列表。题目和分席安排的格式见 `samples/classroom.json`；同片保护的格式与关闭方式见 `SAME-FRAME.md`。正式课稿的每张照片还需明确正整数 `revision`。原片号、席单号、课稿号、参与者编号、题号和选项码使用字母、数字、连字符或下划线，首字符使用字母或数字，最长 96 字符。发布检查照片修订、题目、可接受选项、席别、事项范围及同片保护后，一次写入完整发行和分席材料。新录入的修订由教师明确选入后才用于新课。

工作台重复启动保留课稿、发行、已领单、同片截止通知和正式原执。同一材料重投按重复处理，同发行同席单内容冲突则拒绝。一个办理项只形成一条原执。办理号在本席库中绑定原请求，同号同参可复领，异参返回 409。盲评按冻结题序输出，每题须恰好有一个候选码，实答传输顺序可以不同。讲评按固定事项核收。重复原据只计一次，办理项已被不同原执覆盖时拒绝收件。正式册号对应持久化的签出视图。同片保护关闭后，迟到首交返回 409，演示席未装入截止通知前不揭示同片拍摄说明。

## HTTP 契约

三个工作台绑定 IPv4 环回。首页列出已装入或登记的材料。业务响应默认 HTML，设置 `Accept: application/json` 可读取同一办理结果。JSON 提交使用 `Content-Type: application/json`。

| 工作台 | 入口 | 输入及结果 |
| --- | --- | --- |
| 盲评 | `GET /review/{release}/{packet}/{alias}` | 本地匿名表单或已交/已关闭状态，带同片保护关闭依据。匿名图面从 `/image/{release}/{packet}/{alias}` 取用。 |
| 盲评 | `POST /review/{release}/{packet}/{alias}` | JSON 含 `operation` 和 `answers`，其中 `answers` 为 `[题号, 选项码]` 对的列表。网页表单用 `operation` 和每题的 `answer.{题号}`。首交资格关闭后的首次提交返回 409 且不留原执。 |
| 盲评 | `GET /review-receipts/{operation}` | 复领原结果，追加 `/download` 下载原执文件。 |
| 盲评 | `GET /closure-report/{release}/{packet}/{item}` | 资格关闭后按席单坐标出具同片关闭报告，追加 `/download` 下载。 |
| 示范 | `GET` 或 `POST /demo/{release}/{packet}` | GET 列本单事项及 `待办`/`可揭示`/`已出示` 状态与依据，POST 接收 `item` 和 `operation`，仅在可揭示时出示已保存的正文。 |
| 示范 | `GET /presentation/{operation}` | 复领出示结果，追加 `/image` 取图面或 `/download` 下载原执。 |
| 讲评 | `GET /class/{release}` | 已收件数、欠项、待核及闭卷未交。 |
| 讲评 | `POST /class/{release}/receipts` | 直接发送原执或同片关闭报告 JSON，或用 multipart 字段 `receipt` 上传文件。 |
| 讲评 | `POST /class/{release}/issue` | 齐件签册，已签时领取原册。 |
| 讲评 | `GET /booklets/{booklet_id}` | 按册号查签出内容。 |

无效作答、图面、资料或同片截止通知格式返回 422。错席、错片、同号异参、串课、原执冲突、欠件或待核签册、向讲评台提交同片截止通知返回 409。未知查阅原号返回 404。馆务录入和发行的 Python 入口使用相同业务状态码，命令行将错误转换为非零退出。分席单及原执通过本机可信文件交接，持有相应库和文件的助教按各自角色办理。
