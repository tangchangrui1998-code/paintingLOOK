# ReelPreflight 镜头核对工具

用浏览器把计划镜头与生成的视频文件名逐一核对，标记缺片、记录审片结论、选择交付版本，最后导出交付报告或待办清单。英文版已于 2026 年 12 月 25 日上线。

## 0.2.1 · 重跑后保留选片

从 [Night Shift 引导](https://reelpreflight.reelpreflight.workers.dev/check/#sample) 进入，或在核对页点 **Open sample**。首页 **Try the demo** 直达相同流程。引导使用真实的核对、追加和存档功能，素材清单和审阅决定为虚构样例。

1. 在引导卡上为 S20 选 A 或 B。也可以打开 S20，勾选 **Use this take for delivery** 并保存审阅。
2. 点 **Preview 3 sample renders** 并确认追加。点 **New takes** 只看有新增文件的行。打开 S20 可以看到新版本待审，原选片仍保留。
3. 点 **Save project** 下载 JSON，确认下载成功后再关闭页面。下次用 **Open project** 恢复计划、审阅、手动匹配、选片和已记录的时长。项目保存两张 CSV 表、格式信息及可选的样例标志，最大 8 MiB。上次追加的高亮只在当前页面显示。保存的示例项目仍与自己的素材隔离。点 **Exit sample** 开始正式批次。
4. 正式项目重跑后，使用报告页的 **Add renders** 追加视频或清单。已有文件名按 Unicode NFC 及忽略大小写匹配。新增文件一律取消首选和批准状态。漏选的旧文件仍保留。**Edit inputs** 用来替换清单。

### 同名换片和文件截断

首次导入勾选 **Read clip durations and check files locally**，再选择本地视频。核对后保存项目。重跑时在 **Add renders** 勾选 **Read durations and compare video contents locally**，重新选择实际文件。两次均需用户允许读取素材。打开存档只恢复当时的记录，无法监视磁盘上的变化。

- 同名同指纹的文件保留审阅和选片。同名内容不同，或旧存档里没有原指纹，先展示受影响的文件。**Cancel** 保留原记录。确认后只重置列出的版本、审批、首选、声音和可用时长，保留手工镜头指派。**Updated takes** 可定位这些文件。换掉当前交付版本会暂停该镜头，直到重新审阅或明确选定其他合格文件。替换未入选的备选片不会让当前交付失效。
- 未开启本地检查时，同名视频不能直接追加。追加 CSV、TSV 或文本清单时，即使表内含有过去保存的指纹，也会跳过已有名字，保留原检查结果。旧项目若只想追加新版本，请单独选新文件。核对过的素材在同一批次补导审阅表时保留本地检查结果，旧表不能恢复被暂停文件的审批。
- 缺少必要数据的文件显示 **Incomplete video**，禁止批准和选片，手填秒数无法解除。补齐文件后通过 **Add renders** 再次检查并重新审阅。在 **Edit inputs** 中用同名视频替换已拦截的文件也必须先开启本地检查。对于仅因浏览器不支持而无法测量的文件，请在其他播放器核实后手填。总时长不会自动填入连续可用秒数。
- 检查会读取完整文件，最多同时处理 4 份。8 MiB 以内使用整文件 SHA-256，较大的文件按 8 MiB 分块，再对按顺序连接的各块 SHA-256 原始摘要计算 SHA-256。不同算法带有不同前缀。只在本机计算，不保存视频、文件句柄或目录。
- 对 MP4、MOV 检查容器长度，常规文件还核对媒体块末端与部分采样表。另检查 AVI 声明的长度和 WebM、Matroska 可判断的数据边界。结构检查有范围限制，最多扫描 4,096 个外层块，采样表检查限 8 MiB 以内的电影头。完整分片之间的切断、没有声明长度的流、等长损坏、黑屏、冻结及音频问题可能没有可识别的结构异常。交付前仍需实际播放、检查声音和可用画面。

**Ready** 表示当前交付文件满足清单和审阅条件。若同一镜头还有短片，点 **1 other take is short** 可直接查看短片，弹窗的 **Delivery file** 仍标明当前交付文件。片长不足、时长不可读、可用秒数超过片长各有独立提示，同类提示打开首个相关版本。**Check length** 按行筛选，打开筛选结果会定位第一个有时长问题的版本。清除筛选后，点就绪行查看交付文件。

## 直接使用

打开[在线工具](https://reelpreflight.reelpreflight.workers.dev/check/)，或[下载单文件版](https://reelpreflight.reelpreflight.workers.dev/downloads/ReelPreflight.html)，将保存的 HTML 文件放到本地用浏览器打开。单文件版可以断网使用，无需启动服务。先点 **Open sample** 可用 20 个虚构镜头和 23 个文件走完流程。每张输入卡的 **Template** 都可下载对应样例。

也可以从 [UMBRA 实片案例](https://reelpreflight.reelpreflight.workers.dev/umbra/) 开始。看完影片后，在 **Try the reviewed batch** 下载两份 CSV，分别导入 **Shot plan** 和 **Output files**。核对后应看到全部 5 个镜头可交付。首轮异常与最终报告可在案例页切换对照。

1. **Shot plan** 导入镜头计划，或每行粘贴一个编号，例如 `S01`、`S02`。只有 `shot_id` 必填。
2. **Output files** 导入输出清单、粘贴文件名或一次选择多个视频。选择视频默认只取文件名。尚无输出时，在 **Paste filenames** 里只输入表头 `filename`。
3. 点 **Check batch**。用 **To review** 筛选未达标镜头，用 **Outside plan** 查看多出或匹配不明确的文件。点击一行可填写版本、审片结果、连续可用秒数和声音情况。改名的文件可用 **Assign to shot** 指定编号。多个合格版本用 **Use this take for delivery** 选定一条，再点 **Save review**。
4. 点 **Export CSV**。**Full report** 包含全部镜头和计划外文件，**Exceptions only** 仅含待处理项。这两个报告都覆盖整批数据，不受搜索、筛选和分页影响。
5. **关闭或刷新前** 请保存项目或另存 **Shot plan** 和 **Reviewed outputs**。下次打开项目或重新导入两份表即可继续审片。报告用于交付。导出的文件可能包含项目名称，分享前请检查。

核对页在当前标签页内处理清单和可选的文件检查，无素材上传、自动上报、自动保存或本地数据库写入。它不会触发渲染或改动源文件。首页折叠保留原有 Eclipse 模拟演示，演示中的重名和尺寸检查只用于虚构项目。19 美元是桌面版的访谈试价，未收款。参见[验证计划](PLAN.md)。

### 清单格式

每份清单使用 UTF-8 CSV、TSV 或逐行文本，最多 5,000 条数据、2 MiB。大量长文件名建议直接导入文件，粘贴到文本框可能较慢。带逗号的文件名要在 CSV 里用双引号包住。只使用文件名和扩展名，去掉路径。每份表的主列必须唯一，大小写视为相同。

```csv
shot_id,min_continuous_seconds,sound_required
S01,6,yes
S02,,no
```

```csv
filename,version,review,usable_continuous_seconds,sound,shot_id,selected
S01_T01.mp4,final,approved,7,yes,,yes
S01_T02.mp4,final,approved,6,yes,,no
renamed.mov,preview,pending,,,S02,
```

- 文件名以完整镜头编号开头，后接扩展名、点、空格、横线或下划线。比如 `S03` 不会匹配 `S030.mp4`。如果同时符合两个编号，文件留在计划外。输出表的 `shot_id` 可手工覆盖匹配。
- 输出表只有 `filename` 必填。`version` 可用 `final / preview / unknown`，`review` 可用 `approved / partial / rejected / pending`。声音和首选标记使用 `yes / no`。留空表示未提供，空白首选标记表示尚未选定。
- 单靠文件名不会判定可交付。只有已批准的最终版本且满足所有计划要求时才可交付。零秒不可用。时长最多 86,400 秒，保留至多三位小数。必需信息未知时仍需人工核实。
- 输出表可选 `clip_seconds` 表示总片长，空白表示未测，`unavailable` 表示未读取成功。报告中该列对应选定或候选的文件。整批均未测量时保持旧版 CSV 格式。
- 经检查的 **Reviewed outputs** 和项目还保存 `file_fingerprint`、`media_issue`、`review_hold`。请保留这些列，用新版本恢复。老版本可能无法读取带新列的项目。交付报告仍沿用原格式，不含指纹。导出表和存档均是本地文件，请只打开可信来源的记录。

## 本机预览与测试

使用 Node 22.13 或更新版本，在本目录运行 `PORT=8793 npm run dev`，打开[首页](http://127.0.0.1:8793/)或[核对页](http://127.0.0.1:8793/check/)。省略 PORT 时默认 8789。服务只监听本机地址。首页预约使用 Node 内置 SQLite，首次运行创建 `private/preview.sqlite`。Node 22 的 SQLite 实验性提示不影响运行。不要把这个服务直接映射到公网。

- `npm run stats` 展示本机最近 30 天的渠道汇总和自愿反馈统计。命令不会列出个人信息。
- `npm test` 检查清单边界、匹配、选片、导出恢复及原有预约数据流程。独立验收表来自[调研样本](../opportunity-radar/research/2026-12-23-fieldwork/answer-key.csv)。
- `npm run build:offline` 后运行 `npm run test:kinetic`，需要本机 Playwright、Chromium 和完整的原版 KINETIC 测试包。默认读取 `../output/ReelPreflight-KINETIC-20261226`，可用 `KINETIC_ROOT` 指定原包目录。测试两种离线视口，设置 `BASE_URL=http://127.0.0.1:8794` 可加测内存预览。每轮在 `test-results/kinetic-*` 新建结果目录，保留导出 CSV、项目、异常单和截图。
- 上线验收时，先用 `BASE_URL=https://reelpreflight.reelpreflight.workers.dev npm run test:assets` 核对公开文件，再把从官网实际下载并已核对摘要的 HTML 路径传给 `CHECKER_HTML`，在同一 `BASE_URL` 下运行 `npm run test:kinetic`。正式网页测 1280 和 390 像素，离线版测 1440 和 390 像素。只在启动阶段加载同源静态资源，导入文件前断网，逐一对照交付文件及其指纹，并要求四轮 Day-2 存档和交付报告分别一致。
- 浏览器验收需要环境提供 Playwright 和 Chromium。另开测试服务 `REEL_EPHEMERAL=1 PORT=8794 npm run dev`，再执行 `BASE_URL=http://127.0.0.1:8794 npm run test:browser`。测试用虚构邮箱在内存数据库走完预约和删除，截图在 `test-results/`。
- `npm ci` 安装锁定的开发依赖后执行 `npm run build:offline`，同时生成仓库根目录的 `output/ReelPreflight.html` 和公开目录的 `public/downloads/ReelPreflight.html`。每次更新核对页后重新构建。用 `npm run test:offline` 在断网的 Chromium 中直接打开成品测试。
- `npm run test:launch` 检查首页、下载内容、影片播放与定位、A/B 版本、两轮报告和断网恢复。`npm run test:assets` 下载全部公开文件，对比 SHA-256 并验证影片起始、中段、尾部和越界请求。`npm run test:channels` 读取首页资源，使用本地 Worker 和内存数据库测试渠道、去重、隐私信号及预约。这三项默认访问 8793，可设置 `BASE_URL` 指向本地模拟器或正式站。三项都不会把测试事件或预约发往线上。
- 公开影片来自[本机实片流程](production/umbra/README.md)。仅在更换影片时用支持 VideoToolbox 的 FFmpeg 运行 `python3 app/film.py`，然后执行 `node app/movie-info.mjs` 并重启本地边缘模拟器，确保新的片长信息生效。边缘构建也会同步影片字节数。`npm run check:edge` 只检查打包。

## 海外托管

访客只访问同一站点。Cloudflare Workers Static Assets 提供静态文件。Worker 处理 `/api/*` 及 UMBRA 的三段 MP4，按需返回视频片段以支持拖动和跳转。D1 保存预约、同意后的首页事件和自愿发送的动作摘要，0.2 沿用现有表，无需迁移。字体、图片、脚本均随站点发布。境内阿里云和内部商机雷达均不在访问路径上。只发布 public 目录及 Worker，避免把整个工作区当站点根目录。

[静态托管说明](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/) · [Workers 额度](https://developers.cloudflare.com/workers/platform/pricing/) · [D1 额度](https://developers.cloudflare.com/d1/platform/pricing/)。小流量从免费档开始，发布时复核限额，实际访问质量需上线后测试。

### 本地模拟 Cloudflare

```sh
npx wrangler d1 execute reelpreflight --local --file=schema.sql
npm run preview:edge -- --port 8791 --var CONTACT_EMAIL:local@example.com
```

另开终端运行 `node tests/edge.mjs`，会在本地模拟器写入测试事件并触发清理。执行 `npx wrangler d1 execute reelpreflight --local --file=report.sql` 查看汇总。模拟数据在 .wrangler 中，与 8789 端口预览分开。

### 更新现有站点

1. 核对托管账号、站点、当前版本及原有 D1 绑定，记下回滚版本。已有数据库无需重复创建或建表。
2. 本机忽略的 `wrangler.deploy.jsonc` 源自 `wrangler.jsonc`。保持构建命令和资源路由一致，沿用已有的账号、database_id 和 vars.CONTACT_EMAIL。没有有效邮箱时线上预约和事件写入默认关闭。不要在 vars 中放密钥。
3. 构建后检查打包和公开目录内容。获得发布授权后执行最后一条命令。

```sh
npm run build:offline
npx wrangler deploy --config wrangler.deploy.jsonc --keep-vars --dry-run
npx wrangler deploy --config wrangler.deploy.jsonc --keep-vars
```

4. 上线后从目标地区核对 HTTPS、首屏和 API 响应、重复提交和删除，验证后台数字，再开始分渠道分享。公开发帖和邮件邀请需另行确认。
5. 通过已授权的私有控制台查看申请并人工联系。线上汇总使用 `npx wrangler d1 execute reelpreflight --config wrangler.deploy.jsonc --remote --file=report.sql`。不对外提供查询名单的接口。

## 统计与删除

- **首页** 从 0.2 起，在页脚 **Privacy & data** 明确勾选后，才统计该标签页的网站访问、Eclipse 旧模拟演示、价格区和首页离线下载点击。可在同处关闭。渠道链接可用 `/?utm_source=reddit#demo`。支持 reddit、discord、youtube、x、github、forum、friend。按同意时的首次来源归类，未识别的来源记为 other。关闭统计、启用 DNT 或 GPC 时，预约来源记为 unknown。与旧版本的访问数不宜直接比较。
- **核对页** 仅在页面内存标记使用过的功能。点击 **Review optional feedback** 通过网址片段把固定动作标签和独立随机编号带到新标签页，在该页核对并点击 **Send this summary** 才会向 `/api/usage` 提交。关闭即跳过，重试按编号和事件去重。来源固定为 unknown，DNT 或 GPC 下不可发送。单文件版本不提供此入口。
- **自愿反馈** 可用 `npx wrangler d1 execute reelpreflight --config wrangler.deploy.jsonc --remote --file=usage.sql` 按北京时间查看。sample_kept 表示样例保留选片，batch_checked 指导入清单完成核对，无法证明使用者拥有真实项目。保存、导出和下载只表示发起下载。会话数不代表独立人数或复用率。外部渠道汇总需像 `report.sql` 一样只查询四种原首页事件，避免把反馈误算为缺少浏览记录的会话。
- visits、started、finished、pricing 分别对应页面打开、启动预检、查看结果和看到价格区。按北京时间含今天的 30 个自然日统计，每个会话每项只记一次，以访问事件的日期和渠道为准。窗口内缺少访问事件的会话单列为 orphan_sessions，不计入漏斗。signups 为保留的独立邮箱数，testers 为愿意提供去敏清单的人数，yes_19 为回答愿意接受试价的人数。预约没有验证邮箱所有权，也没有实际成交。统计按渠道汇总，不关联个人浏览路径。
- 同一邮箱再次提交会保留首次内容。用户可在原浏览器页脚 Privacy & data 中删除本浏览器生成的预约。清空存储或更换设备后，需人工核实邮件请求再删除。数据库事件保留 30 天，预约保留 90 天，线上每天 UTC 03:17 清理到期记录。本机只在启动和运行期间清理。
- 线上使用每个来源 IP 每分钟 30 次的接口限流。应用表不保存 IP。预约地址、反馈和删除凭证不得放到公开看板或仓库。
