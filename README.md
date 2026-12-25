# painting

这个仓库汇总了几个正在推进的项目，各自独立，按目录区分。

| 目录 / 文件 | 是什么 | 入口 |
|---|---|---|
| `video-library.html` | AI 漫剧创作工作台的单文件原型（本地存储，假生成） | 浏览器直接打开 |
| `opportunity-radar/` | 国内商机雷达，支持 DSH 任务单、知乎与小红书跟踪、闲鱼试价和实验复盘 | [打开雷达](opportunity-radar/打开雷达.command) · [国内版操作指南](opportunity-radar/DOMESTIC.md) |
| `takepilot/` | ReelPreflight 英文验证站（交互原型 + Cloudflare Worker/D1） | [README](takepilot/README.md)、`npm run dev` |
| `yunqidoc-radar-candidate/` | yunqidoc.xyz 看板候选（本机审查用） | [README](yunqidoc-radar-candidate/README.md)、`demo.html` |

## 不纳入版本库的内容

- 各子项目 `.gitignore` 里列出的本机产物和私有配置：`takepilot/private/`、`takepilot/wrangler.deploy.jsonc`、`yunqidoc-radar-candidate/destination.json`、`opportunity-radar/data/`、`opportunity-radar/reports/`、`node_modules/`、`__pycache__/` 等。需要时按各目录的 README / `*.example` 在本机重新生成。
- 根目录 `.gitignore` 额外忽略 `.workbuddy/`、`output/`、`.DS_Store`。
