import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
test('隔离数据库业务流程', async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ygyc-js-'))
  process.env.YG_DATA = dir
  process.env.BASE_PATH = '/xbjgl'
  const { server } = await import('../backend/server.js')
  const { db, hash, insert } = await import('../backend/db.js')
  t.after(async () => {
    await new Promise((resolve) => server.close(resolve))
    db.close()
    fs.rmSync(dir, { recursive: true, force: true })
  })
  insert('users', {
    account: 'test',
    name: '测试',
    label: '测试',
    salt: 'salt',
    password_hash: hash('test', 'salt').toString('hex'),
  })
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  let cookie = ''
  async function api(
    path,
    body,
    method = body ? 'POST' : 'GET',
    expected = 200,
  ) {
    const form = body instanceof FormData
    const r = await fetch(
      'http://127.0.0.1:' + server.address().port + '/xbjgl/api/' + path,
      {
        method,
        headers: {
          cookie,
          ...(form ? {} : { 'Content-Type': 'application/json' }),
        },
        body: form ? body : JSON.stringify(body),
      },
    )
    assert.equal(r.status, expected, path)
    if (r.headers.has('set-cookie'))
      cookie = r.headers.get('set-cookie').split(';')[0]
    return r.headers.get('content-type').includes('json') ? r.json() : r.text()
  }
  await api('bootstrap', undefined, 'GET', 401)
  await api('login', { account: 'test', password: 'test' })
  const create = async (type) =>
    (await api('demands', { type, goods: '纸', before: '100', after: '90' }))
      .demand.id
  const d = 'demands/' + (await create('同参议价'))
  const q = (await api(d + '/quotes', { sup: 'A', price: '90' })).demand
    .quotes[0]
  assert.equal(
    (await api(d + '/choose', { quoteId: q.id })).demand.selected,
    'A',
  )
  await api(d + '/feedback', { feedback: 'ok' })
  await api(d + '/order', { selected: 'A', deal: '90' })
  assert.equal((await api('stats')).inquiry.avgDrop, '10.0%')
  const l = 'demands/' + (await create('增参清单'))
  const files = new FormData()
  files.append('files', new Blob(['content']), '附件.txt')
  const f = (await api(l + '/attachments', files)).demand.attachments[0]
  const link = l + '/attachments/' + f.id
  assert.equal(await api(link), 'content')
  await api(link, undefined, 'DELETE')
  await api(link, undefined, 'GET', 404)
  for (let index = 0; index < 6; index++) await api(l + '/step', { index })
  assert.equal((await api(l)).demand.status, '已完成')
  await api(l, undefined, 'DELETE')
  assert.notEqual('demands/' + (await create('增参清单')), l)
  const local = 'demands/' + (await create('本地供应商增品'))
  await api(local + '/local', { sup: 'B', sale: '80' })
  const a = (await api('abnormals', { sup: 'A' })).abnormal
  await api('abnormals/' + a.id, { status: '已闭环' }, 'PUT')
  const i = (await api('issues', { sup: 'B' })).issue
  await api('issues/' + i.id, { repeat: '是' }, 'PUT')
  assert.equal((await api('bootstrap')).counts.issueRepeat, 1)
  assert.equal((await api('demands?mine=1&kw=纸')).total, 3)
  await api('logout', {})
  await api('me', undefined, 'GET', 401)
})
