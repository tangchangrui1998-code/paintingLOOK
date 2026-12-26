# ReelPreflight 首发文案存档

2026-12-25 · 两篇均已由站主发布。下方保留初始文案和发布前的核对说明，后续在原帖跟进，避免重复发帖。

## GitHub · ComfyUI Discussions / Show and tell

**标题**

Matching video batches to shot IDs without confusing S05 with S050

**正文**

I’m building ReelPreflight, a browser tool for checking a folder of renders against a shot list. I wanted to see how a simple filename rule would hold up when a ComfyUI save node adds a counter or someone renames a clip.

I made a 20-second test film called UMBRA with a custom 3D renderer. I deliberately gave one shot the wrong filename and kept two good takes of another. Here’s a small test you can reproduce with text alone.

In the [browser checker](https://reelpreflight.reelpreflight.workers.dev/check/), choose **Paste shot IDs**, paste these two lines and click **Use list**.

```text
S03
S05
```

Under **Paste filenames**, paste this CSV including the header. Click **Use list** and then **Check batch**.

```csv
filename,version,review
S03_moon_A.mp4,final,approved
S03_moon_B.mp4,final,approved
S050_home.mp4,final,approved
```

The checker matches a complete shot ID at the start of a filename. A dot, space, dash or underscore can follow the ID. That gives three results.

- **Choose version** — `S03` has two approved finals. I picked B for the backlit silhouette.
- **Unmatched** — `S05` stays unmatched because the next character in `S050` is a digit.
- **Outside plan** — `S050_home.mp4` stays here until I check the footage and assign it to `S05`.

For the full five-shot test, I used FFmpeg and my own review notes to supply timing and sound information. The checker reads the lists and filenames locally. It doesn’t inspect or upload video. I exported the picks as CSV and used a separate script to assemble the edit.

What filename would your ComfyUI save node produce for a second take of shot 05? Would this rule group it correctly?

## Reddit · r/comfyui

**标题**

When you rerun a ComfyUI video shot, where do you mark the take you want to keep?

**正文**

I’m building a shot-list checker called ReelPreflight. One decision I’m still thinking about is what happens to a pick after another render lands in the folder.

I tested this with a little 3D film I rendered separately. I had six files for five shots. Two versions of the same moon shot were usable, and I picked the backlit one because it cut better into the next shot. I saved that choice in a CSV. One other clip had an extra zero in its name, so I had to check what was actually in it.

In your last ComfyUI video batch, if you kept an earlier take and then ran that shot again, how did you know which one to pull into the edit the next day?

## 发布前人工复核（存档）

- [GitHub 展示区](https://github.com/Comfy-Org/ComfyUI/discussions/categories/show-and-tell)适合分享制作过程。按 [GitHub 使用政策第 10 节](https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies#10-advertising-on-github)，保留可复现的技术内容，省去广告、试价、预约和索取点赞。发到 Discussions 的展示分类，避开无关 Issue 和他人主题。
- [r/comfyui 公开版规](https://www.reddit.com/r/comfyui/about/rules/)本次未显示完整细则。临发前查看当日置顶、发帖提示、作者利益披露、AI 辅助文案和标签要求。若不允许此类讨论，就跳过。Reddit 正文默认无链接，不在评论里补发推广。
- [前次记录](OUTREACH.md)显示 12 月 24 日已有主帖。公开搜索未检出同名主题，本机缺少原帖跟踪文件，无法据此排除重复。先核对[讨论跟进](http://127.0.0.1:8769/app/#replies)和已发布原文。若原帖已谈到同一问题，在原帖继续交流，勿另发相似主题。
- UMBRA 使用自制渲染器，尚未在真实 ComfyUI 队列上测试。核对页根据填写的记录做判断，画面、时长和音轨由独立工具与人工核查。未声明开源。配图可从[实片验收说明](production/umbra/README.md)所列的首轮报告和终审报告中选择一张，避免任何私人项目资料。

## 可选链接

GitHub 草稿保留一个便于复现的[浏览器核对页](https://reelpreflight.reelpreflight.workers.dev/check/)直链。若社区不允许外链，移除链接并保留文字。需要展示剪辑过程时可改用[英文实片案例](https://reelpreflight.reelpreflight.workers.dev/umbra/)。本机地址不能公开分享。

如果社区明确允许介绍网站和标记来源，可选择 [GitHub 来源首页](https://reelpreflight.reelpreflight.workers.dev/?utm_source=github) 或 [Reddit 来源首页](https://reelpreflight.reelpreflight.workers.dev/?utm_source=reddit)。仅首页使用现有渠道统计，直接访问案例或核对页不会产生首页访问事件。发帖后记录实际帖子链接、时间和渠道，单独整理对方自愿分享的工作流反馈。首页访问量不能代表真实项目使用次数。
