import assert from 'node:assert/strict'

// Instrument only the isolated test browser. No production debug commands.
export async function watchTown(page) {
  await page.addInitScript(() => {
    window.WebSocket = class extends WebSocket {
      constructor(url, ...args) {
        super(url, ...args)
        if (!String(url).includes('/ws/town')) return
        window.testSocket = this
        let uid
        this.addEventListener('message', (event) => {
          const m = JSON.parse(event.data)
          if (m.type === 'welcome') {
            uid = m.uid
            return
          }
          if (!uid || m.type !== 'state') return
          const me = m.residents.find((p) => p.uid === uid)
          const frame = {
            ...m.self,
            uid,
            x: me.x,
            z: me.z,
            character: me.character_id,
            people: m.residents.length,
            life: m.life,
          }
          if (window.hideAward && frame.stamps >= window.hideAward) {
            window.hiddenResult = frame
            event.stopImmediatePropagation()
            return
          }
          if (window.frame?.uid !== uid) {
            window.previousFrame = window.frame
            window.firstFrame = frame
          }
          window.frame = frame
        })
      }
    }
  })
}

export async function exerciseRecovery(page, restart) {
  const state = () => page.evaluate(() => window.frame)
  const pause = (ms) => page.waitForTimeout(ms)
  const initial = await state()
  assert.ok(initial.character)
  for (const mode of ['offline', 'restart']) {
    const previous = await state()
    async function interrupt(stage, before) {
      const started = Date.now()
      if (mode === 'restart') {
        restart()
      } else {
        await page.context().setOffline(true)
        await page.evaluate(() => window.testSocket.close(4100, 'test interruption'))
        await pause(800)
        await page.context().setOffline(false)
      }
      await page.evaluate(() => {
        window.hideAward = 0
      })
      await page.waitForFunction(
        (old) => window.frame?.uid && window.frame.uid !== old,
        before.uid,
        { timeout: 20000 },
      )
      await page.waitForSelector('#outing')
      // A character can keep walking while Docker starts the kill command.
      // Measure rollback from the last frame received on the previous socket.
      const [last, after] = await page.evaluate(() => [window.previousFrame, window.firstFrame])
      assert.equal(last.uid, before.uid)
      assert.equal(after.character, initial.character)
      assert.equal(after.people, stage === 'award' ? 1 : 2)
      assert.ok(
        Math.hypot(after.x - last.x, after.z - last.z) < 1.7,
        'position rolled back too far',
      )
      if (stage !== 'award') assert.equal(after.task, before.task)
      console.log('PASS', mode, stage, Date.now() - started, 'ms to receive the resumed character')
      return after
    }
    await page.click('#outing')
    await page.selectOption('[aria-label="约见地点"]', 'bench4')
    await page.click('#navigate')
    await page.waitForSelector('#cancel')
    await pause(2200)
    await page.click('#cancel')
    await page.waitForSelector('#cancel', { state: 'hidden' })
    await page.click('#outing')
    await page.selectOption('[aria-label="约见地点"]', 'cafe')
    await page.click('#meet')
    await page.waitForFunction(() => window.frame.task && window.frame.route.length)
    await pause(630)
    const underway = await state()
    assert.ok(underway.route.length)
    const resumed = await interrupt('travel', underway)
    assert.ok(resumed.route.length)
    await page.waitForFunction(() => window.frame.intent.includes('打招呼'))
    const greet = await interrupt('greeting', await state())
    assert.ok(greet.intent.includes('打招呼') || greet.ready)
    await page.waitForSelector('#interact')
    const ready = await state()
    assert.ok(ready.ready)
    if (mode === 'offline') {
      // Drop the claim before it reaches the server. The client must reissue
      // it only when the same task is still ready on the next connection.
      await page.evaluate(() => {
        const socket = window.testSocket
        const send = socket.send.bind(socket)
        socket.send = (payload) => {
          if (JSON.parse(payload).type === 'interact') {
            socket.close(4100, 'claim not delivered')
          } else send(payload)
        }
        window.hideAward = window.frame.stamps + 1
        window.hiddenResult = null
      })
    }
    // Lose every settlement acknowledgement until after the interruption.
    await page.evaluate((n) => {
      window.hiddenResult = null
      window.hideAward = n
    }, previous.stamps + 1)
    await page.click('#interact')
    await page.waitForFunction(() => !!window.hiddenResult)
    const confirmed = await page.evaluate(() => window.hiddenResult)
    if (mode === 'offline') assert.notEqual(confirmed.uid, ready.uid)
    const settled = await interrupt('award', confirmed)
    assert.equal(settled.stamps, previous.stamps + 1)
    assert.equal(settled.last_award.task, ready.task)
    assert.equal(settled.task, null)
    await page.evaluate((task) => {
      for (const request of ['claim-' + task, 'different-' + task]) {
        window.testSocket.send(JSON.stringify({ type: 'interact', place: 'cafe', task, request }))
      }
    }, ready.task)
    await page.waitForFunction((t) => window.frame.receipts['different-' + t], ready.task)
    const retried = await state()
    assert.equal(retried.stamps, previous.stamps + 1)
    assert.equal(
      retried.history.filter((e) => e.text.includes('赴约成功')).length,
      previous.history.filter((e) => e.text.includes('赴约成功')).length + 1,
    )
    await page.getByText('手记', { exact: true }).click()
    assert.equal(await page.textContent('#stamps'), retried.stamps + ' 枚')
    await page.getByText('手记', { exact: true }).click()
  }
}
