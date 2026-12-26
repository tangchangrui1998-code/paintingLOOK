# MediaBench · 本地视频批量测试

用少量已有视频复现大量文件的导入、异常筛选、选片恢复和重复追加。当前自动测试对象是 ReelPreflight 0.2.1，测试文件也可以独立生成。无需调用生成模型。

## 快速使用

在仓库根目录运行。需要 Node.js 22.13 或更高版本。`run` 还需要 Playwright 和相匹配的 Chromium，优先使用本地依赖，也可复用这台 Mac 上 Codex 运行环境的 Playwright。工具不会自动安装依赖。全新环境如有需要，可在 `media-bench/` 下执行 `npm install` 和 `npx playwright install chromium`。

```sh
# 日常回归。30 个镜头、120 个文件，恢复后再追加 20 个新版本
node media-bench/cli.mjs run --sizes 120

# 发布前测试单文件离线版
node media-bench/cli.mjs run --sizes 100,500,1000,5000

# 测试本机已启动的网页
node media-bench/cli.mjs run --port 8793 --sizes 100,500,1000,5000

# 留下一份可以自己拖进其他工具的 6 文件小样，含 3 个异常
node media-bench/cli.mjs generate --sizes 6 --bad-percent 50

# 查看参数和运行工具自身的单元测试
node media-bench/cli.mjs --help
npm --prefix media-bench test
```

- 默认直接打开现有的 `takepilot/public/downloads/ReelPreflight.html`。若改过网页源码，需要自行先运行 `npm --prefix takepilot run build:offline` 更新离线文件。该构建会写入发布目录，测试本身不重建它。
- `--port` 只访问 `http://127.0.0.1:<端口>/check/`。如服务未启动，可另开终端运行 `REEL_EPHEMERAL=1 PORT=8793 npm --prefix takepilot run dev`。请仅指定可信的本机 ReelPreflight 服务。浏览器使用独立会话，限制加载资源，页面就绪后切到离线模式再导入。
- `generate` 和单元测试只用 Node 内置模块。也可使用 `npm --prefix media-bench run stress` 快测离线版的 100、500、1000 三档。

## 如何看结果

每次新建 `media-bench/output/<本次运行目录>/`，不覆盖先前的报告。按终端打印的路径打开。

| 文件 | 用法 |
| --- | --- |
| `report.html` | 离线打开，核对每组结果和各阶段耗时。失败时展开原因 |
| `results.json` | 保存运行环境、种子、母片摘要和各组指标，供后续比较 |
| `<规模>/expected.json` | 预先生成的逐文件标准答案，含文件名、来源代号、故障类型和预期时长 |
| `<规模>/shot-list.csv` | 可手动导入的镜头清单 |
| `<规模>/media/` | 仅 `generate` 保留的独立测试文件，配合对应清单使用 |

`run` 每组结束更新报告和 JSON，单组断言失败后继续后续批次，最终返回非零退出码。浏览器无法启动、素材缺失等准备阶段错误请看终端。生成模式只输出清单、标准答案和素材。

## 每一组实际检查什么

1. 每个镜头安排最多 4 个版本，穿插中文、空格、逗号和长文件名。故障位置由种子决定，轮流混入空文件、伪装成视频的文本和只留前 16 字节的截断文件。
2. Chromium 通过页面文件选择器导入视频，开启本地文件检查。用 Node 独立读取每种测试副本并计算预期指纹，在初次检查、重开项目和追加后分别核对 CSV 的指纹、完整性标记及复核状态。另核对异常筛选命中数、各文件时长或不可读状态，确认未审文件没有被自动批准。
3. 通过 CSV 导入模拟审阅决定。每个镜头预选第一份正常文件。保存项目、关闭会话、在新会话恢复，再导出比对。这一步验证审阅数据的保存和恢复，不模拟逐个手动点选。
4. 重复导入原有文件，同时给最多 20 个镜头各加一个新版本。验证所有文件都重新读取指纹，只有新增文件送入播放器测量片长，旧选片保留，新文件待审。达到 5000 条时，用 CSV 追加第 5001 条，检查明确拒绝且原记录不变，再验证整批重复导入。
5. 分别统计实际读取内容的文件数与播放器调用次数。已确认缺数据的样本无需送入播放器。核对导入和追加后的文件 Blob URL 是否释放、并发峰值是否超过 4。报告中的 JS 堆为导入后单次取样，不代表整机内存或内存峰值。

当前适配器需要支持文件指纹的本地构建。验证真实同名替换及带完整头部的截断样本，请在 `takepilot` 运行 `npm run test:kinetic`，详见[本地核对工具说明](../takepilot/README.md)。

导入计时从选择素材到核对按钮可用，排除素材准备和页面启动。其他计时分别覆盖生成核对页、导入已保存项目、选择新旧素材至合并完成。每个规模只测一次，缓存和机器负载会影响结果。通过条件以数据正确性及资源检查为准，暂不设速度阈值。

## 调整样本

`--sizes` 可指定最多 10 个不同规模，每组 1 到 5000 个文件。默认 `run` 为 100 个，`generate` 为 20 个。`--bad-percent` 为 0 到 100 的整数，默认 5，异常数量四舍五入。`--seed` 为 0 到 2147483647 的整数，默认 42。复测时保持清单、规模、异常比例和种子一致。

默认 [umbra.json](profiles/umbra.json) 复用 3 段 H.264 MP4，分别为 4、4、20 秒。可以把自己的清单放在 `media-bench/profiles/mine.local.json`，以下示例假设视频位于 `media-bench/output/samples/`。

```json
[
  {"id":"clip-a","file":"../output/samples/a.mp4","seconds":4.25}
]
```

```sh
node media-bench/cli.mjs run --sources media-bench/profiles/mine.local.json --sizes 120 --seed 42
```

文件路径相对于清单。请填写独立核对过的预期秒数，正数且不超过 86400，最多 3 位小数。可选 `sha256` 字段锁定母片内容。报告使用代号，JSON 还包含文件摘要，均不写入母片路径。请用无敏感信息的代号。输出和 `*.local.json` 已由本目录忽略，私人视频应放在忽略目录或仓库外。

`run` 在临时目录先复制所需母片，再给临时副本建立硬链接，原片独立。正常返回及抛错均会清理临时目录，强制杀进程可能留下临时文件。`generate` 保留独立副本，所有批次的正常视频副本合计限 512 MiB。大批量优先用 `run`。

## 复用范围

`lib/dataset.mjs` 定义样本与故障分布，`lib/fixtures.mjs` 负责本地文件，`adapters/` 保存 ReelPreflight 的界面操作与独立核对逻辑，不调用产品的匹配器。接入第二款工具时可先共用 `generate` 的文件和标准答案，再按需增加适配脚本。当前页面访问范围、选片指标和报告仍针对 ReelPreflight。

同一批次复用少量真实母片，适合发现数量边界、状态丢失及错误处理问题。它不能代表数千段独立视频的磁盘负载、其他编码兼容性、完整解码质量或音画内容。
