// Playwright CLI run-code snippet. It expects the local Git fixture app on port 8001.
async page => {
  const base = 'http://127.0.0.1:8001'
  await page.goto(base)
  const input = page.getByRole('textbox', { name: 'GitHub 仓库链接' })
  const scan = async (name) => {
    await input.fill('https://github.com/example/' + name)
    const waiting = page.waitForResponse(response => response.url() === base + '/api/v1/scans')
    await page.getByRole('button', { name: '开始体检' }).click()
    const response = await waiting
    if (response.status() !== 200) throw new Error('Fixture scan failed')
    return response.json()
  }
  const priority = page.getByText('优先整改：发现高风险疑似凭据', { exact: true })

  const complete = await scan('local-fixture')
  if (complete.status !== 'completed' || complete.risk_summary.by_severity.high === 0) {
    throw new Error('Fixture must contain a high severity credential finding')
  }
  await priority.waitFor({ state: 'visible' })
  await page.getByRole('combobox', { name: '风险等级' }).selectOption('high')
  await page.getByRole('combobox', { name: '风险类别' }).selectOption('sensitive_information')
  const finding = page.locator('.finding').first()
  await finding.locator('summary').click()
  await finding.getByText('疑似待确认', { exact: true }).waitFor({ state: 'visible' })
  if (!(await finding.innerText()).includes('[REDACTED]')) throw new Error('Evidence was not redacted')

  const responsePromise = page.waitForResponse(response => response.url().endsWith('/api/v1/advice'))
  await page.getByRole('button', { name: '生成 AI 建议' }).click()
  const response = await responsePromise
  if (response.status() !== 503 || await page.locator('.recommendations li').count() === 0) {
    throw new Error('Deterministic recommendations must survive disabled AI')
  }

  const partial = await scan('local-fixture-partial')
  const partialLabel = page.getByText('暂定评分', { exact: true })
  await partialLabel.waitFor({ state: 'visible' })
  await priority.waitFor({ state: 'visible' })
  await page.getByText('超过单文件尺寸上限', { exact: false }).waitFor({ state: 'visible' })
  if (partial.score.confidence !== 'provisional') throw new Error('Missing provisional confidence')

  await page.setViewportSize({ width: 390, height: 844 })
  const dimensions = await page.evaluate(() => ({
    viewport: window.innerWidth, content: document.documentElement.scrollWidth,
  }))
  if (dimensions.content > dimensions.viewport) throw new Error('Mobile layout overflows')

  const route = '**/api/v1/scans'
  await page.route(route, intercepted => intercepted.fulfill({
    status: 502, json: { status: 'failed', error: { code: 'clone_failed', message: 'Synthetic failure' } },
  }), { times: 1 })
  await page.getByRole('button', { name: '开始体检' }).click()
  await page.getByRole('button', { name: '重新体检' }).waitFor({ state: 'visible' })
  if (await page.locator('.score-card').count()) throw new Error('Failed scan rendered a score')

  await page.setViewportSize({ width: 1440, height: 1050 })
  await scan('local-fixture-partial')
  await partialLabel.waitFor({ state: 'visible' })
  await priority.waitFor({ state: 'visible' })
  await page.screenshot({ path: 'docs/screenshots/07-priority-and-partial.png', fullPage: true })
  const longPath = 'src/' + 'nested_'.repeat(45) + 'report.py'
  await page.setViewportSize({ width: 390, height: 844 })
  await page.route(route, async intercepted => {
    const original = await intercepted.fetch()
    const data = await original.json()
    data.findings[0].path = longPath
    await intercepted.fulfill({ response: original, json: data })
  }, { times: 1 })
  await scan('local-fixture')
  await page.locator('.finding-path').filter({ hasText: longPath }).waitFor({ state: 'visible' })
  const mobileWidth = await page.evaluate(() => document.documentElement.scrollWidth)
  if (mobileWidth > 390) throw new Error('Long path overflows on mobile')

  return { priorityAlert: true, redactedEvidence: true, disabledAI: 503, provisional: true,
           failureWithoutScore: true, mobile: dimensions, longPathScrollWidth: mobileWidth }
}
