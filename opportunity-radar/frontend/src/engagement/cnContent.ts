export type CnPlatform = '知乎' | '小红书'
export type CnFormat = '文章' | '回答' | '笔记'

export type CnDraft = {
  id: string; platform: CnPlatform; format: CnFormat; domain: string
  title: string; body: string; tags: string[]; cover: string; question: string
  published?: string; publishedId?: number
}
export type CnTopic = CnDraft & { label: string; basis: string; source?: string }
export type CnBook = { selected: string; drafts: CnDraft[] }

export const cnFormats: Record<CnPlatform, CnFormat[]> = {
  知乎: ['文章', '回答'],
  小红书: ['笔记'],
}

export const cnPlatformPages = {
  小红书: 'https://creator.xiaohongshu.com/publish/publish?source=official',
  知乎文章: 'https://zhuanlan.zhihu.com/write',
}

export const cnTopics: CnTopic[] = [
  {
    id: 'zh-handoff', platform: '知乎', format: '文章', domain: '视频与剪辑',
    label: 'AI 剪视频省下的时间，后来都花在哪儿了？',
    title: 'AI 剪视频省下的时间，后来都花在哪儿了？',
    basis: '取材于 2026-12-22 知乎专栏《用 AI 剪视频，每条快了 25 分钟，为什么团队一小时都没省？》（有蒜AI实验室）：文中以“防泼水”被写成“waterproof”为例，讲到 AI 改写后的核对成本。',
    source: 'https://zhuanlan.zhihu.com/p/2118736700478439580',
    body: [
      '看到一个视频工作室的例子：一条商品视频的剪辑时间从 1 小时降到 35 分钟，团队却说不清“省下来的时间”去哪了。',
      '',
      '答案不在剪辑软件里，而在剪辑之后。原来英文旁白有客户确认过的稿子；后来部分文案直接由 AI 生成，比如商品页写的是“防泼水”，转成英文却成了“waterproof”。剪辑是快了，但谁去确认卖点有没有被改写？',
      '',
      '这个案例对我最有用的提醒是，省下来的时间常常流到了这三处：',
      '1. 改稿核对：AI 生成的内容，要有人对一遍原始资料；',
      '2. 卖点与素材对位：画面、字幕、旁白说的是不是同一件事；',
      '3. 交接确认：交出去的是成片，还是还要下一个同事再审一遍的半成品？',
      '',
      '以上来自一篇公开专栏里的单个案例，不是统计结论。你们团队用 AI 剪完之后，多出来的那一步是什么？',
    ].join('\n'),
    tags: [], cover: '', question: '',
  },
  {
    id: 'zh-scenes', platform: '知乎', format: '文章', domain: '视频与剪辑',
    label: '第 4 场接不上第 5 场，先查什么？',
    title: 'AI 短片第 4 场接不上第 5 场，先别急着重新生成',
    basis: '取材于 r/aifilmmaking 的 8 场短片讨论，以及 2026-12-24 小红书上「我做AI视频返工最多的3个坑」的公开分享。',
    source: 'https://www.reddit.com/r/aifilmmaking/comments/1yrnpuk/how_are_you_handling_multiscene_ai_videos_without/',
    body: [
      '最近在几个 AI 短片讨论里，反复看到同一种返工：单看每场都不错，接在一起就不对，最后只能重做。',
      '',
      '一位做 8 场短片的创作者提到，候选版本混在下载目录里，文件名还很像；等到剪辑时才发现第 4 场接不上第 5 场。也有创作者说，返工最多的不是生成，而是这三处：字幕配音错位、画面凑数、开头不抓人。',
      '',
      '我现在会先按顺序核对，再决定要不要重生成：',
      '1. 有没有能用但没找到的旧版本：场次、镜头号、版本能不能对上；',
      '2. 是所有版本都接不上，还是只是还没挑到合适的一条；',
      '3. 这一处重做，是因为画面、声音，还是因为前一场的结尾没有留好接口。',
      '',
      '你们在剪辑时遇到过“第 N 场接不上”的情况吗？最后是换旧版本、重生成，还是改剪辑办法？',
      '',
      '这些是公开讨论里的个案和经验，不是行业数据。',
    ].join('\n'),
    tags: [], cover: '', question: '',
  },
  {
    id: 'zh-pricing', platform: '知乎', format: '文章', domain: '视频与剪辑',
    label: '闲鱼上的 AI 视频代做，为什么 1 元起？',
    title: '闲鱼上的 AI 视频代做，为什么 1 元起？',
    basis: '取材于 2026-12-24 闲鱼「AI视频代做」搜索结果（¥1 / ¥1.90 / ¥5 / ¥6.80 起，724 人想要、16059 人想要等）与小红书「AI 视频接单报价」的公开价目。均为个案，不是市场均价。',
    source: 'https://www.goofish.com/search?q=AI%E8%A7%86%E9%A2%91%E4%BB%A3%E5%81%9A',
    body: [
      '在闲鱼搜索“AI视频代做”，综合排序的前几条里，能看到 1 元、1.90 元、5 元、6.80 元这样的标价；有的写着“724 人想要”，有的是“16059 人想要”。只看数字很容易把它当行情价，但点进去会发现：1 元往往是起步价，具体要按素材、时长、修改次数再谈。',
      '',
      '同一天，小红书上一个列了完整价目的帖子写的是：15 秒内 100 元/条、30 秒内 200 元/条、1 分钟内 500 元/条、2 分钟内 1000 元/条。这只是一个人的报价，不能当行业均价，但它说明平台上有“1 元引流价”和正式报价两套体系。',
      '',
      '我更好奇的是：买家在“想要”和私聊里，到底在问什么？你询过价吗，最后让你犹豫的是价格、交付时间，还是不知道自己要买什么？',
      '',
      '以上数字来自 2026-12-24 闲鱼和小红书的公开页面，只是个别帖子，样本很小。',
    ].join('\n'),
    tags: [], cover: '', question: '',
  },
  {
    id: 'xhs-rework', platform: '小红书', format: '笔记', domain: '视频与剪辑',
    label: 'AI视频返工最多的地方，不在生成',
    title: 'AI视频返工最多的地方，不在生成😭',
    basis: '取材于 2026-12-24 小红书笔记「我做AI视频返工最多的3个坑」（哼哼的AI工坊）的公开内容。',
    body: [
      '做 AI 视频，返工最多的不是生成环节，是这几处没查👇',
      '',
      '1️⃣ 字幕配音错位',
      '配音后逐句对时长，字幕跟着声音走；多音字全稿排查，别只改一处。',
      '',
      '2️⃣ 画面凑数',
      '先找对位素材再配画面；实在没对位就用信息卡，别拿无关画面顶上。',
      '',
      '3️⃣ 开头不抓人',
      '前 3 秒给反常识或算账钩子，大字上屏；别先铺垫背景。',
      '',
      '发布前我会再查 5 处：',
      '✓ 字幕配音对齐',
      '✓ 画面文案对位',
      '✓ 多音字',
      '✓ 开头钩子',
      '✓ 手机上看字幕清不清楚',
      '',
      '你做视频返工最多的是哪一步？评论区聊聊～',
    ].join('\n'),
    tags: ['AI视频', '视频剪辑', 'AI实操', '短视频制作', '自媒体干货'],
    cover: 'AI视频返工最多的3个地方', question: '',
  },
  {
    id: 'xhs-quote', platform: '小红书', format: '笔记', domain: '视频与剪辑',
    label: 'AI视频接单报价参考，看完再报价',
    title: 'AI视频接单报价参考｜看完再报价',
    basis: '取材于 2026-09-24 小红书「AI 视频接单报价」（翻译配音Emily，点赞 106 / 收藏 87 / 评论 191）的公开价目。仅为单条自报数据，不是市场均价。',
    source: 'https://www.xiaohongshu.com/explore/6ab4c0fe0000000018013b8f',
    body: [
      '最近刷到一个列得很细的 AI 视频接单报价，抄下来给同样接单的朋友参考：',
      '',
      '🎬 AI 产品宣传（15 秒内）',
      '100 元/条 · 24 小时交付',
      '30 秒内：200 元/条',
      '',
      '📖 剧情 / 创意短片',
      '1 分钟内：500 元/条（2–5 天）',
      '2 分钟内：1000 元/条',
      '',
      '🎞 AI 真人短剧 / 动漫动画',
      '1 分钟内：600 元/条',
      '2 分钟内：1200 元/条',
      '',
      '注意：这是那一位博主自己贴的报价，不是行业均价。接单前建议把改稿次数、素材整理、字幕配音和加急费写清楚。',
      '',
      '你最近接单是按什么报价的？评论区说说～',
    ].join('\n'),
    tags: ['AI视频', 'AI短剧', '视频报价', '短视频制作', 'AI动画'],
    cover: 'AI视频接单报价参考', question: '',
  },
  {
    id: 'xhs-check', platform: '小红书', format: '笔记', domain: '视频与剪辑',
    label: 'AI 短片出片前，我会查这 5 处',
    title: 'AI短片出片前，我会查这5处✅',
    basis: '整理自 2026-12-24 小红书「我做AI视频返工最多的3个坑」里提到的 3 个返工点与 5 条发布前检查。',
    body: [
      'AI 短片出片前，别只盯画面好不好看。最近把几位创作者的返工经验放在一起，发现发布前这几处最容易漏👇',
      '',
      '1️⃣ 字幕和配音对齐：逐句对时长，字幕跟声音走',
      '2️⃣ 画面和文案对位：别拿无关画面凑数',
      '3️⃣ 多音字：全稿排查，别只改一处',
      '4️⃣ 开头 3 秒：有没有让人停下来的钩子',
      '5️⃣ 手机小屏：字幕看着清不清楚',
      '',
      '尤其第 4 条，很多片子不是不好，是前 3 秒没留住人。',
      '',
      '你会把哪一条放在检查清单的第一位？',
    ].join('\n'),
    tags: ['AI视频', 'AI短片', '视频剪辑', '出片检查', 'AIGC'],
    cover: 'AI短片出片前检查清单', question: '',
  },
]

function isText(value: unknown): value is string {
  return typeof value === 'string'
}

export function validCnBook(book: unknown): book is CnBook {
  if (!book || typeof book !== 'object') return false
  const value = book as Partial<CnBook>
  if (!isText(value.selected) || !Array.isArray(value.drafts)) return false
  const ids = new Set<string>()
  return value.drafts.every(d => {
    if (!d || typeof d !== 'object') return false
    const x = d as Partial<CnDraft>
    if (!isText(x.id) || ids.has(x.id) || !isText(x.domain) || !isText(x.title) || !isText(x.body)
      || !isText(x.cover) || !isText(x.question) || !Array.isArray(x.tags)
      || !x.tags.every(isText) || (x.published !== undefined && !isText(x.published))
      || (x.publishedId !== undefined && !Number.isSafeInteger(x.publishedId))) return false
    if (x.platform !== '知乎' && x.platform !== '小红书') return false
    if (x.format !== '文章' && x.format !== '回答' && x.format !== '笔记') return false
    ids.add(x.id)
    return true
  })
}

export function splitTags(value: string) {
  const seen = new Set<string>()
  const tags: string[] = []
  for (const raw of value.split(/[\s,，、]+/)) {
    const tag = raw.replace(/^#+/, '').trim()
    if (tag && !seen.has(tag)) { seen.add(tag); tags.push(tag) }
  }
  return tags
}

export function questionLink(value: string) {
  try {
    const url = new URL(value.trim())
    return (url.protocol === 'https:' && ['www.zhihu.com', 'zhihu.com'].includes(url.hostname)
      && /^\/question\/\d+(?:\/answer\/\d+)?\/?$/.test(url.pathname)) ? url.href : ''
  } catch { return '' }
}

export function cnIssues(draft: CnDraft) {
  const issues: string[] = []
  const title = [...draft.title.trim()].length
  if (!title) issues.push('标题不能为空')
  if (!draft.body.trim()) issues.push('正文不能为空')
  if (draft.platform === '小红书') {
    if (title > 20) issues.push('小红书标题需在 20 字以内')
    if ([...draft.body].length > 1000) issues.push('小红书正文需在 1000 字以内')
    if (draft.tags.length > 10) issues.push('小红书话题标签最多 10 个')
  } else {
    if (title > 100) issues.push('知乎标题需在 100 字以内')
    if ([...draft.body].length > 10000) issues.push('知乎正文需在 10000 字以内')
    if (draft.format === '回答' && !questionLink(draft.question)) {
      issues.push('知乎回答需要填写问题链接，例如 https://www.zhihu.com/question/123')
    }
  }
  return issues
}

export function cnPublishUrl(draft: CnDraft) {
  if (draft.platform === '小红书') return cnPlatformPages.小红书
  return draft.format === '回答' ? questionLink(draft.question) : cnPlatformPages.知乎文章
}

export function cnKind(draft: CnDraft) {
  return draft.format
}

export function cnTopicsFor(platform: CnPlatform | 'all', domain: string) {
  return cnTopics.filter(t => (platform === 'all' || t.platform === platform)
    && (domain === 'all' || t.domain === domain))
}
