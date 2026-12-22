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

const extended = {
  student_info: {unique_id: '001', index_no: '002', enrollment_no: '003'},
  subjects: [{name: 'Art', code: '004', category: 'additional', term: '1', credits: 2,
    theory: 30, practical: 20, internal_assessment: 15, total: 65, assessment_status: 'present', total_evidence: 'local_ocr_digits_and_words'}],
  result: {cgpa: 6.5, counting_rule: 'all'},
  calculated: {total_obtained: 65, maximum_marks: 100, percentage: '65%', basis: 'component sum'}
}

async function checkLegacy(browser) {
  const page = await browser.newPage()
  page.setDefaultTimeout(5000)
  let data
  let verification
  const alerts = []
  page.on('dialog', dialog => { alerts.push(dialog.message()); dialog.dismiss() })
  await page.route('**/*', route => {
    const u = new URL(route.request().url())
    if (u.origin !== 'http://review.test') return route.abort()
    if (u.pathname === '/') return route.fulfill({ path: path.resolve('../UI.html') })
    if (u.pathname === '/process') return route.fulfill({ json: {data, verification}, status: data ? 200 : 500 })
    return route.abort()
  })
  await page.goto('http://review.test/')
  const upload = () => page.evaluate(() => handleFile(new File(['stub'], 'test.jpg')))
  for (data of [...fixtures, {...sample, result: {percentage: 0}}]) {
    await upload()
    assert.deepEqual(JSON.parse(await page.locator('#raw-json').textContent()), data)
    assert.equal(await page.locator('#kpi-status').textContent(), data.result?.status || '–')
  }
  assert.equal(await page.locator('#kpi-pct').textContent(), '0%')
  assert.equal(await page.locator('#kpi-latency').textContent(), '–')
  assert.doesNotMatch(await page.locator('body').innerText(), /100%|Zero-Error|Verified/)
  assert.match(await page.locator('#view-benchmark').textContent(), /26\/45/)
  data = extended
  verification = {status: 'review_required', automation_ready: false, corroborated_subject_totals: 1}
  await upload()
  assert.deepEqual(JSON.parse(await page.locator('#raw-json').textContent()).verification, verification)
  assert.match(await page.locator('#warnings-list').textContent(), /Review this extraction before import/)
  verification = undefined
  assert.equal(await page.locator('#subjects-tbody td').nth(3).textContent(), '15')
  assert.match(await page.locator('#info-calculated').textContent(), /65.*component sum/)
  data = null
  await upload()
  assert.equal(alerts.length, 1)
  assert.ok(await page.locator('#results-stream').isHidden())
  assert.ok(await page.locator('#btn-download').isHidden())
  assert.ok(await page.evaluate(() => extractedPayload === null))
  // Model a transport that completes late even when the request was aborted.
  const current = await page.evaluate(async () => {
    const saved = window.fetch
    let release
    window.fetch = () => new Promise(resolve => { release = resolve })
    const late = handleFile(new File(['old'], 'old.jpg'))
    window.fetch = async () => Response.json({ data: { board: 'Current' } })
    await handleFile(new File(['new'], 'new.jpg'))
    release(Response.json({ data: { board: 'Stale' } }))
    await late
    window.fetch = saved
    return extractedPayload.board
  })
  assert.equal(current, 'Current')
  await page.close()
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH })
  try {
    await checkLegacy(browser)
    const page = await browser.newPage()
    page.setDefaultTimeout(5000)
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    let response
    await page.route('**/*', route => {
      const u = new URL(route.request().url())
      if (u.origin !== 'http://192.168.1.10:8000') return route.abort()
      if (u.pathname === '/process') return route.fulfill({json: response})
      if (u.pathname === '/' || u.pathname.startsWith('/assets/')) {
        return route.fulfill({path: path.join(dist, u.pathname === '/' ? 'index.html' : u.pathname)})
      }
      return route.abort()
    })
    async function render(data, warnings = ['Check subject marks', 'Check identity'], pdf = false) {
      response = { data, warnings, image_preview: pdf ? undefined : 'data:image/png;base64,AA==' }
      await page.goto('http://192.168.1.10:8000/')
      await page.getByRole('button', {name: 'Workspace', exact: true}).click()
      assert.match(await page.locator('body').innerText(), /Files are sent to http:\/\/192\.168\.1\.10:8000\/process/)
      await page.locator('input[type=file]').setInputFiles({
        name: pdf ? 'test.pdf' : 'test.jpg', mimeType: pdf ? 'application/pdf' : 'image/jpeg',
        buffer: Buffer.from(pdf ? '%PDF-1.4\n%%EOF' : 'stub')
      })
      await page.locator('.result-card').waitFor()
      const text = await page.locator('body').innerText()
      for (const note of warnings) assert.ok(text.includes(note))
      assert.doesNotMatch(text, /Parity Certified|Verification Complete|Arithmetic Valid/)
      assert.equal(await page.locator('.result-card tbody tr').count(), data.subjects.length)
    }
    await page.goto('http://192.168.1.10:8000/')
    assert.match(await page.locator('body').innerText(), /26 of 45/)
    await page.getByRole('button', {name: 'Architecture & Benchmarks', exact: true}).click()
    assert.match(await page.locator('body').innerText(), /26\/45/)
    for (const data of fixtures) await render(data)
    for (const result of [{status: null}, {}, undefined, null]) {
      await render({...sample, result}, [])
      assert.equal(await page.locator('.metadata-grid .meta-val').last().innerText(), '–')
    }
    const meta = page.locator('.metadata-grid .meta-val')
    const grades = { ...sample, student_info: {dob: '01-01-2000'}, subjects: [{name:'Math', grade:'A1'}] }
    await render({...grades, result: {percentage:'CGPA 10.0'}}, [])
    assert.equal(await meta.nth(2).innerText(), '01-01-2000')
    assert.equal(await meta.nth(6).innerText(), '–')
    assert.equal(await meta.nth(7).innerText(), 'CGPA 10.0')
    assert.equal(await page.locator('tbody td').nth(4).innerText(), '–')
    await render({...sample, result:{percentage:0,total_obtained:0,maximum_marks:100}}, [])
    assert.equal(await meta.nth(6).innerText(), '0 / 100')
    assert.equal(await meta.nth(7).innerText(), '0%')
    await render(sample, [])
    assert.equal(await meta.nth(7).innerText(), '81%')
    assert.match(await page.locator('body').innerText(), /Math.*30.*20.*81/)
    assert.equal(await page.locator('.strip, .doc-overlay-svg').count(), 0)
    assert.doesNotMatch(await page.locator('body').innerText(), /GBNF Constrained|Schema Enforced|0.00s/)
    await page.getByText('Edit Fields', {exact: true}).click()
    await page.locator('.metadata-grid input').first().fill('Corrected')
    const total = page.getByLabel('Total row 1')
    await total.fill('7O')
    assert.ok(await page.getByText('Lock Fields', {exact: true}).isDisabled())
    await total.fill('50')
    await page.getByText('Lock Fields', {exact: true}).click()
    await page.getByText('RFC 8259 JSON', {exact: true}).click()
    const output = JSON.parse(await page.locator('.result-card pre').innerText())
    assert.equal(output.data.student_info.name, 'Corrected')
    assert.equal(output.data.subjects[0].total, 50)
    assert.equal(output.data.result.total_obtained, null)
    assert.equal(output.data.result.percentage, null)
    assert.ok(!('image_preview' in output))
    await render(extended, [])
    const records = await page.locator('.result-card').innerText()
    for (const field of ['001', '002', '003', '004', '6.5', 'additional', 'present', 'Calculated total 65 / 100']) {
      assert.ok(records.includes(field))
    }
    assert.doesNotMatch(await page.locator('body').innerText(), /does not equal/)
    await page.getByText('Edit Fields', {exact: true}).click()
    await page.getByLabel('Internal assessment row 1').fill('14')
    assert.match(await page.locator('body').innerText(), /30 .* 20 .* 14 does not equal 65/)
    await page.getByText('RFC 8259 JSON', {exact: true}).click()
    const reviewed = JSON.parse(await page.locator('.result-card pre').innerText()).data
    assert.equal(reviewed.calculated, null)
    assert.equal(reviewed.result.cgpa, null)
    assert.equal(reviewed.result.counting_rule, 'all')
    assert.deepEqual(reviewed.subjects[0], {...extended.subjects[0], internal_assessment: 14, total_evidence: null})
    await render(sample, [], true)
    assert.match(await page.locator('.doc-stage object').getAttribute('data'), /^blob:/)
    assert.equal(await page.locator('.doc-stage img').count(), 0)
    await page.getByText('Expand PDF').click()
    assert.equal(await page.locator('.doc-modal-content object').count(), 1)
    assert.deepEqual(errors, [])
    console.log('Workspace smoke checks passed on', fixtures.length, 'stored extracts and synthetic fixtures')
  } finally {
    await browser.close()
  }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
