const assert = require('node:assert/strict')
const { chromium } = require('playwright')

async function run() {
  const browser = await chromium.launch({ channel: 'chrome', headless: true })
  try {
    const student = await browser.newPage()
    await student.goto('http://127.0.0.1:5173')
    await student.getByRole('button', { name: /学生 student/ }).click()
    await student.waitForURL('**/student')
    await student.getByText('混合检索', { exact: false }).last().click()

    const question = `固定的安静时段如何安排？ ${Date.now()}`
    await student.getByPlaceholder('例如：和室友相处不来怎么办？').fill(question)
    const asked = student.waitForResponse(response => response.url().endsWith('/qa/ask') && response.ok())
    await student.getByRole('button', { name: '检索', exact: true }).click()
    const result = (await (await asked).json()).data
    assert.ok(result.evidences.length)
    await student.locator('.ev-card').first().click()
    await student.getByRole('button', { name: '收藏证据', exact: true }).click()
    await student.getByText('已收藏', { exact: true }).waitFor()

    await student.getByRole('button', { name: '纠错反馈', exact: true }).click()
    const prompt = student.getByRole('dialog', { name: '提交纠错反馈' })
    const message = `联调反馈 ${Date.now()}`
    await prompt.locator('textarea').fill(message)
    await prompt.getByRole('button', { name: '确定' }).click()
    await student.getByText('反馈已提交', { exact: true }).waitFor()
    await student.keyboard.press('Escape')

    await student.getByRole('button', { name: '历史', exact: true }).click()
    const history = student.locator('.history-item').filter({ hasText: question }).first()
    await history.getByRole('button', { name: '回看问答与证据' }).click()
    await student.locator('.ev-card').first().waitFor()
    await student.getByRole('button', { name: '历史', exact: true }).click()
    await history.getByRole('button', { name: '清除会话' }).click()
    await student.getByRole('dialog', { name: '清除会话' }).getByRole('button', { name: '确定' }).click()
    await history.waitFor({ state: 'hidden' })
    await student.keyboard.press('Escape')
    await student.getByRole('button', { name: '收藏与反馈' }).click()
    await student.getByText(message, { exact: false }).waitFor()
    const cancel = student.getByRole('button', { name: '取消收藏' }).first()
    await cancel.click()

    const admin = await browser.newPage()
    await admin.goto('http://127.0.0.1:5173')
    await admin.getByRole('button', { name: /管理员 admin/ }).click()
    await admin.waitForURL('**/admin')
    await admin.getByRole('tab', { name: '读者反馈' }).click()
    const row = admin.getByRole('row').filter({ hasText: message })
    await row.getByRole('button', { name: '标为已处理' }).click()
    await row.getByText('已处理', { exact: true }).waitFor()
    console.log('PASS | 浏览器历史证据、清除会话、收藏与取消收藏、反馈提交与处理')
  } finally {
    await browser.close()
  }
}

run().catch(error => {
  console.error(error)
  process.exitCode = 1
})
