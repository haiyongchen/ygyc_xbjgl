import { unzipSync, zipSync, strFromU8, strToU8 } from 'fflate'
import read, { readSheetNames } from 'read-excel-file/node'
import { parseArgs } from 'node:util'
import fs from 'node:fs'
import path from 'node:path'
import { get, all, run, transaction, zones, nextId, log, insert } from './db.js'
const { values: args } = parseArgs({
  options: {
    year: { type: 'string' },
    old: { type: 'string' },
    new: { type: 'string' },
    report: { type: 'string' },
  },
})
if (!args.old || !args.new)
  throw Error('请指定 --new 新表.xlsx --old 旧表.xlsx')
const report = {
  tabs: {},
  assumedYear: args.year,
  normalizedDates: [],
  skippedRows: [],
  emptyStringCells: 0,
  aliases: Object.create(null),
  keptZones: Object.create(null),
}
const history = '历史导入'
function skip(reason) {
  throw Object.assign(new Error(reason), { skip: true })
}
function date(raw, optional = false) {
  if (!raw && optional) return ''
  const m = raw
    .replace(/\s+/g, ' ')
    .match(
      /^(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?(?:[ T]?(\d{1,2})[:：](\d{2})(?::\d{2})?)?$/,
    )
  if (!m) skip('日期无法可靠识别')
  const pad = (v) => v.padStart(2, '0')
  const d = m[1] + '-' + pad(m[2]) + '-' + pad(m[3])
  if (
    !Number.isFinite(Date.parse(d)) ||
    new Date(d).toISOString().slice(0, 10) !== d ||
    +m[4] > 23 ||
    +m[5] > 59
  )
    skip('无效日期')
  return d + (m[4] ? ' ' + pad(m[4]) + ':' + m[5] : '')
}
function zone(z) {
  if (!z || zones.zones.some((a) => a.name === z)) return z
  if (Object.hasOwn(zones.aliases, z))
    return (report.aliases[z] = zones.aliases[z])
  report.keptZones[z] = (report.keptZones[z] || 0) + 1
  return z
}
function num(s) {
  const value = s.replaceAll(',', '')
  if (value && !/^\d+(\.\d+)?$/.test(value)) skip('数量或价格不是单一数字')
  return value
}
function parseGroup(name, old, rows) {
  const h = rows[0].cells,
    local = old && name === '本地供应商增参商品'
  const base = { owner: history, last_by: history }
  if (name.includes('异常')) {
    const id = h[old ? 1 : 0].replaceAll('\u2005', '').trim(),
      sup = h[old ? 2 : 4],
      detail = h[old ? 3 : 6]
    if (!id || !sup || !detail || /xxxxx|测试订单/.test(id + detail))
      skip('缺失信息或示例订单')
    const status = old
      ? /处理完/.test(h[8])
        ? '已闭环'
        : '处理中'
      : h[11] || '处理中'
    if (!['已闭环', '处理中', '已升级'].includes(status))
      skip('无法识别处理状态')
    return [
      'abnormals',
      {
        ...base,
        id,
        sup,
        detail,
        status,
        date: date(h[old ? 0 : 1]),
        contact: h[old ? 5 : 8],
        plan: old ? h[7] : h[10] || h[14],
        up: !old && ['是', '否'].includes(h[12]) ? h[12] : '',
        ...(old
          ? {}
          : {
              zone: zone(h[2]),
              buyer: h[3],
              cat: h[5],
              done: date(h[13], true),
            }),
      },
    ]
  }
  if (name.includes('问题')) {
    const sup = h[1],
      detail = h[old ? 0 : 2]
    if (!sup || !detail) skip('缺少供应商或问题详情')
    return [
      'issues',
      {
        ...base,
        sup,
        detail,
        status: '',
        repeat: !old && ['是', '否'].includes(h[6]) ? h[6] : '',
        ...(old ? {} : { order_id: h[0], plan: h[3], sla: h[4] }),
      },
    ]
  }
  const goods = h[local ? 4 : old ? 1 : 3],
    time = date(h[0])
  if (!goods || /需求清单[AB]|xxxxx|测试订单/.test(goods))
    skip('缺少商品或示例行')
  if (local) {
    const sale = num(h[9]),
      sup = h[2],
      ordered = h[13] === '是'
    if (!sale || !sup || sup.startsWith('本地供应商'))
      skip('缺少销售定价或供应商')
    const info = {
      sup,
      etype: h[3],
      brand: [h[5], h[6]].filter(Boolean).join(' / '),
      market: num(h[8]),
      sale,
      check: num(h[10]),
      ordered: ordered ? '是' : '否',
    }
    return [
      'demands',
      {
        ...base,
        goods,
        time,
        getter: history,
        type: '本地供应商增品',
        status: ordered ? '已下单' : '报价中',
        selected: sup,
        deal: ordered ? sale : '',
        local_json: JSON.stringify(info),
      },
    ]
  }
  const same = !old && name.includes('同参'),
    quotes = []
  if (same && !h[5]) skip('缺原供应商')
  const clean = (s) => (['/', '—', '-'].includes(s) ? '' : s)
  for (const { cells: r } of rows) {
    const sup = r[old ? 3 : same ? 7 : 8]
    if (!sup) {
      if (old && r[4]) skip('缺供应商')
      continue
    }
    if (same) {
      const before_price = num(r[8]),
        after_price = num(r[9]),
        empty = r[11] === '未报价'
      quotes.push({
        sup,
        before_price,
        after_price,
        price: empty ? '' : after_price || before_price,
        stock: empty ? '无货' : '有货',
        chosen: +['已下单', '已选定'].includes(r[11]),
      })
    } else {
      const raw = clean(r[old ? 4 : 10]),
        empty = ['无货', '无', '未报价'].includes(raw),
        price = empty ? '' : num(raw)
      if (!old && !['有货', '无货', '', '未报价', '/'].includes(r[9]))
        skip('供货状态不明')
      const stock =
        !old && ['有货', '无货'].includes(r[9])
          ? r[9]
          : empty
            ? '无货'
            : price
              ? '有货'
              : ''
      quotes.push({
        sup,
        price,
        stock,
        chosen: +['是', '选定'].includes(r[old ? 11 : 14]),
        push: +(r[old ? 6 : 15] === '是'),
        valid: old ? '' : clean(r[12]),
        lead: old ? '' : clean(r[13]),
      })
    }
  }
  if (same && !quotes.length) skip('缺少供应商')
  const selected = quotes.find((q) => q.chosen)?.sup || '',
    order_time = same ? '' : date(h[old ? 12 : 17], true)
  const owner = old
    ? history
    : ['张琪瑶', '吴宇飞', '朱晓野'].includes(h[6])
      ? '运营-' + h[6]
      : h[6] || history
  const status = old
    ? order_time
      ? '已下单'
      : selected
        ? '已选定'
        : quotes.length
          ? '报价中'
          : '已登记'
    : { 已报价: '报价中', 已下单: '已下单', 已完结: '已完成' }[
        h[same ? 11 : 18]
      ] || (!same && quotes.length ? '报价中' : '已登记')
  return [
    'demands',
    {
      time,
      goods,
      zone: zone(h[old ? 2 : 1]),
      owner,
      last_by: owner,
      getter: owner,
      status,
      selected,
      order_time,
      type: same ? '同参议价' : '增参单个',
      unit: old ? '' : h[2],
      qty: old ? '' : num(h[4]),
      ...(same
        ? { origin: h[5], before_price: num(h[8]), after_price: num(h[9]) }
        : old
          ? {}
          : {
              budget: ['无', '暂无'].includes(h[5]) ? '' : num(h[5]),
              real: h[7],
              feedback: clean(h[16]),
            }),
    },
    quotes,
  ]
}
function importSheet({ name, old, rows, file }) {
  const tab = (report.tabs[file + ' / ' + name] = {
    looked: rows.length,
    entered: 0,
    skipped: 0,
    reasons: {},
  })
  const allowed = old
    ? ['商品问题', '异常订单', '本地供应商增参商品', '电商增参商品'].includes(
        name,
      )
    : /同参|单个|异常|问题点/.test(name)
  const groups = []
  for (const row of rows) {
    const h = row.cells
    const continuation = old
      ? name === '电商增参商品' && !h[0] && !h[1] && !h[2]
      : /同参|单个/.test(name) && !h[0] && !h[3]
    if (continuation && groups.length) groups.at(-1).push(row)
    else groups.push([row])
  }
  for (const group of groups)
    try {
      if (!allowed) skip('示例清单、信息不足或不在导入范围')
      normalizeDates(name, old, group)
      const [table, row, quotes = []] = parseGroup(name, old, group)
      const source_key = [
        old ? 'old' : 'new',
        name,
        row.id || group[0].index,
      ].join(':')
      if (
        get(
          'select 1 from ' + table + ' where source_key=? or id=?',
          source_key,
          row.id || '',
        )
      )
        skip('此前已导入或订单编号重复')
      const id = row.id || nextId(table)
      insert(table, { ...row, id, source_key })
      for (const q of quotes)
        insert('quotes', {
          ...q,
          demand_id: id,
          created_at: row.time,
          created_by: row.owner,
        })
      log(table.slice(0, -1), id, history, '历史数据导入')
      tab.entered += group.length
    } catch (e) {
      if (!e.skip) throw e
      report.skippedRows.push({
        sheet: name,
        rows: group.map((r) => r.index),
        reason: e.message,
      })
      tab.skipped += group.length
      tab.reasons[e.message] = (tab.reasons[e.message] || 0) + group.length
    }
}
if (args.year && !/^20\d{2}$/.test(args.year)) throw Error('请指定四位年份')

// 腾讯文档导出时可能给空白单元格设置了共享字符串类型，却没有相应索引。
function workbook(file) {
  const bytes = fs.readFileSync(file)
  const entries = unzipSync(bytes)
  let changed = false
  for (const key of Object.keys(entries)) {
    if (!/^xl\/worksheets\/sheet\d+\.xml$/.test(key)) continue
    const xml = strFromU8(entries[key])
    const clean = xml.replace(/<c\b[^>]*\st="s"[^>]*\/>/g, (tag) => {
      report.emptyStringCells++
      return tag.replace(/\st="s"/, '')
    })
    if (clean !== xml) {
      changed = true
      entries[key] = strToU8(clean)
    }
  }
  return changed ? Buffer.from(zipSync(entries, { level: 1 })) : bytes
}
function normalizeDates(name, old, group) {
  const row = group[0],
    h = row.cells
  const cols = name.includes('异常')
    ? old
      ? [0]
      : [1, 13]
    : name.includes('问题')
      ? []
      : old
        ? name === '电商增参商品'
          ? [0, 12]
          : [0]
        : name.includes('单个')
          ? [0, 17]
          : [0]
  for (const col of cols) {
    const original = h[col]
    if (!original) continue
    let normalized = original,
      assumed = false
    if (/^(4\d{4})(\.\d+)?$/.test(original)) {
      normalized = new Date(
        Math.round((Number(original) - 25569) * 86400) * 1000,
      )
        .toISOString()
        .slice(0, 16)
        .replace('T', ' ')
        .replace(/ 00:00$/, '')
    } else if (old) {
      const m = original.match(
        /^(?:(20\d\d)[./年-])?(\d{1,2})[-./月](\d{1,2})日?(?:\s+(\d{1,2}[:：]\d\d))?\s*(?:[\u4e00-\u9fff]{2,4})?$/,
      )
      if (m && (m[1] || args.year)) {
        assumed = !m[1]
        normalized =
          (m[1] || args.year) +
          '-' +
          m[2] +
          '-' +
          m[3] +
          (m[4] ? ' ' + m[4] : '')
      }
    }
    if (normalized !== original) {
      h[col] = date(normalized)
      report.normalizedDates.push({
        sheet: name,
        row: row.index,
        column: col + 1,
        original,
        value: h[col],
        assumedYear: assumed,
      })
    }
  }
}
const sheets = []
for (const old of [false, true]) {
  const file = old ? args.old : args.new
  const bytes = workbook(file)
  for (const name of await readSheetNames(bytes)) {
    const headers =
      old && name === '商品问题'
        ? 0
        : old && name === '本地供应商增参商品'
          ? 2
          : 1
    const raw = await read(bytes, { sheet: name, trim: false })
    const rows = raw
      .map((r, i) => ({
        index: i + 1,
        cells: Array.from({ length: 21 }, (_, j) =>
          r[j] instanceof Date
            ? r[j]
                .toISOString()
                .slice(0, 16)
                .replace('T', ' ')
                .replace(/ 00:00$/, '')
            : String(r[j] ?? '').trim(),
        ),
      }))
      .filter((r) => r.index > headers && r.cells.some(Boolean))
    sheets.push({ name, file: path.basename(file), old, rows })
  }
}
transaction(() => {
  for (const t of ['demands', 'abnormals', 'issues'])
    if (
      !all('pragma table_info(' + t + ')').some((c) => c.name === 'source_key')
    )
      run(
        'alter table ' + t + " add column source_key text not null default ''",
      )
  for (const sheet of sheets) importSheet(sheet)
})
const output = JSON.stringify(report, null, 2)
if (args.report) fs.writeFileSync(args.report, output)
console.log(output)
