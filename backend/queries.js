import { all, get } from './db.js'
export const types = ['同参议价', '增参单个', '增参清单', '本地供应商增品']
export function view(table, row) {
  const {
    source_key,
    last_by,
    order_id,
    local_json,
    list_steps,
    before_price,
    after_price,
    order_time,
    ...item
  } = row
  item.lastBy = last_by
  item.logs = all(
    'select time,user,action from logs where kind=? and rec_id=? order by id desc',
    table.slice(0, -1),
    row.id,
  )
  if (table === 'abnormals')
    item.attachments = all(
      'select id,filename as name,size,uploaded_by as uploadedBy,uploaded_at as uploadedAt from abnormal_attachments where abnormal_id=? order by id',
      row.id,
    )
  if (table === 'issues') item.order = order_id
  if (table === 'demands')
    Object.assign(item, {
      before: before_price,
      after: after_price,
      orderTime: order_time,
      list: JSON.parse(list_steps || '[0,0,0,0,0,0]'),
      local: JSON.parse(local_json || 'null'),
      quotes: all(
        'select id,sup,stock,price,valid,lead,chosen,push,before_price as "before",after_price as "after",created_at as createdAt,created_by as "by" from quotes where demand_id=? order by id',
        row.id,
      ).map((q) => ({ ...q, push: !!q.push, chosen: !!q.chosen })),
      attachments: all(
        'select id,filename as name,storage_path as storage,size,uploaded_by as uploadedBy,uploaded_at as uploadedAt from attachments where demand_id=? order by id',
        row.id,
      ),
    })
  return item
}
export function list(table, q, user) {
  const isDemand = table === 'demands',
    args = [],
    terms = ['1']
  if (q.mine === '1') {
    terms.push(isDemand ? "coalesce(nullif(owner,''),getter)=?" : 'owner=?')
    args.push(user)
  }
  let typeCounts
  if (isDemand) {
    if (q.kw?.trim()) {
      const fields = ['id', 'goods', 'unit', 'getter', 'zone']
      terms.push(
        '(' +
          fields.map((f) => 'instr(lower(' + f + '),lower(?))>0').join(' OR ') +
          ')',
      )
      args.push(...fields.map(() => q.kw.trim()))
    }
    typeCounts = Object.fromEntries(['全部', ...types].map((k) => [k, 0]))
    for (const r of all(
      'select type,count(*) n from demands where ' +
        terms.join(' AND ') +
        ' group by type',
      ...args,
    )) {
      typeCounts[r.type] = r.n
      typeCounts.全部 += r.n
    }
    if (q.type && q.type !== '全部') {
      terms.push('type=?')
      args.push(q.type)
    }
  }
  const from = ' FROM ' + table + ' WHERE ' + terms.join(' AND ')
  const total = get('select count(*) n' + from, ...args).n
  const size = [20, 50, 100].includes(+q.size) ? +q.size : 20,
    pages = Math.max(1, Math.ceil(total / size)),
    page = Math.min(pages, Math.max(1, Math.floor(+q.page) || 1))
  const sort = {
    demands: 'time desc,id desc',
    abnormals: 'date desc,id desc',
    issues: 'id desc',
  }[table]
  const items = all(
    'select *' + from + ' order by ' + sort + ' limit ? offset ?',
    ...args,
    size,
    (page - 1) * size,
  ).map((r) => view(table, r))
  return { items, total, page, size, pages, typeCounts }
}
export function counts() {
  return get(
    "select (select count(*) from demands) demands,(select count(*) from abnormals where status!='已闭环') abnormalOpen,(select count(*) from issues where repeat='是') issueRepeat",
  )
}
function groups(values) {
  const m = new Map()
  for (const v of values) m.set(v, (m.get(v) || 0) + 1)
  return [...m]
}
export function stats() {
  const demands = all(
    "select d.*,q.first from demands d left join (select demand_id,min(nullif(created_at,'')) as first from quotes group by demand_id) q on d.id=q.demand_id order by time desc",
  )
  const quotes = all('select sup from quotes'),
    ab = all('select * from abnormals'),
    issues = all('select * from issues')
  const drops = demands
    .filter(
      (d) =>
        d.type === '同参议价' &&
        +d.before_price > 0 &&
        d.after_price &&
        Number.isFinite(+d.after_price),
    )
    .map((d) => 100 * (1 - d.after_price / d.before_price))
  const response = demands.map(({ id, time, first }) => {
    const h =
      (Date.parse(first?.replace(' ', 'T') + 'Z') -
        Date.parse(time.replace(' ', 'T') + 'Z')) /
      3600000
    return {
      id,
      time,
      first: first || '—',
      duration: !first
        ? '尚未报价'
        : h >= 0 && time.length >= 16 && first.length >= 16
          ? h.toFixed(1) + '小时'
          : '—',
    }
  })
  const handle = ab.map(({ id, date, done, status }) => {
    const days =
      (Date.parse(done.slice(0, 10)) - Date.parse(date.slice(0, 10))) / 86400000
    return {
      id,
      date,
      done: done || '—',
      status,
      duration: !done ? '未完结' : days >= 0 ? days + '天' : '—',
    }
  })
  return {
    inquiry: {
      demandCount: demands.length,
      quoteCount: quotes.length,
      selected: demands.filter((d) => d.selected).length,
      ordered: demands.filter((d) => d.deal).length,
      avgDrop: drops.length
        ? (drops.reduce((a, b) => a + b) / drops.length).toFixed(1) + '%'
        : '—',
      byZone: groups(demands.map((d) => d.zone || '未填专区')),
      byGetter: groups(demands.map((d) => d.getter || '未填获取人')),
      bySup: groups([
        ...quotes.map((q) => q.sup),
        ...demands
          .map((d) => JSON.parse(d.local_json || 'null')?.sup)
          .filter(Boolean),
      ]),
      response,
    },
    after: {
      abnormalCount: ab.length,
      openAb: ab.filter((a) => a.status !== '已闭环').length,
      upAb: ab.filter((a) => a.up === '是').length,
      repeat: issues.filter((i) => i.repeat === '是').length,
      issueCount: issues.length,
      cats: groups(ab.map((a) => a.cat || '未分类')),
      issues: issues.map((i) => [
        i.sup + (i.repeat === '是' ? '（重复）' : ''),
        1,
      ]),
      handle,
    },
  }
}
