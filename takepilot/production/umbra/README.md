# UMBRA · 实片验收

2026-12-25 在 Mac 本机制作的 20 秒三维短片。5 个镜头，每镜 96 帧，1920 × 1080，24 fps，H.264 与 48 kHz 双声道 AAC。行星、星环、卫星、光照和相机由 `umbra.cpp` 计算。环境声效由 `foley.py` 合成。本次用自制素材验证交付流程，未测试外部创作者项目或真实 ComfyUI 队列。

[本机交互复盘](http://127.0.0.1:8795/)支持分镜定位和第三镜 A/B 比较。成片及证据位于仓库根目录下的 `output/umbra/`。浏览器可直接打开其中的 `index.html`。离线包 `output/UMBRA-kit.zip` 需先完整解压。

## 审核与交付

| 镜头 | 首轮观察 | 操作 |
|---|---|---|
| S01 | 4 秒，有声 | 保留 |
| S02 | 只有 60 帧，2.5 秒 | 补入有声的 96 帧版本 |
| S03 | 两个不同机位均达标 | 选择 B 版。逆光轮廓与下一镜日出形成明暗反差 |
| S04 | 画面完整，无音轨 | 补入有声版 |
| S05 | 文件被命名为 S050_home.mp4 | 查看内容确认后手工指派。S05 缺片和 S050 计划外分别占一条异常 |

在本机网页中先选择 6 个真实文件，验证只有文件名时 0 个可交付。重名被拒，乱序重导的判定一致。通过本地脚本测量时长和音轨，查看各镜头画面后，按本片约定把完整片段作为可用区间。浏览器读取这份审核表后交付 1 个，4 个待处理，另有 1 个计划外。选片和改派后可交付 3 个。脚本把两个修复条目追加到导出的审核表中再导入，最终 5 个全部可交付。在独立会话中分别导入镜头表和审核表，导出的交付报告逐字节一致。

浏览器核对工具仅据文件名和表格判定。它不会自行测量时长、区分静音、读取媒体、合并新旧审核表或执行剪辑。现阶段最值得改善的两点是提供可选的本地媒体检测，以及追加补片时保留选片和审核记录。

## 证据和限制

- `reports/names-only.csv`、`initial-report.csv`、`exceptions.csv`、`partial-reviewed.csv`、`reviewed-outputs.csv`、`delivery-report.csv` 记录各审核阶段。桌面 Chromium 与断网的 390、320 像素触控模拟结果一致。未使用真实手机。
- `cases/results.json` 记录独立脚本的 33 组边界用例，包含正常对照及 32 组异常，全部符合预期。覆盖空或损坏文件、时长、无声、静音、右侧静音、单声道、采样率、黑场、冻结、分辨率、帧率、重名、替换、选片与清单错误。黑场与冻结判断只针对整段。音轨存在或有非零电平无法表明声音符合创作意图。
- `reports/rejected-edits.json` 记录本片额外 8 组误交付，均被拒绝。包括选错报告、漏放补片、把 A 版改成 B 版的名字、两个目录重名和把过短或无音轨的文件标为通过。文件指纹只证明文件是否相对本次记录发生变化。
- `reports/guard.json` 与 `final-qa.json` 记录入选文件检测和成片验证。剪辑前重新计算浏览器导出清单。首版混合拼接出现约 21 毫秒画面偏移，已改为先提取纯画面，每段从选中的 MP4 保留 192,000 个有效音频采样帧，再统一编码。成片全部 480 帧的 YUV 各平面校验值与所选源片一致。两轨都从 0 开始，时长均为 20.000 秒。声音对照原始连续声效，出光处测得采样偏移为 0，响度 −18.4 LUFS，真峰 −3.5 dBTP。
- `reports/native.json` 记录 AVFoundation 解码与四次乱序跳转。`reports/playback.json` 记录 Chromium 以 1 倍速静音播放整片时的帧数。本次桌面测试 480 帧、丢帧 0。音频经过解码、波形和响度检查，未进行真人听审。离线包另在临时目录断网解压，验证播放、相对链接和报告恢复。

## 复测

在仓库根目录运行。使用 Node 22、Playwright 与 Chromium、Python 3 和 NumPy、系统 clang++ 及 Swift。把支持 VideoToolbox、AAC、showinfo 和 ebur128 的 ffmpeg 与 ffprobe 放入 PATH。本机已使用 VideoFusion 随附的二进制。macOS 需要允许本机视频编解码。工具页应在 8793 端口运行，离线验收需先构建单文件版。详见[工具说明](../../README.md)。

先确认 `output/umbra/` 为这次演练专用。以下命令将重建同名产物。单独复验已有文件时，可从 `guard.py verify` 开始。重新生成审核基线前应先检查原有文件指纹。

```sh
export PATH="/Applications/VideoFusion-macOS.app/Contents/Resources:$HOME/.nvm/versions/node/v22.22.1/bin:$PATH"
export NODE_PATH="$PWD/opportunity-radar/.test-tools/node_modules"
export PLAYWRIGHT_BROWSERS_PATH="$PWD/opportunity-radar/.test-tools/browsers"
D=takepilot/production/umbra
PY="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"
"$PY" -B "$D/foley.py"
"$PY" -B "$D/production.py" render
# 查看实际分镜后再为本片建立审核表与基线
"$PY" -B "$D/production.py" review
PICK=B node "$D/audit.cjs"
for width in 320 390
do
  CHECKER_HTML=output/ReelPreflight.html VIEWPORT=$width PICK=B node "$D/audit.cjs"
done
"$PY" -B "$D/guard.py" verify
"$PY" -B "$D/guard.py" cases
"$PY" -B "$D/challenge.py"
"$PY" -B "$D/deliver.py"
swift -module-cache-path "$TMPDIR/umbra-avf-module-cache" "$D/native.swift"
"$PY" -B "$D/bundle.py" stills
node "$D/preview.mjs"
```

预览运行时在使用相同环境的另一个终端执行 `node "$D/playback.cjs"` 和 `"$PY" -B "$D/bundle.py" zip`。预览页对应本次 B 版剪辑，监听本机 8795，仅开放本片和列明的证据。
