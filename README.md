# painting

这个仓库汇总了几个正在推进的项目，各自独立，按目录区分。

| 目录 / 文件 | 是什么 | 入口 |
|---|---|---|
| `video-library.html` | AI 漫剧创作工作台的单文件原型（本地存储，假生成） | 浏览器直接打开 |
| `opportunity-radar/` | 海外 AI 视频创作者需求观察：需求库、机会雷达、获客中心、竞品实测与专项研究 | [README](opportunity-radar/README.md)、`python3 -B serve.py` |
| `takepilot/` | ReelPreflight 本地镜头核对工具、单文件离线版和英文验证站 | [README](takepilot/README.md)、`npm run dev` 后打开 `/check/` |
| `media-bench/` | 本地视频批量测试工具，生成测试文件并验证 ReelPreflight | [使用说明](media-bench/README.md)、`node media-bench/cli.mjs run` |
| `yunqidoc-radar-candidate/` | yunqidoc.xyz 看板候选（本机审查用） | [README](yunqidoc-radar-candidate/README.md)、`demo.html` |

## 不纳入版本库的内容

- 各子项目 `.gitignore` 里列出的本机产物和私有配置：`takepilot/private/`、`takepilot/wrangler.deploy.jsonc`、`yunqidoc-radar-candidate/destination.json`、`opportunity-radar/data/`、`opportunity-radar/reports/`、`node_modules/`、`__pycache__/` 等。需要时按各目录的 README / `*.example` 在本机重新生成。
- 根目录 `.gitignore` 额外忽略 `.workbuddy/`、`output/`、`.DS_Store`。
