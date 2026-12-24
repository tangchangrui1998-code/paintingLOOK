// Test the collection controls independently from the hidden list of observations.
const assert = require('node:assert/strict')

module.exports = async function checkScopeHeader(browser, {origin, mock}) {
  const {state, routeHandler, errors} = mock()
  state.focus = '视频与剪辑'
  const page = await browser.newPage({offline:true, serviceWorkers:'block', locale:'zh-CN'})
  page.setDefaultTimeout(4500)
  page.on('pageerror', error => errors.push(error.message))
  await page.route('**/*', routeHandler)
  try {
    const header = page.locator('.topbar')
    const select = header.locator('.domain-chooser select')
    const manual = header.locator('.manual button')
    const automatic = header.locator('.focus-scope')
    const fit = async width => {
      await page.setViewportSize({width, height:780})
      assert.ok(await header.evaluate(el => el.scrollWidth <= el.clientWidth), 'header overflow at '+width)
      assert.equal(await automatic.isVisible(), true)
      assert.equal(await select.isVisible(), true)
    }
    await page.goto(origin+'/app/#review')
    await select.selectOption('未分类')
    await header.getByText('仅浏览').waitFor()
    assert.ok(await manual.isDisabled())
    await page.goto(origin+'/app/#runs')
    await header.getByText('本页全部领域').waitFor()
    assert.equal(await select.inputValue(), '未分类')
    assert.ok(await manual.isDisabled())
    await select.selectOption('文档与数据')
    assert.equal((await manual.textContent()).trim(), '采集文档与数据线索')
    assert.equal(await automatic.locator('strong').textContent(), '视频与剪辑')
    assert.equal(await automatic.getAttribute('href'), '#settings')
    assert.equal(await header.locator('.automatic button').count(), 0)
    for (const width of [1280, 921, 741, 390, 320]) await fit(width)
    assert.ok(!state.posts.some(p => ['/api/settings/collection','/api/run'].includes(p.pathname)))
    const run = page.waitForResponse(origin+'/api/run')
    await manual.click()
    assert.deepEqual((await run).request().postDataJSON(), {action:'collect',domain:'文档与数据'})

    // An enabled mock shows the default analysis scope even on a global discussion page.
    state.configured = true
    state.running = false
    await page.goto(origin+'/app/#followup')
    await page.reload()
    await header.getByText('本页全部领域').waitFor()
    await select.selectOption('文档与数据')
    await header.getByRole('button',{name:'只做初筛 · 视频与剪辑'}).waitFor()
    for (const width of [320, 390, 741, 921, 1280]) await fit(width)
    state.focus = 'invalid'
    await page.reload()
    await automatic.getByText('配置有误').waitFor()
    assert.ok(await manual.isDisabled())
    assert.ok(await header.locator('.automatic button').isDisabled())
    assert.deepEqual(errors, [])
  } finally {
    await page.close()
  }
  console.log('手动采集、默认领域与全局视图回归通过')
}
