# ReelPreflight 首轮社区验证

12 月 25 日，站主已发布使用 UMBRA 实片案例的 [GitHub 技术展示和 Reddit 讨论](LAUNCH-POSTS.md)。后续在原帖跟进。下方保留早期调研记录。

2026-12-22 · 下文为招募草稿。12 月 23 日起已参与社区讨论，24 日已发主帖，实际触达以[讨论跟进](http://127.0.0.1:8769/app/#replies)为准。用第一次实际招募的北京时间作为渠道实验第 1 天，另记网址上线日期。先记录渠道、发帖链接与时间，避免把自己的直接访问算成获客。

## 第一条讨论

推荐先了解用户是否需要在队列外对照清单。有人想[把一张图配上 20 条不同提示词做成视频](https://www.reddit.com/r/comfyui/comments/1ypj3jj/any_way_to_batch_processcreate_videos/)，也有人[按行加载 30 条提示词并分别排队](https://www.reddit.com/r/comfyui/comments/1t1f4fa/how_to_run_a_wan_22_t2v_workflow_in_batch_using/)，后者已经解决生成问题。我们尚不清楚产物核对花多少时间。

先在 [r/comfyui](https://www.reddit.com/r/comfyui/) 查看[当日版规](https://www.reddit.com/r/comfyui/about/rules/)和发帖提示。本次公开访问只确认有 Commercial Interest 标签，未能读到完整细则。若不允许产品调研，跳过该社区。不要把下面的问题批量贴到旧帖或 GitHub Issues。

**Reddit 社区讨论草稿 · 不带外链**

> How do you match 20 ComfyUI videos back to 20 prompts?
>
> I’m working on a small tool for checking video batches and I’d like to understand how people already do this.
>
> Think about the last time you queued a bunch of video jobs and came back later. How did you tell which prompt produced which clip, and whether anything was missing?
>
> For example, if you expected shot_07.mp4 and found shot_07_00001_.mp4 and shot_07_00002_.mp4, would you know which one to keep?
>
> I’d especially like to hear from people who have this completely covered with naming conventions or scripts. What works for you?

**Discord · 仅限允许项目反馈的频道**

> Do you check your output folder against a shot list after an overnight ComfyUI run? I’m building ReelPreflight and would love to hear about the last time you did this. What was the slowest step, if any?
>
> I made a browser demo with 20 sample shots. You can try it without signing up or uploading anything. The desktop tool is still a concept. I’m testing a $19 one-time price and there’s no checkout.
>
> https://reelpreflight.reelpreflight.workers.dev/?utm_source=discord

**X · 自有账号草稿**

> How do you spot a missing clip after an overnight ComfyUI batch? I built a 20-shot demo to test a simple checklist. No uploads or signup needed to try it. What would it miss in your workflow?
>
> https://reelpreflight.reelpreflight.workers.dev/?utm_source=x

**有人主动询问原型时的回复 · 仅在允许链接处使用**

> Here’s the interactive example I made. It uses sample filenames and simulates the render. The desktop checker isn’t available yet. I’m considering $19 once if it saves time on real projects. Where would the demo give you a false alarm?
>
> https://reelpreflight.reelpreflight.workers.dev/?utm_source=reddit

## 三个容易改变产品方向的问题

1. [保存节点会附加流水号](https://www.reddit.com/r/comfyui/comments/1vijjlf/how_do_i_stop_the_save_video_node_adding_a_number/)。优先问 “What tells you this is a second take rather than a missing shot?” 如果主要麻烦是版本选择，先验证按镜头分组和可疑匹配标注。
2. [旧版 VideoCombine 有隔夜未保存的报告](https://www.reddit.com/r/comfyui/comments/1bdy95w)。历史个案需要新样本。问 “When did this last happen, and how long did it take you to find the missing output?” 文件存在也无法证明内容正确。
3. [有人自行实现队列恢复](https://www.reddit.com/r/comfyui/comments/1xzs9ii/pretty_wild_that_comfyui_doesnt_auto_save_the/)。问 “After you restore the queue, is there anything left to check by hand?” 如果现有方案足够好，记录为反证。

## 追问与试价

先让创作者讲最近 30 天的一次真实经历，问批量规模、现有方法、耗时与误判，之后再展示原型。对方自愿实测时只需要两列重命名后的虚构文件名，去掉客户名和路径。不要索要视频、账号、密钥或原始工作流。

> Would you be open to trying this on a redacted list of expected and actual filenames? You can replace every project name with an invented ID. Please leave out folders, client details, videos and credentials.

先交付匹配、需复核、未匹配三类结果，让对方指出错误，再单独询问价格。

> After seeing the report, would you pay $19 once to run this locally on your next project? What would you keep using instead?

在本机「产品验证 → 新增访谈」逐人登记。网站上的 Yes、留言、投票、预约及公开讨论均不自动计为有效访谈。第 7 天按渠道复查触达与完成，第 14 天按 [计划](PLAN.md) 决策。未收款时成交为零。
