import {
  get,
  run,
  all,
  insert,
  update,
  nextId,
  log,
  fail,
  now,
  zones,
  attachmentDir,
  token,
} from './db.js'
import { types, view, list } from './queries.js'
import fs from 'node:fs'
import path from 'node:path'
const steps = [
  '联系电商新增商品',
  '中资确认及zzsku赋码',
  '电商商品编码映射',
  '中资价格区间校验',
  '推送对应专区',
  '回传各专区链接',
]
const text = (v) => String(v ?? '').trim()
const pick = (b, keys) =>
  Object.fromEntries(keys.split(' ').map((k) => [k, text(b[k])]))
function number(v) {
  const s = text(v)
  if (s && !/^\d+(?:\.\d+)?$/.test(s)) fail('数量和金额只能填写数字')
  return s
}
function date(v) {
  const s = text(v).replace('T', ' ')
  if (s && !/^\d{4}-\d\d-\d\d( \d\d:\d\d)?$/.test(s)) fail('日期格式不正确')
  return s
}
function zone(v, old) {
  const z = text(v)
  if (z && z !== old && !zones.zones.some((x) => x.name === z))
    fail('专区请从清单中选择')
  return z
}
const prices = (b) => ({
  before_price: number(b.before),
  after_price: number(b.after),
})
function local(b) {
  return JSON.stringify({
    ...pick(b, 'sup brand'),
    etype: text(b.etype) || '本地供应商',
    market: number(b.market),
    sale: number(b.sale),
    check: number(b.check),
    ordered: text(b.ordered) || '否',
  })
}
function fields(b, r) {
  if (!types.includes(b.type)) fail('业务类型不正确')
  if (!text(b.goods)) fail('请填写商品或清单')
  return {
    ...pick(b, 'unit goods type category origin'),
    zone: zone(b.zone, r?.zone),
    real: text(b.real) || '真实需求',
    urgency: text(b.urgency) || '普通',
    qty: number(b.qty),
    budget: number(b.budget),
    due: date(b.due),
    ...prices(b),
    local_json: b.type === types[3] ? r?.local_json || local({}) : '',
  }
}
function processDemand(r, op, b, user) {
  const id = r.id,
    patch = { last_by: user }
  let action
  switch (op) {
    case 'quotes': {
      if (r.type === types[3]) fail('请登记本地供应商信息')
      const sup = text(b.sup) || '未填写供应商'
      insert('quotes', {
        demand_id: id,
        sup,
        stock: text(b.stock) || '有货',
        price: number(b.price),
        valid: text(b.valid).replace(/(\d)T(?=\d)/, '$1 '),
        lead: text(b.lead),
        push: +(b.push === '是'),
        ...prices(b),
        created_at: now(),
        created_by: user,
      })
      if (r.status === '已登记') patch.status = '报价中'
      action = '登记报价 ' + sup
      break
    }
    case 'choose': {
      const q = get(
        'select * from quotes where demand_id=? and id=?',
        id,
        +b.quoteId || 0,
      )
      if (!q) fail('报价不存在', 404)
      if (q.stock !== '有货') fail('无货报价不能选定')
      run(
        'update quotes set chosen=(id=?) where demand_id=?',
        q.chosen ? -1 : q.id,
        id,
      )
      patch.selected = q.chosen ? '' : q.sup
      if (!['已下单', '已完成'].includes(r.status))
        patch.status = q.chosen ? '报价中' : '已选定'
      action = q.chosen ? '取消选定' : '选定供应商 ' + q.sup
      break
    }
    case 'feedback':
      patch.feedback = text(b.feedback)
      action = '填写询品反馈单'
      break
    case 'links':
      patch.links = text(b.links)
      action = '回传各专区链接'
      break
    case 'order':
      Object.assign(patch, {
        selected: text(b.selected),
        deal: number(b.deal),
        order_time: date(b.orderTime) || now(),
        status: '已下单',
      })
      if (r.local_json)
        patch.local_json = JSON.stringify({
          ...JSON.parse(r.local_json),
          ordered: '是',
        })
      action = '登记下单结果'
      break
    case 'local':
      if (r.type !== types[3]) fail('仅本地供应商增品可登记该信息')
      patch.local_json = local(b)
      patch.selected = text(b.sup) || r.selected
      if (r.status === '已登记' && text(b.sup)) patch.status = '报价中'
      action = '登记本地供应商信息'
      break
    case 'step': {
      const i = b.index,
        values = JSON.parse(r.list_steps)
      if (!Number.isInteger(i) || !steps[i]) fail('上架步骤不正确')
      values[i] = values[i] ? 0 : 1
      patch.list_steps = JSON.stringify(values)
      if (values.every(Boolean)) {
        patch.status = '已完成'
        patch.links = r.links || '已回传专区链接'
      }
      action = (values[i] ? '完成' : '取消') + '上架步骤：' + steps[i]
      break
    }
    default:
      fail('接口不存在', 404)
  }
  update('demands', id, patch)
  log('demand', id, user, action)
}
function filePath(a) {
  const dir = attachmentDir(a.demand_id),
    file = path.join(dir, a.stored_name)
  if (
    path.dirname(file) !== dir ||
    fs.lstatSync(file, { throwIfNoEntry: false })?.isSymbolicLink()
  )
    fail('附件路径错误')
  return file
}
function saveFiles(id, b, user, effects, abnormal) {
  const dir = attachmentDir(abnormal ? 'abnormal-files' : id)
  fs.mkdirSync(dir, { recursive: true })
  const saved = []
  for (const f of b) {
    if (!Buffer.isBuffer(f.bytes) || f.bytes.length > 20 * 1024 * 1024)
      fail('附件无效或超过20MB')
    const filename =
      path
        .basename(f.name)
        .replace(/[\\/:*?"<>|\x00-\x1f]/g, '_')
        .slice(0, 180) || '附件'
    const stored_name = token(),
      file = path.join(dir, stored_name)
    fs.writeFileSync(file, f.bytes, { flag: 'wx' })
    effects.rollback.push(file)
    const metadata = {
      filename,
      stored_name,

      size: f.bytes.length,
      uploaded_by: user,
      uploaded_at: now(),
    }
    if (abnormal)
      insert('abnormal_attachments', { ...metadata, abnormal_id: id })
    else
      insert('attachments', {
        ...metadata,
        demand_id: id,
        storage_path: 'data/attachments/' + id + '/' + stored_name,
      })
    saved.push(filename)
  }

  return saved
}
function attachments(method, r, aid, b, user, effects) {
  const id = r.id
  if (r.type !== types[2]) fail('仅增参清单可管理附件')
  if (method === 'POST' && !aid) {
    if (!Array.isArray(b) || !b.length) fail('没有收到文件')
    const saved = saveFiles(id, b, user, effects, false)
    log('demand', id, user, '上传清单附件 ' + saved.join('、'))
  } else {
    const a = get(
      'select * from attachments where demand_id=? and id=?',
      id,
      aid || '',
    )
    if (!a) fail('附件不存在', 404)
    const file = filePath(a)
    if (method === 'GET') {
      if (!fs.existsSync(file)) fail('附件不存在', 404)
      return { file, filename: a.filename }
    }
    if (method !== 'DELETE') fail('方法不支持', 405)
    effects.commit.push(file)
    run('delete from attachments where id=?', a.id)
    log('demand', id, user, '删除清单附件 ' + a.filename)
  }
}
export function business(method, url, q, b, user, effects) {
  const match =
    /^\/(demands|issues|abnormals)(?:\/([^/]+)(?:\/([a-z]+)(?:\/(\d+))?)?)?$/.exec(
      url,
    )
  if (!match) fail('接口不存在', 404)
  const [, table, key, op, aid] = match,
    kind = table.slice(0, -1)
  let id = key && decodeURIComponent(key)
  const lookup = () => get('select * from ' + table + ' where id=?', id)
  if (!id) {
    if (method === 'GET') return list(table, q, user)
    if (method !== 'POST') fail('方法不支持', 405)
    id = (table === 'abnormals' && text(b.id)) || nextId(table)
    if (lookup()) fail('编号已存在')
    const row = { id, owner: user, last_by: user }
    if (table === 'demands')
      Object.assign(row, fields(b), { time: now(), getter: user })
    if (table === 'abnormals')
      Object.assign(row, pick(b, 'buyer sup cat detail contact plan'), {
        zone: zone(b.zone),
        date: date(b.date) || now(),
      })
    if (table === 'issues')
      Object.assign(row, pick(b, 'sup detail plan sla'), {
        order_id: text(b.order),
        repeat: text(b.repeat) || '否',
      })
    insert(table, row)
    log(
      kind,
      id,
      user,
      '登记' +
        { demands: '需求单', issues: '电商问题点', abnormals: '异常订单' }[
          table
        ],
    )
  } else {
    const r = lookup()
    if (!r) fail('记录不存在', 404)
    if (
      table === 'abnormals' &&
      op === 'attachments' &&
      method === 'GET' &&
      aid
    ) {
      const a = get(
        'SELECT filename,stored_name FROM abnormal_attachments WHERE abnormal_id=? AND id=?',
        id,
        aid,
      )
      if (!a) fail('附件不存在', 404)
      const file = filePath({ ...a, demand_id: 'abnormal-files' })
      if (!fs.existsSync(file)) fail('附件不存在', 404)
      return { file, filename: a.filename }
    }
    if (op && table === 'demands' && op === 'attachments') {
      const download = attachments(method, r, aid, b, user, effects)
      if (download) return download
    } else if (op && table === 'demands' && method === 'POST' && !aid)
      processDemand(r, op, b, user)
    else if (op) fail('方法不支持', 405)
    else if (table === 'demands' && ['DELETE', 'PUT'].includes(method)) {
      if (method === 'DELETE' || b.type !== types[2]) {
        for (const a of all('select * from attachments where demand_id=?', id))
          effects.commit.push(filePath(a))
        run('delete from attachments where demand_id=?', id)
      }
      if (method === 'DELETE') {
        run('delete from demands where id=?', id)
        log(kind, id, user, '删除需求单')
        return {}
      }
      update(table, id, { ...fields(b, r), last_by: user })
      log(kind, id, user, '编辑主单')
    } else if (method === 'PUT') {
      const status = text(b.status) || r.status,
        patch = { status, last_by: user, plan: text(b.plan) }
      if (table === 'issues')
        Object.assign(patch, pick(b, 'detail sla'), {
          repeat: text(b.repeat) || r.repeat,
        })
      else
        Object.assign(patch, {
          up: status === '已升级' ? '是' : text(b.up) || r.up,
          done: date(b.done) || (status === '已闭环' ? now() : ''),
        })
      update(table, id, patch)
      log(
        kind,
        id,
        user,
        '处理' +
          (table === 'issues' ? '问题点' : '异常订单') +
          '，状态为' +
          status,
      )
    } else if (method !== 'GET' || table !== 'demands') fail('方法不支持', 405)
  }
  if (table === 'abnormals' && Array.isArray(b.uploads) && b.uploads.length) {
    const names = saveFiles(id, b.uploads, user, effects, true)
    log(kind, id, user, '上传异常订单附件 ' + names.join('、'))
  }
  return { [kind]: view(table, lookup()) }
}
