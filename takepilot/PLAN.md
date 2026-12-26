# ReelPreflight 第一轮海外验证

**12 月 25 日首发进展**　现有英文站已发布[镜头核对工具](https://reelpreflight.reelpreflight.workers.dev/check/)、[单文件离线版](https://reelpreflight.reelpreflight.workers.dev/downloads/ReelPreflight.html)和 [UMBRA 英文实片案例](https://reelpreflight.reelpreflight.workers.dev/umbra/)。[使用方法](README.md)和[验收记录](VALIDATION.md)已整理。站主已发布 [GitHub 技术展示与 Reddit 讨论](LAUNCH-POSTS.md)。后续可用创作者自己的去敏清单观察匹配错误、人工改派次数、核对耗时和再次使用意愿。首页渠道统计无法衡量实际使用次数。

**当前进度**　[英文站](https://reelpreflight.reelpreflight.workers.dev/) 已上线。12 月 22 日通过演示、下载、预约、去重、删除和渠道验收。查看[产品验证中心](http://127.0.0.1:8769/app/#validation)和[英文招募草稿](OUTREACH.md)。12 月 23 日开始社区讨论，12 月 24 日发布首篇主帖。后续进度见[讨论跟进](http://127.0.0.1:8769/app/#replies)。社区调研与正式试用招募分别记录。[TakePilot](https://takepilot.ai/en/) 已有同名视频产品，暂用 ReelPreflight，目录保留原名。品牌和独立域名仍待核查。

**第 14 天要做的决定**　是否值得再投入两个周末，给经常用 ComfyUI 批量生成视频的人做一款本地工具。

按每周 6 小时设计。第一周从首次动手算起，第二周的观察期从公开发布算起。若发布延期，顺延复盘。首轮不投广告、不收款，优先使用已有资源。以下价格、时间和判断门槛都是本轮实验假设。

## 先验证一个场景

一位创作者睡前排了 20 个镜头，早上发现有片段缺失，还得翻文件夹才能确认该补跑哪几个。我们要查清三个问题。

1. 上个月这种事发生过几次？每次损失了多少时间或算力？
2. 现有队列、脚本和命名规则已经解决了哪些部分？
3. 如果能提前发现部分设置问题、事后列出缺片清单，用户愿意拿自己的任务试吗？试用有效后，愿意花 19 美元买断吗？

[已有调研](../opportunity-radar/reports/market-2026-12-21.md) 里有用户考虑为整个生成平台订阅付费。独立检查工具仍需单独验证。优先对照 [QueueControl](https://github.com/seeker-ktf/ComfyUI-QueueControl) 和用户自己的脚本，记录它们已经做得足够好的地方。

### 第一批证据

以下三条来自已有雷达记录，均未计入访谈。早期报告曾建议 15 美元，本轮以页面展示的 19 美元买断为统一假设。

| 线索 | 记录到的情况 | 现有办法与待核实之处 |
|---|---|---|
| [LTX 视频尺寸错误](https://github.com/Lightricks/LTX-Video/issues/307) | 尺寸不符合要求，运行中途才报错，时间损失未知 | 预先按指定模板检查尺寸。需核实新版工具能否提前发现 |
| [ComfyUI 提前告警建议](https://github.com/Comfy-Org/ComfyUI/issues/16588) | 希望更早看到输入超限提示，未量化损失 | 对照 [Comfy CLI](https://github.com/Comfy-Org/comfy-cli/blob/main/docs/json-output.md) 已有校验覆盖范围 |
| [无人值守运行咨询](https://www.reddit.com/r/comfyui/comments/1xlhaao/considering_a_comfyui_subscription_for_an/) | 有长时间批量运行需求，考虑平台订阅 | [QueueControl](https://github.com/seeker-ktf/ComfyUI-QueueControl) 可恢复队列。需要询问恢复后如何确认文件齐全 |

目前缺少直接证据证明重名、漏片是高频损失。访谈先请对方复述最近一次交付，再演示样例，避免把我们预设的问题当成用户反馈。

## 第一周 · 6 小时

| 时间 | 工作 | 完成标准 |
|---|---|---|
| 第 1 天 · 45 分钟 | 整理目标用户、场景和竞品反证 | 选出 3 条独立案例，分别记录损失、现有解法和未知项。找不到的留空 |
| 第 2 天 · 45 分钟 | 写英文首页、试价和招募文案 | 首屏能看出适用人群、解决的问题、原型状态和拟议价格 |
| 第 3–5 天 · 2 小时 | 做一个英文交互演示 | 从示例清单到缺片报告，访客可以自己点完，手机也可操作 |
| 第 6 天 · 1.5 小时 | 接入预约表单和来源统计 | 测试一次有效提交、一次重复、一次失败。后台能按渠道区分，前台看不到他人信息 |
| 第 7 天 · 1 小时 | 验收并准备发布 | 检查中英文环境、窄屏、表单、联系方式与隐私说明。确认域名、部署和对外内容后再上线 |

### 英文首屏草案

> **Know which ComfyUI video shots need another run.**
>
> Check your batch before bed. In the morning, compare the shot list with your output folder and see which clips are missing.
>
> **Try the interactive demo** · **Request early access**
>
> Concept preview with sample data. Planned price: $19 once. No payment today.

演示只用虚构样例。20 个任务里设一组重名、一个不符合所选模板的尺寸。访客修正后，再查看模拟的次日结果，18 个文件找到、2 个缺失。允许下载待复查的 CSV。标明缺失文件也可能已被改名，不能据此自动补跑。演示不连接用户设备或消费积分。

表单只要求邮箱和同意接收测试邀请。选填最近一批的规模、最近一次失败经过、当前解决办法、是否愿意提供去敏任务清单。价格意愿独立选择，默认不选。明确用途、保存期限和删除途径。公开站点与内部雷达、数据库和本机刷新接口隔离。

## 第二周 · 6 小时

| 时间 | 工作 | 完成标准 |
|---|---|---|
| 第 8–9 天 · 1 小时 | 在允许调研的英语 ComfyUI 与 AI 影视社区招募 | 每个渠道使用独立来源标记。遵守自荐规则，不允许贴链接时只讨论问题 |
| 第 10–12 天 · 2.5 小时 | 收集 5 位合格创作者的异步反馈 | 近 30 天实际批量生成过视频，每人只记一次。先问过去的经历，再展示原型 |
| 第 13 天 · 1.5 小时 | 人工模拟一次交付 | 用自愿提供的去敏任务名、输出文件名做清单。核对误判、漏判和省下的时间。无需视频、密钥或账号 |
| 第 14 天 · 1 小时 | 更新机会库并复盘 | 在 [产品机会](http://127.0.0.1:8769/app/#ideas) 记录证据、反例和决定。保留可复用页面、表单、演示与访谈记录 |

### 英文社区招募草案

> How do you check an overnight batch of ComfyUI videos for missing shots?
>
> I’m exploring a small local tool for this. On your last batch, how did you match the output files to your shot list? Did anything go missing or get overwritten? I’d also love to hear if your current setup already handles this well.
>
> I have a short interactive demo with sample data. It’s an early concept, and I’m looking for feedback from people who regularly run video batches.

### 访谈与记录

1. What happened the last time you ran a batch of videos overnight?
2. Can you walk me through how you checked the results? How long did that take?
3. Which parts does your current script or queue manager already handle?
4. Would you try the report on a redacted list of file names from your last batch?
5. If it worked on your own batch, would you buy it for $19 once? What would stop you?

只使用匿名编号。将邀请邮箱与调研笔记分开放置，不将联系方式写入公开仓库或看板。

| 编号 | 最近批量任务 | 实际损失 | 现有办法 | 同意实测 | 看过价格后的回答 | 反证 |
|---|---|---|---|---|---|---|
| 01 | | | | | | |
| 02 | | | | | | |
| 03 | | | | | | |
| 04 | | | | | | |
| 05 | | | | | | |

## 决策规则

按渠道记录去重访问、演示完成、有效预约、合格访谈、实测和价格接受人数。访谈与站内行为分开统计，未收款时成交数为零。

- **补样本**　不足 5 位合格反馈，先检查触达、文案和表单，换一个渠道再试 7 天。一轮后仍不足则搁置。
- **开发小版本**　5 人中至少 3 人能说出近期具体损失、至少 2 人愿意用自己的清单实测、至少 1 人在看过结果后接受 19 美元试价。三个条件都满足，才投入下一轮两周。口头接受只支持做小版本。
- **缩小范围**　有具体损失但没人接受报价，找出最费时的一步，只改一次定位再测。若免费方案已经解决主要问题，则暂停。
- **下一候选**　若暂停，复用同一流程验证「剪掉视频片段后同步外置 SRT 字幕」。两款产品不同时开工。

## 两条线如何配合

商机雷达继续每天上午 9 点收集，每周轮查竞品和免费替代。每周最多花 30 分钟查看与本轮有关的新增证据，计入上述时间。ReelPreflight 负责收集主动试用及价格反馈。只有实际付款、成功交付并核算售后时间后，再决定是否长期投入。
