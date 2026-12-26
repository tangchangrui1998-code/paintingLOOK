# 商机雷达开发指南

## 数据流

```text
定时任务 / radar.py / 本机页面
            ↓
      backend/pipeline.py
      ├─ 公开源 → leads、runs 和 data/scout
      ├─ 索引   → 观察及原文版本 ← intel、收入案例
      ├─ 导出   → reports/index.html 和日报所用的 JSON
      └─ 初筛   → 可发送的公开字段 → 已启用的模型渠道 → 校验 → 模型记录

审阅中心 ← 本机 HTTP API → SQLite ← CLI 审阅
                            ├─ 用户意见
                            └─ Codex 意见
```

原始资料、模型提炼、个人意见与最终日报分别保存。审阅队列按条件分页。研究与验证页面按需读取本机资料，旧看板仍可单独离线阅读。抓取和分析不依赖打开浏览器。每日 09:00 的触发器仍在本机 Codex，见 [MONITOR.md](MONITOR.md)。

| 路径 | 责任 |
|---|---|
| [radar.py](radar.py)、[serve.py](serve.py) | 稳定的命令行入口。启动参数分别在 backend/cli.py 和 backend/web/server.py |
| [backend/collectors](backend/collectors) | 各来源适配、并行拉取、日期边界、按来源记录成功或失败、GitHub 定日样本 |
| [backend/pipeline.py](backend/pipeline.py) | CLI 和 HTTP 的任务编排、跨进程互斥、状态及失败恢复 |
| [backend/database.py](backend/database.py)、[backend/store](backend/store) | 备份、升级、证据映射、分页、按版本追加审阅与初筛历史 |
| [backend/config.py](backend/config.py) | 本机渠道、验证和启用。每批固定一份配置，工作台和命令行共用配置校验及虚构样本测试 |
| [backend/ai](backend/ai) | 出站许可和敏感字段检查、模型调用、重试与结果校验 |
| [backend/web](backend/web) | 仅回环地址的服务，固定资源路由、输入检查和 JSON API |
| [frontend/src](frontend/src) | Vue 3 + TypeScript 工作台。navigation.ts 维护导航与地址，useTasks.ts 监视任务，useReviews.ts 管理草稿，WorkspacePages.vue 负责资料加载和子页缓存 |
| [backend/reports](backend/reports)、[frontend/legacy](frontend/legacy) | 研报及旧看板生成，保留原 URL 和浏览器存储键 |

## 总览、去重与排序

工作台根路径和 `#overview` 显示 [商机总览](frontend/src/overview/Overview.vue)。`GET /api/overview?domain=all&days=30` 在一次只读事务中计算，窗口可选 7、30、90 天，含北京时间当天。仅投影代表证据、统计与核查建议。原始观察表、笔记和旧版导出格式保持不变。切换领域或日期会取消早先的请求，返回页面后重新读取。新模板生成的旧版看板用 `#review` 直达审阅中心。

- [overview.py](backend/store/overview.py) 复用工作台领域判断，按窗口内的资料日期取样。主机名忽略大小写、路径去掉尾斜杠，保留查询和锚点。相同链接优先保留手动分类，其次归档需求，再选日期和编号较新的记录。选出代表后排除暂不跟进，再按领域过滤。这样同一条链接不会跨领域重复累加。
- [signals.py](backend/signals.py) 按领域匹配中英文任务关键词。每条线索只进入首个匹配主题，合并重复正文和同一讨论。HN 缺少原帖编号时用相同标题近似识别同一讨论，评论用正文匹配。每组至少两条代表证据。同一 GitHub 仓库同一天出现多条报告，仍保留不同链接，计分时合并。题目、核查问题和限制来自本地规则。
- 重复出现每条 6 分，最高 30。第二个平台起各加 8 分，最高 15。受阻关键词每条 10 分，最高 20。归档的支出或付费意愿标签、已有初筛中经校验的支出自述每条 10 分，最高 20。近 7 天每条 5 分，最高 15。未核实的单纯报价不加分。分数只用于核查排序，不写入数据库。
- 证据跳转沿用 `viewReview` 校验原文版本。实验只保存建议追问与对应的证据快照，不复制分数和原文摘录。主题键在不同窗口中稳定，认定已关联仍须逐条匹配证据。
- [审阅和初筛队列](backend/store/__init__.py) 在筛选后、分页前使用 SQLite 窗口函数按日期和类型轮转。同日议题、讨论各两份，其余类型各一份。初筛把超过批次上限五分之一（向下取整）的仓库排到其他待筛记录之后。到期重试保留原先的独立名额。

回归覆盖 [主题规则](tests/test_signals.py)、[总览接口](tests/test_overview.py)、[队列分配](tests/test_queue_balance.py) 和 [工作台交互](tests/overview.cjs)。浏览器用例由 `node tests/test_workbench.cjs` 一并运行。

## 速报、费用和实验复盘

[速报](frontend/src/overview/Digest.vue)、[费用线索](frontend/src/overview/Payments.vue) 和主题排行共用一次总览查询。切换子页沿用领域和时段。服务版本由 `/health` 标记，本轮为 13。旧服务没有费用投影时提示重启。

- 本期和上期分别执行链接去重。组内 `previous` 包括上期单条匹配，缺少领域样本时返回 null。两期的领域候选总量另存于 `domain_total` 和 `previous_domain_total`。每条证据的 `payment` 取空串、expense、intent 或 reported。顶层 `payment_ids` 包含尚未成组的单条线索，因此代表证据数量须按各组编号取并集。
- [入选与下载](frontend/src/overview/insights.ts) 按费用、跨来源和绝对数量增加依次各选一项，去重后优先补齐领域，再按原排行补足五项。文本下载只选用固定规则与公开链接，不序列化工作台状态。近期已有模型输出里的替代方案需再次过滤占位和隐私内容，展示上限 140 字。
- 实验可选的 `plan` 随原实验笔记保存。前端 [experimentPlan.ts](frontend/src/discovery/experimentPlan.ts) 与后端 [notebooks.py](backend/notebooks.py) 校验目标、日期和按日递增的唯一记录。以状态接口的北京时间日期判断到期。已复盘时锁定进展，撤回后可更正。实验总数不纳入主题打分。
- [采集健康](backend/coverage.py) 通过 `GET /api/runs` 的 `coverage` 读取各来源与领域的最近尝试和最近成功，仅解析采集器约定的诊断标记。全域回执适用于单领域，单领域回执不当作全域成功。缺失领域的历史回执仅在来源最近一次中使用，原始错误信息不会传到页面。

## 本机需求监测

[监测页](frontend/src/monitor/MonitorPage.vue) 用 `#monitor?rule=<id>` 选择已保存的项目。名称、关键词和已读版本不放进地址。没有规则时，进入监测页才查询示例。示例不写笔记，也不计入侧栏未读。

- [匹配接口](backend/monitor.py) 使用受同源校验保护的 `POST /api/monitor`，限 256 KiB。请求只含 `days` 和 1 至 30 条规则的 `id`、`domain`、`topic`、`include`、`exclude`。一次 SQLite 只读事务内分别计算相邻两个等长时段。每期复用总览的候选与链接去重。上期有该领域候选时才设置 `previous_available`，用来区分零命中和无样本。
- 主题使用总览的稳定键和分组，允许单条证据。失效主题返回 `missing`，仍能恢复或移除。自定义关键词先做 NFKC、大小写折叠和空白归一化，再按字面量和 ASCII 单词边界匹配。标题、摘录和已有摘要分别搜索，不拼接跨字段短语。忽略归档模板中的费用标签。每条结果按输入顺序最多返回三个命中词。多条规则共用一份本期证据表，上期只返回计数和可用性。
- [前端状态](frontend/src/monitor/rules.ts) 按规则条件、时段和数据版本刷新，取消过期请求。已读和名称变化只更新本机笔记。刷新失败时标明旧数据，重试期间禁止修改旧结果的已读状态。审阅按版本定位，关联机会以证据领域为准。
- [监测笔记](frontend/src/monitor/schema.ts) 用 `private_notebooks` 的 `monitors` 类别保存，每项独立保留最近 3,000 个 `evidence.fingerprint` 值。与其他笔记共用版本检查、导出、按类别恢复和撤销。采集、模型和报告路径不读取这些规则。

回归包括 [匹配与接口](tests/test_monitor.py)、[笔记验证与冲突](tests/test_notebooks.py)、[工作台交互](tests/monitor.cjs) 以及 [临时数据库与独立浏览器](tests/test_local_notebooks.cjs)。

## 竞品档案与需求证据

[竞品对照](frontend/src/comparison/Comparison.vue) 独立请求 `GET /api/comparison?domain=all`，可选传 `observation` 定位审阅中的证据。页面片段保留证据版本，读取详情后再核对标识、版本和原文链接。按需翻译和已有初筛分开展示。标注只在组件中暂存，重新读取后只保留仍关联的相同版本，切换领域时清空。确认创建实验时复用已有实验存储和备份。

- [comparison.py](backend/store/comparison.py) 按名称和日期读取 `intel/products/*.jsonl`，跳过未来记录。相邻快照分别比较价格、功能、反馈和替代方案，保留前后日期和来源。索引版本与档案一致时才生成审阅入口。档案校验失败返回 503。
- 需求候选复用总览的链接去重、领域和阶段筛选，覆盖截至当天的资料。按反馈链接、产品链接、同一 GitHub 仓库、名称提及排序，再按日期及编号降序取每款前 40 条。指定的观察仅在符合匹配条件时可替换第 40 条。关联依据不使用私人笔记或生成的摘要。
- [后端测试](tests/test_comparison.py) 覆盖快照变化、匹配和过滤。[浏览器测试](tests/comparison.cjs) 覆盖审阅往返、按需翻译、旧版本、手动反证与实验保存。

## 公开查询与私人监测

[规则编辑器](frontend/src/components/PublicQueries.vue) 展开时通过同源保护的 `POST /api/settings/queries` 读取。read 与 preview 只读本机文件，预览与实际 GitHub 议题请求共用查询构造函数。save 和 reset 分别保存和还原单个领域。损坏时只有 repair 可用默认值覆盖全部领域。写入与采集共用运行锁，检查版本后原子替换 `data/public-queries.json`。版本过期或运行锁冲突返回 409。

[public_queries.py](backend/collectors/public_queries.py) 只接受七个固定领域的仓库名、议题词和 Hacker News 评论词。缺少文件沿用内置规则，文件损坏则在启动外部请求前中止采集。每次采集读取一份规则，只传给启用的对应采集器。端点、请求上限、独立仓库发现、Product Hunt 和本机分类逻辑保持不变。监测笔记和公开查询文件各自独立。回归覆盖[模拟来源](tests/test_public_queries.py)、[编辑与预览](tests/public_queries.cjs)、[本机 HTTP 读写和冲突](tests/test_local_notebooks.cjs)。

## 海外社区 RSS

- [forums.py](backend/collectors/forums.py) 按[公开 Discourse RSS 格式](https://meta.discourse.org/t/finding-discourse-rss-feeds/264134)读取固定订阅。七个来源分别指定站点、领域和允许的栏目。每次每站一个请求，最多读取 2 MB、检查 30 个主题。不跟随重定向、分页、正文外链或附件。按 pubDate 过滤，忽略置顶、归档和范围外的栏目。清除引用、代码块和互动计数，检查常见敏感内容。保留关闭状态，供今日精选过滤。
- [feeds.py](backend/collectors/feeds.py) 将启用来源与任务领域取交集。未配置和仅含领域的旧配置继续使用三个原有来源。保存和启动时检查范围，避免生成无适用来源的任务。设置接口及运行记录的 coverage 返回可选的 forums 列表。状态接口的 collect_domains 供工作台判断手动采集范围，显式传入领域的工作区响应包含 forum_sources。
- 论坛链接按 `https://站点/t/主题编号` 入库，核对来源与主机。手工归档中带标题的同主题链接共用去重键。楼层、查询参数和锚点单独处理。论坛线索归为「公开讨论」，保留手动分类，禁止进入初筛队列。原始讨论和社区回执只随本机报告生成。在旧版镜像中保留人工整理的资料。
- 每站单独记录结果。空订阅或失效页面返回失败，单条异常可跳过并计数。遇到 HTTP 429 或带 Retry-After 的 503 时，把下次可请求时间写入本机运行记录，重启后仍有效。支持秒数和 HTTP 日期，最短等待一分钟，429 无有效时间时等十五分钟。冷却期内再次运行只跳过对应站点，其他来源继续，不会自动补跑。
- [解析与限流](tests/test_forums.py)、[真实任务与临时数据库](tests/test_forums_pipeline.py)、[入库和镜像隔离](tests/test_forum_evidence.py)、[工作台](tests/forum_sources.cjs) 及[双窗口设置回读](tests/test_local_notebooks.cjs)均使用固定样本，可离线回归。

## 页面和接口

- `/app/` 中的主导航只挂载一次。子页面使用 URL 片段，日报日期、需求类别和付费口径可作为片段参数。侧栏高亮跟随父菜单，移动端抽屉关闭后将焦点还给导航按钮。
- 审阅中心读取 `GET /api/observations` 及单条详情，向 `POST /api/observations/{id}/review` 提交原文版本和意见。运行记录使用 `GET /api/runs`。所有模块共享 `GET /api/status` 和 `POST /api/run`。
- `POST /api/settings/model` 经本机同源校验后，支持 read、draft、test、enable、disable。设置页可读取渠道地址，接口不返回密钥。只有 test 接受新密钥，向确认的 HTTPS 渠道发送一次虚构样本。测试通过后，服务在内存中保留对应配置至多 5 分钟供确认，enable 只接受一次性凭证。替换配置、重新测试或重启服务后须重新验证。常规状态和任务接口不传渠道地址或密钥。
- `GET /api/settings/collection` 读取本机默认领域、来源、回看天数和初筛上限。POST 只接受预设领域、来源和合法整数范围，原子更新 `data/focus.json`。保存时和任务共用写锁。文件损坏时禁止启动采集和初筛，设置页显示默认值以供修复。
- 审阅列表支持同时传入 source 和 domain，先筛选再分页。observation_domains 通过稳定的观察编号关联自动和手动分类，分类变更独立于内容版本与审阅记录。向 `POST /api/observations/{id}/domain` 传 domain 和 revision，空字符串清除手动指定，版本过期返回 409。状态接口的 domain_counts 是全库统计，队列 stage_counts 按当前领域计算。
- `GET /api/status` 的 focus_domain 来自本机 `data/focus.json`。工作台向 `POST /api/run` 发送 `{"action":"collect","domain":"文档与数据"}` 时，指定领域仅用于这次采集和随后的初筛。允许七个采集领域及 `all`。未传 domain 时按本机关注范围运行，单独的 analyze 不接收 domain。采集器按领域和公开规则缩小查询，初筛候选与失败重试复用审阅库的有效分类，在批量上限前筛选。页面切换领域不写本机配置，离线索引仍包含所有领域。
- `GET /api/workspace?domain=领域名` 按来源和主题筛选。顶层明确标注 domain 且所有条目都属于该领域的日报保留全文，其他日报显示本领域摘录，周报正文保留在全部领域。显式请求 domain=all 时还会提供实验来源默认领域。无参数接口保留旧快照格式。领域覆盖、实验标签及个人讨论不进入镜像。今日精选按发布时间判断讨论是否在 24 小时内，采集时间单独显示。run_scopes 按运行编号记录采集领域。没有关联的历史运行只在全局统计中显示。
- `GET /api/repo-cases` 读取本机开源案例。对应 POST 只接受数字仓库 ID 和 flag、unflag、request、cancel 操作。新收藏从最近公开样本取值。Codex 通过 [repo_cases.py](backend/repo_cases.py) 查看队列并在查证后写入案例。
- `GET /api/outreach` 从本机清单中过滤超时和已有跟踪的讨论，并提供原帖、目标与跟踪编号的映射。待回复清单按核对时间保留 24 小时。由 [handoff.py](backend/handoff.py) 负责写入待回复清单及登记核实后的本人评论。不会解析短链、登录或代发。两份清单均独立于日报和镜像。
- `GET /api/workspace` 从现有资料、SQLite 近 90 天原始线索和快照组成研究数据。首次访问相关模块时读取，任务完成后更新，失败时保留已载入内容并提供重试。与离线导出共享取数逻辑，读取不会重新采集、渲染或发布。单份日报解析失败时，工作区在 skipped_reviews 返回异常日期，离线渲染保留上次完整快照。实验和匿名跟进单独加载，不包含在这份响应中。
- `POST /api/notebooks` 仅限同源本机工作台。启动时 read 读取私人笔记，save 按类别和版本号在一次事务里写入，冲突返回 409。restore 写入前留存一份受影响类别的副本，previous 只读上次副本。请求上限 12 MiB，全部类别的紧凑 JSON 合计上限 10 MiB。数据存于 private_notebooks，避免进入模型和报告。
- `frontend/src/notebooks.ts` 在挂载工作台前导入缺失类别，保留原 localStorage 副本。提交队列串行写入，刷新中断时使用 sessionStorage 临时保存尚未提交的批次，版本不匹配时保留导出选项。实验和关联机会使用稳定 ID。同一操作提交的机会与实验共用事务，独立类别分开保存。证据快照按 identity、内容指纹、修订版本及原文标题和 URL 重新核对，无法验证的编号降级为 archivedObservation。
- `GET /api/replies/summary` 仅返回未读标识和异常文件数。`GET /api/replies` 在「我的回复」中读取专用私有记录。`POST /api/replies` 使用同源校验和固定操作，只有 check 会访问 Reddit 公开评论。CLI 日检和页面写入共用 [watches.py](backend/watches.py) 的文件锁和原子替换。seen_reply_urls 用于采集去重，read_keys 用于人工已读，两者独立。
- 本机 Codex 按 [MONITOR.md](MONITOR.md) 调用 [reply_review.py](backend/reply_review.py)。`scan` 保存匿名查询结果，Codex 按 `needs_browser` 只读核查公开页面，`save` 校验目标、分支及评论数并合并回读，`report` 从看板同一份本机记录汇总北京时间当日首次发现的回复。浏览器复核由定时任务执行。服务和 CLI 不访问浏览器登录信息。重复核查保留已有内容、首次发现时间与已读状态。
- `GET /validation` 只读本机快照。产品验证中的「同步数据」单独调用 `POST /validation` 读取远程汇总。侧栏切换不会触发远程同步。看板与 report.sql 以北京时间近 30 个自然日的有效访问会话统计演示漏斗，缺少访问的会话单列为 orphan_sessions。

## 运行约定

- `collect` 按来源落库，生成本机快照，再处理新资料和到期失败。CLI 等待批次完成。工作台收到 HTTP 202 后轮询状态。原看板的拉取按钮在快照完成后返回，模型可在后台继续。
- `index` 只用本机数据重建观察和普通快照。`render` 还会在有当天研判时更新旧镜像文件。它们均不上传。`analyze` 只读待处理的当前版本并写模型结果。
- `data/run.lock` 在命令行和网页之间互斥。每个请求使用独立连接，等待远端服务时不保留写事务。中断后重新启动会标记未完成的任务，已写入的证据和结果保留。用户可在采集时审阅。审阅更新同时核对原文版本与当前用户的 review_version，领域更改另查 manual_version。不一致时返回 HTTP 409，需复核后再提交。
- 数据库键以原文 URL、仓库 ID 或研究对象名区分。相同的 URL 可同时是原始线索和经核查的需求，不能把观察总数当独立用户数。热度变化留在每日快照，新版内容产生独立初筛。查看 [schema.sql](backend/store/schema.sql)。
- 用户和 Codex 有独立的追加记录。阶段统计以用户最近一次选择为准，旧版意见会有标记。浏览器只能写用户意见。CLI 明确指定审阅者，依赖本机使用者诚信，不提供多人身份认证。
- 服务器只绑定 127.0.0.1。不要对公网转发端口。不要上传整个 data 或 reports 目录。数据库、API Key 文件和原看板浏览器笔记未加密。旧版离线文件和本机 HTTP 的浏览器存储相互独立。离线文件需要导出，再在工作台设置中恢复。

## 扩展与检查

1. 添加新公开源时，在 [sources.py](backend/collectors/sources.py) 注册接收 UTC 起点的函数，返回记录列表和采样说明。每条记录依次包括 HTTPS 链接、带时区的时间、标题、摘要和状态。未知来源默认只留在本机。
2. 确定允许初筛后，再在 [evidence.py](backend/store/evidence.py) 中限定主机和类型，在 [policy.py](backend/ai/policy.py) 中明确允许的组合。只传来源、类型、限长标题、摘要。不要传整条观察。先补拦截、错误和重复采集测试。
3. 调整模型时保留 `configured()` 和 `analyze(fields, provider=...)` 接口，升级模板版本，记录模型和版本。不要由模型修改阶段、生成伪造访谈或触发外部行动。既有成功结果不因改模板自动重跑。
4. 修改数据结构先补旧库迁移和重复执行测试。服务关闭后可在一个独立目录用备份副本演练恢复。不要直接覆盖在线数据库。数据库之外的 intel、reviews、data/scout、跟踪 JSON 和未迁入的旧版浏览器副本仍需单独备份。

## 回归

在 opportunity-radar 目录运行 [check.py](check.py)。默认依次执行后端、类型检查与正式构建、翻译、工作台、临时笔记库和四组旧版页面测试。任一步失败都会显示命令并停止。构建会更新本机的 frontend/dist。旧版索引和页面只在临时副本里生成，不覆盖现用数据库和报告。临时副本用 Git 枚举所需的源码、研报和测试样本。

```sh
python3 -B check.py --dry-run
python3 -B check.py
python3 -B check.py --only python build workbench notebooks
python3 -B check.py --only translation legacy
```

回归入口不安装依赖。需要已安装的前端依赖、npm、Node、Playwright 与匹配的 Chromium。只跑 workbench 或 notebooks 时复用上次构建。翻译测试需要能运行 `--experimental-strip-types` 的 Node，可用 `RADAR_NODE22` 指定。独立安装的 Playwright 可通过 `NODE_PATH` 和 `PLAYWRIGHT_BROWSERS_PATH` 指定模块目录和浏览器目录。

本机还可在 Git 忽略的 `.test-tools/` 下提供 `node22`、`node_modules/playwright` 和 `browsers/`。显式环境变量优先。迁移 Mac 或清理本机运行环境后需重新准备这些依赖。Python 集成测试使用虚构数据、临时 SQLite 和本机随机端口，模型和公开源均用模拟响应。

单独验证跨接口流程可运行 `python3 -B -m unittest tests.test_workflow`。如需手动走查，构建前端后运行 `python3 -B -m tests.test_workflow --browser`，打开终端输出的随机端口地址。临时环境使用虚构采集、模型响应及预约数据，测试时不要打开外部原文或官网。按 Ctrl+C 停止后临时数据库及其中的测试笔记自动清理。

开发时先运行 `python3 -B serve.py`，再在 frontend 目录运行 `pnpm dev`，访问 http://127.0.0.1:5173/app/ 。开发服务把 API 代理到 8769，连接同一本机库。测试审阅写入应使用临时库。
