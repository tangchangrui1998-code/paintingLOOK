# ReelPreflight 英文验证站

面向 ComfyUI 视频创作者的交互原型。访客操作 20 个虚构镜头，修正重名和尺寸问题，模拟渲染，核对 18 个匹配项并下载 2 个待复查项。不会访问本地素材、调用模型、发邮件或收款。19 美元买断是访谈试价。参见 [两周计划](PLAN.md)。

## 本机预览

使用 Node 22.13 或更新版本。在本目录运行 `npm run dev`，打开 [本机预览](http://127.0.0.1:8789/)。预览服务只监听本机地址，使用 Node 内置 SQLite。首次运行自动创建 `private/preview.sqlite`。Node 22 的 SQLite 实验性提示不影响运行。不要把这个服务直接映射到公网。

- `npm run stats` 展示本机最近 30 天的渠道汇总。命令不会列出个人信息。
- `npm test` 用内存数据库检查预约、去重、删除权限、限流、汇总及过期清理。
- 浏览器验收需要环境提供 Playwright 和 Chromium。预览启动后执行 `node tests/browser.cjs`，截图位于 `test-results/`。测试用模拟邮箱走完整流程并删除测试预约。
- 首次使用边缘工具先运行 `npm ci`。执行 `npm run check:edge` 检查打包，命令使用 dry run。

## 海外托管

访客只访问同一站点。静态文件从 Cloudflare Workers Static Assets 提供，只有 /api/ 路径进入 Worker，数据写入独立的 D1。字体、图片、脚本均随站点发布。境内阿里云和内部商机雷达均不在访问路径上。只发布 public 目录及 Worker，避免把整个工作区当站点根目录。无需先买服务器或域名。

[静态托管说明](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/) · [Workers 额度](https://developers.cloudflare.com/workers/platform/pricing/) · [D1 额度](https://developers.cloudflare.com/d1/platform/pricing/)。小流量从免费档开始，发布时复核限额，实际访问质量需上线后测试。

### 本地模拟 Cloudflare

```sh
npx wrangler d1 execute reelpreflight --local --file=schema.sql
npm run preview:edge -- --port 8791 --var CONTACT_EMAIL:local@example.com
```

另开终端运行 `node tests/edge.mjs`，会在本地模拟器写入测试事件并触发清理。执行 `npx wrangler d1 execute reelpreflight --local --file=report.sql` 查看汇总。模拟数据在 .wrangler 中，与 8789 端口预览分开。

### 公开发布前

1. 确认临时品牌、公开联系邮箱、英文文案、数据处理说明和托管账号。可先用 workers.dev 地址，后续再考虑域名。未确认前保持本地。
2. 获得发布授权后，在目标 Cloudflare 账号中创建专用 D1。复制 wrangler.jsonc 为本地忽略的 wrangler.deploy.jsonc，在副本里换掉占位 database_id，并添加顶层 vars.CONTACT_EMAIL 对应的真实公开邮箱。没有有效邮箱时线上预约和事件写入默认关闭。不要在 vars 中放密钥。
3. 确认配置中数据库和站点名属于本项目。先运行下方建表与打包检查，最后一条命令会公开发布。

```sh
npx wrangler d1 execute reelpreflight --config wrangler.deploy.jsonc --remote --file=schema.sql
npx wrangler deploy --config wrangler.deploy.jsonc --dry-run
npx wrangler deploy --config wrangler.deploy.jsonc
```

4. 上线后从目标地区核对 HTTPS、首屏和 API 响应、重复提交和删除，验证后台数字，再开始分渠道分享。公开发帖和邮件邀请需另行确认。
5. 通过已授权的私有控制台查看申请并人工联系。线上汇总使用 `npx wrangler d1 execute reelpreflight --config wrangler.deploy.jsonc --remote --file=report.sql`。不对外提供查询名单的接口。

## 统计与删除

- 渠道链接可用 `/?utm_source=reddit#demo`。支持 reddit、discord、youtube、x、github、forum、friend。按标签页会话首次来源归类，未识别的来源记为 other。启用 DNT 或 GPC 时跳过行为统计，预约归入 unknown。
- visits、started、finished、pricing 分别对应页面打开、启动预检、查看结果和看到价格区。按北京时间含今天的 30 个自然日统计，每个会话每项只记一次，以访问事件的日期和渠道为准。窗口内缺少访问事件的会话单列为 orphan_sessions，不计入漏斗。signups 为保留的独立邮箱数，testers 为愿意提供去敏清单的人数，yes_19 为回答愿意接受试价的人数。预约没有验证邮箱所有权，也没有实际成交。统计按渠道汇总，不关联个人浏览路径。
- 同一邮箱再次提交会保留首次内容。用户可在原浏览器页脚 Privacy & data 中删除本浏览器生成的预约。清空存储或更换设备后，需人工核实邮件请求再删除。数据库事件保留 30 天，预约保留 90 天，线上每天 UTC 03:17 清理到期记录。本机只在启动和运行期间清理。
- 线上使用每个来源 IP 每分钟 30 次的接口限流。应用表不保存 IP。预约地址、反馈和删除凭证不得放到公开看板或仓库。
