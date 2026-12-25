// Exercise the local test_workflow --browser server without opening a platform.
const assert = require('node:assert/strict')

async function checkDomesticOutreach(page, base) {
  await page.goto(base + '/app/#review')
  const menu = id => page.locator('#navigation a[href="#' + id + '"]')
  const tab = id => page.locator('.subnav a[href="#' + id + '"]')
  await menu('cn-outreach').click()
  await page.locator('.subnav a[href="#cn-posts"][aria-current="page"]').waitFor()

  const editor = page.locator('.cn-posts')
  const cards = editor.locator('.post-list .eg-ticket')
  const body = editor.locator('#cn-post-body')
  const title = editor.locator('#cn-post-title')
  const link = editor.getByLabel('发布后的链接', {exact: true})
  const day = editor.getByLabel('发布日期', {exact: true})
  await body.waitFor()
  await link.fill('https://zhuanlan.zhihu.com/p/999001')
  await day.fill('2000-01-01')
  await cards.nth(1).click()
  assert.equal(await link.inputValue(), '')
  assert.notEqual(await day.inputValue(), '2000-01-01')
  const url = 'https://zhuanlan.zhihu.com/p/999002'
  const text = '此正文只应保存在浏览器。'
  const heading = '独立草稿登记测试'
  await title.fill(heading)
  await body.fill(text)
  await page.reload()
  assert.equal(await body.inputValue(), text)
  await link.fill(url)

  // Pause the real POST before it reaches the fixture. No timer-based race.
  const endpoint = base + '/api/cn-outreach'
  let release
  const gate = new Promise(resolve => { release = resolve })
  const delay = async route => {
    if (route.request().method() === 'POST') await gate
    await route.fallback()
  }
  await page.route(endpoint, delay)
  const posted = request => request.method() === 'POST' && request.url() === endpoint
  const response = page.waitForResponse(result => posted(result.request()))
  try {
    const [request] = await Promise.all([
      page.waitForRequest(posted),
      editor.getByRole('button', {name: '登记已发布', exact: true}).click(),
    ])
    const payload = request.postDataJSON()
    assert.equal(payload.url, url)
    assert.equal(payload.title, heading)
    assert.ok(!request.postData().includes(text))
    for (const control of [title, body, link, day, cards.first()]) {
      assert.ok(await control.isDisabled(), '登记请求尚未完成时需保护当前草稿')
    }
  } finally {
    release()
    await page.unroute(endpoint, delay)
  }
  const saved = await (await response).json()
  assert.ok(Number.isSafeInteger(saved.id))
  await editor.locator('a[href="' + url + '"]').waitFor()
  await editor.getByText(text, {exact: true}).waitFor()
  await menu('followup').click()
  await tab('cn-tracking').click()
  const tracked = page.locator('.cn-tracking')
  await tracked.locator('.eg-ticket').filter({hasText: heading}).click()
  const association = tracked.getByRole('link', {name: '关联实验'})
  const target = '#cn-experiments?published=' + saved.id
  assert.equal(await association.getAttribute('href'), target)
  await association.click()
  await page.waitForURL(base + '/app/' + target)
  await page.locator('.subnav a[href="#cn-experiments"][aria-current="page"]').waitFor()

  // Keep the draft after removing the local registration, then verify a refresh too.
  await menu('cn-outreach').click()
  await tab('cn-replies').click()
  const row = page.locator('.cn-replies .cn-published li').filter({hasText: heading})
  assert.equal(await row.getByRole('link', {name: '关联实验'}).getAttribute('href'), target)
  page.once('dialog', dialog => dialog.accept())
  await row.getByRole('button', {name: '删除'}).click()
  await row.waitFor({state: 'detached'})
  await tab('cn-posts').click()
  await editor.getByText(/原登记已删除/).waitFor()
  assert.ok(await body.isEditable())
  assert.equal(await body.inputValue(), text)
  await body.fill(text + '可继续修改。')
  await page.reload()
  assert.equal(await body.inputValue(), text + '可继续修改。')
}

module.exports = checkDomesticOutreach
