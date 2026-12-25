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
| [backend/domestic.py](backend/domestic.py) | DSH 国内信源交接：校验 JSON、写入 leads、按平台记运行回执（见 [DOMESTIC.md](DOMESTIC.md)） |
| [backend/cn_trials.py](backend/cn_trials.py) | `/api/cn-trials` 管理机会、来源版本、假说、关联发布与试价轮次。结算与调价在同一事务，实验结束后读取封存结果。界面见 [TrialBoard.vue](frontend/src/domestic/TrialBoard.vue) |
| [backend/dsh.py](backend/dsh.py) | `/api/dsh` 和 `dsh-tasks` 共用任务单与计划。服务每分钟检查一次，事务内复核触发时间，单个待办防止并发重复生成。界面见 [DshTasks.vue](frontend/src/domestic/DshTasks.vue) |
| [backend/cn_ids.py](backend/cn_ids.py) | 保存登记、回复、闲鱼宝贝的编号上限，避免删除后旧页面修改到另一条记录 |
| [backend/cn_outreach.py](backend/cn_outreach.py) | 国内获客：知乎/小红书回帖目标清单、已发布内容登记（本机 SQLite `cn_published`）；[frontend/src/engagement/CnPosts.vue](frontend/src/engagement/CnPosts.vue)、[CnReplies.vue](frontend/src/engagement/CnReplies.vue) |
| [backend/cn_tracking.py](backend/cn_tracking.py) | 国内后续跟踪：DSH `cn-check` 快照、回复指纹去重、未读/已读（`cn_replies`、`cn_checks`）、`cn-list`；[frontend/src/engagement/CnTracking.vue](frontend/src/engagement/CnTracking.vue) |
| [backend/xianyu.py](backend/xianyu.py) | 闲鱼试价验证：登记宝贝、DSH `xianyu-check` 公开数字、用户回填成交（`cn_xianyu_listings`、`cn_xianyu_checks`）、`xianyu-list`；[frontend/src/engagement/XianyuValidation.vue](frontend/src/engagement/XianyuValidation.vue) |
| [backend/database.py](backend/database.py)、[backend/store](backend/store) | 备份、升级、证据映射、分页、按版本追加审阅与初筛历史 |
| [backend/config.py](backend/config.py) | 本机渠道、验证和启用。每批固定一份配置，工作台和命令行共用配置校验及虚构样本测试 |
| [backend/ai](backend/ai) | 出站许可和敏感字段检查、模型调用、重试与结果校验 |
| [backend/web](backend/web) | 仅回环地址的服务，固定资源路由、输入检查和 JSON API |
| [frontend/src](frontend/src) | Vue 3 + TypeScript 工作台。navigation.ts 维护导航与地址，useTasks.ts 监视任务，useReviews.ts 管理草稿，WorkspacePages.vue 负责资料加载和子页缓存 |
| [backend/reports](backend/reports)、[frontend/legacy](frontend/legacy) | 研报及旧看板生成，保留原 URL 和浏览器存储键 |

## 页面和接口

- `/app/` 中的主导航只挂载一次。子页面使用 URL 片段，日报日期、需求类别和付费口径可作为片段参数。侧栏高亮跟随父菜单，移动端抽屉关闭后将焦点还给导航按钮。
- 审阅中心读取 `GET /api/observations` 及单条详情，向 `POST /api/observations/{id}/review` 提交原文版本和意见。运行记录使用 `GET /api/runs`。所有模块共享 `GET /api/status` 和 `POST /api/run`。
- `POST /api/settings/model` 经本机同源校验后，支持 read、draft、test、enable、disable。设置页可读取渠道地址，接口不返回密钥。只有 test 接受新密钥，向确认的 HTTPS 渠道发送一次虚构样本。测试通过后，服务在内存中保留对应配置至多 5 分钟供确认，enable 只接受一次性凭证。替换配置、重新测试或重启服务后须重新验证。常规状态和任务接口不传渠道地址或密钥。
- `GET /api/settings/collection` 读取本机默认领域、来源、回看天数和初筛上限。POST 只接受预设领域、来源和合法整数范围，原子更新 `data/focus.json`。保存时和任务共用写锁。文件损坏时禁止启动采集和初筛，设置页显示默认值以供修复。
- 审阅列表支持同时传入 source 和 domain，先筛选再分页。observation_domains 通过稳定的观察编号关联自动和手动分类，分类变更独立于内容版本与审阅记录。向 `POST /api/observations/{id}/domain` 传 domain 和 revision，空字符串清除手动指定，版本过期返回 409。状态接口的 domain_counts 是全库统计，队列 stage_counts 按当前领域计算。
- `GET /api/status` 的 focus_domain 来自本机 `data/focus.json`。工作台向 `POST /api/run` 发送 `{"action":"collect","domain":"文档与数据"}` 时，指定领域仅用于这次采集和随后的初筛。允许七个采集领域及 `all`。未传 domain 时按本机关注范围运行，单独的 analyze 不接收 domain。采集器按固定词表缩小查询，初筛候选与失败重试复用审阅库的有效分类，在批量上限前筛选。页面切换领域不写本机配置，离线索引仍包含所有领域。
- `GET /api/workspace?domain=领域名` 按来源和主题筛选。顶层明确标注 domain 且所有条目都属于该领域的日报保留全文，其他日报显示本领域摘录，周报正文保留在全部领域。显式请求 domain=all 时还会提供实验来源默认领域。无参数接口保留旧快照格式。领域覆盖、实验标签及个人讨论不进入镜像。今日精选按发布时间判断讨论是否在 24 小时内，采集时间单独显示。
- `GET /api/repo-cases` 读取本机开源案例。对应 POST 只接受数字仓库 ID 和 flag、unflag、request、cancel 操作。新收藏从最近公开样本取值。Codex 通过 [repo_cases.py](backend/repo_cases.py) 查看队列并在查证后写入案例。
- `GET /api/outreach` 从本机清单中过滤超时和已有跟踪的讨论，并提供原帖、目标与跟踪编号的映射。待回复清单按核对时间保留 24 小时。由 [handoff.py](backend/handoff.py) 负责写入待回复清单及登记核实后的本人评论。不会解析短链、登录或代发。两份清单均独立于日报和镜像。
- `GET /api/workspace` 从现有资料、SQLite 近 90 天原始线索和快照组成研究数据。首次访问相关模块时读取，任务完成后更新，失败时保留已载入内容并提供重试。与离线导出共享取数逻辑，读取不会重新采集、渲染或发布。实验和匿名跟进笔记只依赖浏览器存储，单独打开无需读取研究资料。
- `GET /api/replies/summary` 仅返回未读标识和异常文件数。`GET /api/replies` 在「我的回复」中读取专用私有记录。`POST /api/replies` 使用同源校验和固定操作，只有 check 会访问 Reddit 公开评论。CLI 日检和页面写入共用 [watches.py](backend/watches.py) 的文件锁和原子替换。seen_reply_urls 用于采集去重，read_keys 用于人工已读，两者独立。具体核查方法见 [MONITOR.md](MONITOR.md)。
- `GET /validation` 只读本机快照。产品验证中的「同步数据」单独调用 `POST /validation` 读取远程汇总。侧栏切换不会触发远程同步。

## 运行约定

- `collect` 按来源落库，生成本机快照，再处理新资料和到期失败。CLI 等待批次完成。工作台收到 HTTP 202 后轮询状态。原看板的拉取按钮在快照完成后返回，模型可在后台继续。
- `index` 只用本机数据重建观察和普通快照。`render` 还会在有当天研判时更新旧镜像文件。它们均不上传。`analyze` 只读待处理的当前版本并写模型结果。
- `data/run.lock` 在命令行和网页之间互斥。每个请求使用独立连接，等待远端服务时不保留写事务。中断后重新启动会标记未完成的任务，已写入的证据和结果保留。用户可在采集时审阅。资料版本不一致返回 HTTP 409，需复核后再提交。
- 数据库键以原文 URL、仓库 ID 或研究对象名区分。相同的 URL 可同时是原始线索和经核查的需求，不能把观察总数当独立用户数。热度变化留在每日快照，新版内容产生独立初筛。查看 [schema.sql](backend/store/schema.sql)。
- 用户和 Codex 有独立的追加记录。阶段统计以用户最近一次选择为准，旧版意见会有标记。浏览器只能写用户意见。CLI 明确指定审阅者，依赖本机使用者诚信，不提供多人身份认证。
- 服务器只绑定 127.0.0.1。不要对公网转发端口。不要上传整个 data 或 reports 目录。数据库、API Key 文件和原看板浏览器笔记未加密。旧版离线文件和本机 HTTP 的浏览器存储相互独立，不自动导入 SQLite。

## 扩展与检查

1. 添加新公开源时，在 [sources.py](backend/collectors/sources.py) 注册接收 UTC 起点的函数，返回记录列表和采样说明。每条记录依次包括 HTTPS 链接、带时区的时间、标题、摘要和状态。未知来源默认只留在本机。
2. 确定允许初筛后，再在 [evidence.py](backend/store/evidence.py) 中限定主机和类型，在 [policy.py](backend/ai/policy.py) 中明确允许的组合。只传来源、类型、限长标题、摘要。不要传整条观察。先补拦截、错误和重复采集测试。
3. 调整模型时保留 `configured()` 和 `analyze(fields, provider=...)` 接口，升级模板版本，记录模型和版本。不要由模型修改阶段、生成伪造访谈或触发外部行动。既有成功结果不因改模板自动重跑。
4. 修改数据结构先补旧库迁移和重复执行测试。服务关闭后可在一个独立目录用备份副本演练恢复。不要直接覆盖在线数据库。数据库之外的 intel、reviews、data/scout 和浏览器笔记仍需单独备份。

## 回归

在 opportunity-radar 目录运行以下命令。Python 集成测试使用虚构数据、临时 SQLite 和本机随机端口，模型和公开源均用模拟响应。浏览器测试需本机可用的 Playwright 模块与 Chromium。旧版浏览器回归还需要已有的研报和测试所引用的样本。

```sh
python3 -B -m unittest discover -s tests
(cd frontend && pnpm build)
node tests/test_workbench.cjs
node tests/test_domestic.cjs
python3 -B radar.py index
node tests/test_research.cjs
node tests/test_scout.cjs
node tests/test_outreach.cjs
node tests/test_followup.cjs
```

单独验证跨接口流程可运行 `python3 -B -m unittest tests.test_workflow`。如需手动走查，构建前端后运行 `python3 -B -m tests.test_workflow --browser`，打开终端输出的随机端口地址。临时环境使用虚构采集、模型响应及预约数据，测试时不要打开外部原文或官网。按 Ctrl+C 停止后临时数据库自动清理，浏览器笔记仍保留在该测试地址下。

开发时先运行 `python3 -B serve.py`，再在 frontend 目录运行 `pnpm dev`，访问 http://127.0.0.1:5189/app/ 。开发服务把 API 代理到 8789，连接同一本机库。测试审阅写入应使用临时库。
