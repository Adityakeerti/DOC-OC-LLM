// From frontend/, build then run node tests/workspace.cjs [dist] with Playwright installed.
// Intercept all requests so even the optional local dataset never leaves the test browser.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const dist = path.resolve(process.argv[2] || 'dist')
const fixtures = ['train', 'val', 'test'].flatMap(split => {
  const file = '../training/data/' + split + '.jsonl'
  if (!fs.existsSync(file)) return []
  return fs.readFileSync(file, 'utf8').trim().split('\n').filter(Boolean).map(line => {
    const record = JSON.parse(line)
    const data = JSON.parse(record.conversations[1].value)
    return { ...data, student_info: { name: 'Test' } }
  })
})
const sample = {
  student_info: { name: 'Test' },
  subjects: [{name: 'Math', theory: 30, practical: 20, total: 81, max_marks: 100}],
  result: {status: 'PASS', total_obtained: 81, maximum_marks: 100, percentage: '81%'}
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH })
  try {
    const page = await browser.newPage()
    page.setDefaultTimeout(5000)
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    let response
    await page.route('**/*', route => {
      const u = new URL(route.request().url())
      if (u.hostname !== 'localhost') return route.abort()
      if (u.pathname === '/process') return route.fulfill({json: response})
      if (u.pathname === '/' || u.pathname.startsWith('/assets/')) {
        return route.fulfill({path: path.join(dist, u.pathname === '/' ? 'index.html' : u.pathname)})
      }
      return route.abort()
    })
    async function render(data, warnings = ['Check subject marks', 'Check identity']) {
      response = { data, warnings }
      await page.goto('http://localhost:8000/')
      await page.getByRole('button', {name: 'Workspace', exact: true}).click()
      await page.locator('input[type=file]').setInputFiles({
        name: 'test.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('stub')
      })
      await page.locator('.result-card').waitFor()
      const text = await page.locator('body').innerText()
      for (const note of warnings) assert.ok(text.includes(note))
      assert.doesNotMatch(text, /Parity Certified|Verification Complete|Arithmetic Valid/)
      assert.equal(await page.locator('.result-card tbody tr').count(), data.subjects.length)
    }
    for (const data of fixtures) await render(data)
    await render(sample, [])
    assert.match(await page.locator('body').innerText(), /Math.*30.*20.*81/)
    assert.deepEqual(errors, [])
    console.log('Workspace smoke checks passed on', fixtures.length, 'stored extracts and synthetic fixtures')
  } finally {
    await browser.close()
  }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
