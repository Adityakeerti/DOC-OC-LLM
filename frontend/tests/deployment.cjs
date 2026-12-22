// From frontend/, run node tests/deployment.cjs with Playwright installed.
// Build each public configuration and cancel external uploads before any dispatch.
const { chromium } = require('playwright')
const { execFileSync } = require('node:child_process')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const dist = fs.mkdtempSync(path.resolve('node_modules/.deployment-'))

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH })
  try {
    for (const [mode, base, space, destination] of [
      ['api', 'https://api.test/v1', '', 'https://api.test/v1/process'],
      ['space', '', 'example/demo', 'Hugging Face Space example/demo'],
      ['space', '', '', null],
    ]) {
      const marker = 'must_stay_out_of_the_client'
      execFileSync('node_modules/.bin/vite', ['build', '--outDir', dist, '--emptyOutDir'], {
        env: {...process.env, VITE_BACKEND: mode, VITE_HF_SPACE: space, VITE_API_BASE: base, VITE_HF_TOKEN: marker},
      })
      for (const asset of fs.readdirSync(path.join(dist, 'assets'))) {
        assert.ok(!fs.readFileSync(path.join(dist, 'assets', asset)).includes(marker))
      }
      const page = await browser.newPage()
      page.setDefaultTimeout(5000)
      const uploads = []
      const confirmations = []
      page.on('dialog', dialog => { confirmations.push(dialog.message()); dialog.dismiss() })
      await page.route('**/*', route => {
        const u = new URL(route.request().url())
        if (route.request().method() === 'POST') uploads.push(u.origin)
        if (u.origin === 'http://localhost:5174' && (u.pathname === '/' || u.pathname.startsWith('/assets/'))) {
          return route.fulfill({path: path.join(dist, u.pathname === '/' ? 'index.html' : u.pathname)})
        }
        return route.abort()
      })
      await page.goto('http://localhost:5174/')
      await page.getByRole('button', {name: 'Workspace', exact: true}).click()
      const input = page.locator('input[type=file]')
      if (destination) {
        assert.ok((await page.locator('body').innerText()).includes(destination))
        await input.setInputFiles({name: 'test.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('stub')})
        assert.ok(confirmations[0]?.includes(destination))
      } else {
        assert.equal(await input.count(), 0)
      }
      assert.deepEqual(uploads, [])
      await page.close()
    }
    console.log('Deployment routing checks passed')
  } finally {
    await browser.close()
    fs.rmSync(dist, {recursive: true})
  }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
