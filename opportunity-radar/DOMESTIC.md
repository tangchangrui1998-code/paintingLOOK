# 国内信源（DSH 导入）

海外公开源仍可照常采集。小红书、知乎、闲鱼没有可直接调用的公开接口，读取、搜索、翻页由 **DeepSeek Harness（DSH）** 在已登录的浏览器里完成。Python 侧只接收 DSH 写出的 JSON：校验、入库、进入审阅中心。它不抓平台、不登录、不代发。

## 一条命令

```sh
python3 -B radar.py ingest --file data/dsh/2026-12-24.json
python3 -B radar.py ingest --file -        # 从标准输入读
```

导入会自动执行一次 `index`：写入 observations，生成 `reports/index.html` 和看板快照。「运行记录」里是「国内信源导入」，每个平台的最近结果进「最近采集」。退出码：`0` 成功，`1` 文件或校验错误，`2` 任务部分失败。

## JSON 格式

顶层可以是数组、`{"items":[...]}`，或每行一条的 JSONL。一次 1–300 条、文件不超过 2 MB。

| 字段 | 必填 | 说明 |
|---|---|---|
| `platform` | 是 | `小红书`、`知乎`、`闲鱼` |
| `url` | 是 | HTTPS 原文链接，域名必须属于该平台 |
| `title` | 是 | 标题，≤300 字 |
| `excerpt` | 是 | 原文摘录或中文摘要，≤900 字；导入时会追加一行采集记录 |
| `published_at` | 否 | `YYYY-MM-DD` 或带时区的 ISO 时间；省略时沿用已有日期，新条目取导入日 |
| `query` | 否 | 检索词，≤100 字 |
| `metrics` | 否 | 非负整数：`likes` 赞、`collects` 藏、`comments` 评、`views` 浏览、`wants` 想要、`shares` 转 |
| `tags` | 否 | 最多 10 个，每个 ≤30 字 |

- 多余字段、未知平台、非 HTTPS、域名不符、空标题/摘录、非整数指标等会让**整份文件被拒绝**，并指出第几条。
- 同一 `url` 再次导入只更新标题/摘录，不新增观察；文字变了下次索引产生新版本，旧审阅意见保留。
- 导入后 `source` 是平台名；`kind`：小红书/知乎为「平台讨论」，闲鱼为「交易信号」。摘要末尾带一行 `采集记录 · 检索：… · 赞 … · 藏 … · 标签：…`。
- 国内信源当前**不进入模型初筛**（`ai_status=excluded`），人工审阅照常；要开启需同步扩 `backend/ai/policy.py` 的 `ALLOWED_KINDS` 和对应测试。

### 示例

```json
[
  {
    "platform": "小红书",
    "url": "https://www.xiaohongshu.com/search_result/6ab4c0fe0000000018013b8f?xsec_token=…",
    "title": "AI 视频接单报价",
    "excerpt": "15 秒内 100 元/条，30 秒内 200 元/条……",
    "published_at": "2026-09-24",
    "query": "AI视频 接单",
    "metrics": {"likes": 106, "collects": 87, "comments": 191},
    "tags": ["AI视频", "AI短剧"]
  },
  {
    "platform": "闲鱼",
    "url": "https://www.goofish.com/item?id=1044690701501",
    "title": "帮做视频，什么视频都能做",
    "excerpt": "¥1 包邮，724 人想要，2865 浏览。",
    "query": "AI视频代做",
    "metrics": {"wants": 724, "views": 2865}
  }
]
```

## DSH 操作手顺（2026-12-24 实测）

1. **登录一次**：DSH 浏览器里登录小红书、知乎、闲鱼；登录态保留在浏览器配置里。
2. **搜索并切「最新」**：小红书「筛选」→「最新」；知乎「筛选」→「最新发布」；闲鱼能搜，但「综合/新降价/新发布」下拉脚本这次没点开，需要再调手顺（手动可点）。
3. **打开 3–5 条结果抽取**：标题、正文摘录、发布时间/属地、赞/藏/评/浏览/想要、标签、评论。
   - 小红书：搜索结果的链接**必须保留 `xsec_token`**；评论区懒加载，要滚动；正文可能带「可能含AI生成内容」。
   - 知乎：详情页评论默认显示「暂无评论」，点「N 条评论」后才加载。
   - 闲鱼：详情页异步渲染约 15 秒才出内容；详情页能拿到浏览数、卖家成交/好评率、工期、计价方式。
4. **时间换算**：相对时间（「4 小时前」「昨天 20:40」）按抓取时刻换算成 `YYYY-MM-DD` 或带时区的 ISO；不知道就省略。
5. **写文件并导入**：把结果写进 JSON，执行 `python3 -B radar.py ingest --file <文件>`，再把结果告诉用户。
6. **边界**：不代发帖/回帖/私信；不绕验证码；登录失效就请用户重新登录；只读登录态下正常可见的页面。

## 关键词轮换（种子）

按 **场景 × 意图** 轮换，每次检索都写进 `query`：

- **场景**：AI 短片、AI 漫剧、短剧、口播/数字人、电商商品视频、宣传片/广告片、分镜、首尾帧、角色一致性、剪辑、字幕
- **工具**：可灵、即梦、海螺、Vidu、通义万相、清影、混元、剪映、ComfyUI、RunningHub、LiblibAI、吐司、LoRA
- **痛点/求助**：翻车、崩坏、闪烁、音画不同步、额度不够、排队、显存、抽卡、求带、有偿求、有没有大佬
- **交易**：接单、代做、代生成、报价、多少钱、预算、成本、变现、副业、起号、商单
- **学习**：教程、工作流、提示词、模板、拆解、案例、训练营、陪跑、社群

每个 P0 平台每天 2–3 组词；例如今天「AI 短片 × 一致性」+「AI 视频 × 报价」，明天「口播/数字人」+「ComfyUI × 工作流」。每周做一次全场景扫。

## 已知限制（本阶段）

- 小红书同一条笔记的 `xsec_token` 不同会按不同 URL 算两条；暂未按 note id 去重。
- 国内信源暂不参与模型初筛。
- 「国内采集」的触发与定时任务还在 DSH 对话侧，工作台里还没有对应按钮。

## 知乎 / 小红书：发帖、回帖与登记

工作台「验证与获客 → 国内获客」有两页，和原项目的 Reddit 发帖/回复一样：**复制 ≠ 发布**，页面不自动发帖，不传草稿。

- **知乎 · 小红书发帖**：内置 6 个从已核实素材整理的推荐选题（3 个知乎文章 + 3 个小红书笔记），可新建草稿、编辑、改平台（知乎：文章/回答；小红书：笔记）。本地校验：小红书标题 ≤20 字、正文 ≤1000 字、标签 ≤10 个；知乎标题 ≤100 字、正文 ≤10000 字；知乎回答必须填 `https://www.zhihu.com/question/<id>` 形式的问题链接。草稿自动保存在当前浏览器（`radar.cn.posts.v1`）。
- 「去知乎发布」打开 `https://zhuanlan.zhihu.com/write`（回答则打开问题链接）；「去小红书发布」打开 `https://creator.xiaohongshu.com/publish/publish?source=official`。只打开页面，不发送草稿。
- **发布后登记**：填永久链接 + 发布日期。后端校验平台、域名/HTTPS、类型与长度，写入本机 SQLite 的 `cn_published`；同一链接重复登记只更新。登记后进入后续跟踪。
- **知乎 · 小红书回帖**：DSH 读完目标后，按下面的 JSON 交来源；页面展示对方原话、核对时间和针对性中文草稿，可复制、打开原文，再登记你发出的那条评论/回答。同一个 `target` 登记过后自动标为「已回复」。
- 已登记列表可以删除（只删本机登记，不影响平台上的内容）。

### 回帖目标 JSON（DSH 交接）

```sh
python3 -B radar.py cn-targets --file data/cn-targets-2026-12-24.json
```

1–20 条，写入 `data/cn-outreach-picks.json`（本机私有，不进汇报/镜像）。

```json
[
  {
    "platform": "小红书",
    "target": "https://www.xiaohongshu.com/explore/<note-id>",
    "post": "可选：原帖或原问题的链接",
    "topic": "具体问题或主题（≤120 字）",
    "context": "对方原话 / 上下文（≤300 字）",
    "draft": "针对这条评论的中文回帖草稿（≤800 字）",
    "checked_at": "2026-12-24T13:20:00+08:00",
    "domain": "视频与剪辑（可选，默认）"
  }
]
```

- `platform` 仅支持 知乎、小红书；`target` / `post` 必须是同平台的 HTTPS 链接；`checked_at` 需带时区且不能晚于当前时间。
- 草稿只在本地显示、复制；留不留外链、能不能提产品由人核对，页面不会替你发布。
- 接口：`GET /api/cn-outreach` 返回 `{targets, published}`；`POST /api/cn-outreach` 接收 `{"action":"register", platform, kind, url, title, topic?, source_target?, day?}` 或 `{"action":"delete", id}`。`kind`：知乎 文章/回答/评论，小红书 笔记/评论。
- `cn_published` 与 `cn-outreach-picks.json` 只在 `data/`，不进入日报、导出或外部镜像。

## 后续跟踪（知乎 / 小红书）

「讨论跟进 → 知乎 · 小红书」列出所有登记过的发帖与回复：最近一次核查状态、互动数、回复、未读、「中文追问草稿」。顶部与「讨论跟进」标签显示未读数字；可单条、本讨论或全部标为已读。

DSH 打开登记过的页面，读评论区后把一次核查写成 JSON：

```sh
python3 -B radar.py cn-check --file data/cn-check-2026-12-25.json
```

- 支持单条、数组、`{"items":[...]}`、JSONL；一次 1–60 条。字段：
  - `url`：必须和登记时的已发布链接一致；
  - `checked_at`：带时区的 ISO 时间；
  - `status`：`ok` / `partial` / `unavailable`；
  - `metrics`：可选，`likes` 赞 / `collects` 藏 / `comments` 评 / `views` 浏览 / `shares` 转 / `wants` 想要（非负整数）；
  - `note`：可选，这次核查的说明（≤500 字）；
  - `replies`：`[{author?, text, posted_at?, url?, draft?}]`，`text` 必填（≤1000 字），`draft` 是给这条回复写的中文追问草稿（≤800 字）。
- `status` 不是 `ok` 时仍会记录这次核查（页面显示「只查到部分内容」/「暂时无法核实」），但不会加入回复。
- 回复按 `author + text + posted_at` 的指纹去重（同一发布内唯一）；新指纹插入时为未读。DSH 每次可以提交当页看到的完整回复列表，也可以只提交新增。
- 删除已登记内容会连带删除它的回复和核查记录。
- `python3 -B radar.py cn-list` 以 JSON 输出全部已登记内容、回复和最近核查，供 DSH 决定下一次该核查哪些页面。
- 接口：`GET /api/cn-tracking` 返回 `{items, unread}`；`POST /api/cn-tracking` 接受 `{"action":"read","id":<回复编号>}`、`{"action":"read","published_id":<登记编号>}` 或 `{"action":"read"}`（全部）。`/api/status` 增加 `cn_unread` 供导航徽标。

本阶段还没有自动触发 DSH 核查的定时任务、暂停/期限与系统通知；DSH 读完页面后需要自己写回。

## 闲鱼试价验证

「验证中心 → 闲鱼验证」用来挂一个**真实可交付**的服务/试用试价：

1. 在闲鱼上架后，页面右上角「＋ 登记试价宝贝」登记：宝贝链接（`https://www.goofish.com/item?id=…`）、标题、价格（元）、上架日期、试价说明（≤500 字）。同一链接重复登记只更新。
2. DSH 打开宝贝页，把公开数字写回：
   ```sh
   python3 -B radar.py xianyu-check --file data/xianyu-2026-12-25.json
   ```
   JSON 是数组、`{"items":[...]}` 或 JSONL，一次 1–60 条；每条字段：
   - `url`：已登记的宝贝链接（必须一致）；
   - `checked_at`：带时区的 ISO 时间；
   - `views` 浏览、`wants` 想要、`likes` 超赞、`comments` 留言：至少一项，非负整数；
   - `note`：可选，≤500 字（例如「登录态下读取」）。
   没有登记的链接会整份拒绝并提示。
3. **手动回填**：页面里展开「回填私信 / 成交」，填 私信 `chats`、拍下 `orders`、付款 `paid`、退款 `refunds`、实收 `revenue`（元）和备注。只有你知道这些，所以不由 DSH 采。
4. 页面展示漏斗：**浏览 → 想要 → 私信 → 拍下 → 付款 → 实收**；次行显示超赞 / 留言 / 退款。当前数字是所有快照按时间合并（每个字段取最近一次出现的值），每次快照都保留记录明细（DSH 公开快照 / 手动回填）。
5. `python3 -B radar.py xianyu-list` 以 JSON 列出全部登记与最新数字，供 DSH 决定下一轮读哪些宝贝。

接口：`GET /api/xianyu` 返回 `{items:[{…, metrics, history, updated_at}]}`；`POST /api/xianyu` 接受
`{"action":"register", url, title, price, offer?, day?}`、`{"action":"metrics", id, chats?, orders?, paid?, refunds?, revenue?, note?}` 或 `{"action":"delete", id}`。

边界：页面和 DSH 都不下单、不聊天、不代发；只读公开宝贝页上的数字。卖真服务、不刷单，遵守闲鱼对虚拟物品与服务的规则。试价、停止条件和结论仍需自己判断；数字只是行为证据，不等于市场规模。
