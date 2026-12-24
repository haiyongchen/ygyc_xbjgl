import { DatabaseSync } from 'node:sqlite'
import fs from 'node:fs'
import path from 'node:path'
import { pbkdf2Sync, randomBytes } from 'node:crypto'
export const root = path.dirname(import.meta.dirname),
  data = path.resolve(process.env.YG_DATA || path.join(root, 'data'))
fs.mkdirSync(data, { recursive: true })
export const db = new DatabaseSync(path.join(data, 'xunjia.db'))
db.exec(
  'PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000; PRAGMA journal_mode=WAL;',
)
db.exec(fs.readFileSync(new URL('./schema.sql', import.meta.url), 'utf8'))
export const zones = JSON.parse(
  fs.readFileSync(new URL('./zones.json', import.meta.url)),
)
export const all = (sql, ...args) => db.prepare(sql).all(...args)
export const get = (sql, ...args) => db.prepare(sql).get(...args)
export const run = (sql, ...args) => db.prepare(sql).run(...args)
export const now = (ms = 0) =>
  new Date(Date.now() + 28800000 + ms)
    .toISOString()
    .slice(0, 16)
    .replace('T', ' ')
export const token = () => randomBytes(24).toString('hex')
export const hash = (password, salt) =>
  pbkdf2Sync(password, salt, 120000, 32, 'sha256')
export function fail(message, status = 400) {
  throw Object.assign(new Error(message), { status })
}
export function transaction(fn) {
  db.exec('BEGIN IMMEDIATE')
  try {
    const result = fn()
    db.exec('COMMIT')
    return result
  } catch (e) {
    db.exec('ROLLBACK')
    throw e
  }
}
// Column names come only from server-side field lists.
export function insert(table, row) {
  const keys = Object.keys(row)
  return run(
    'INSERT INTO ' +
      table +
      ' (' +
      keys.join() +
      ') VALUES (' +
      keys.map(() => '?').join() +
      ')',
    ...Object.values(row),
  )
}
export function update(table, id, row) {
  return run(
    'UPDATE ' +
      table +
      ' SET ' +
      Object.keys(row)
        .map((k) => k + '=?')
        .join() +
      ' WHERE id=?',
    ...Object.values(row),
    id,
  )
}
export function log(kind, id, user, action) {
  insert('logs', { kind, rec_id: id, user, action, time: now() })
}
db.exec(
  "INSERT INTO demand_id_seq(day,seq) SELECT substr(id,3,8),max(cast(substr(id,11) as integer)) FROM demands WHERE id LIKE 'XQ%' GROUP BY substr(id,3,8) ON CONFLICT(day) DO UPDATE SET seq=max(seq,excluded.seq)",
)
export function nextId(table) {
  const day = now().slice(0, 10).replaceAll('-', '')
  const prefix = { demands: 'XQ' + day, issues: 'WT-', abnormals: 'DD' + day }[
    table
  ]
  const n =
    table === 'demands'
      ? get(
          'INSERT INTO demand_id_seq VALUES(?,1) ON CONFLICT(day) DO UPDATE SET seq=seq+1 RETURNING seq',
          day,
        ).seq
      : get(
          'SELECT coalesce(max(cast(substr(id,?) AS INTEGER)),0)+1 n FROM ' +
            table +
            ' WHERE id LIKE ?',
          prefix.length + 1,
          prefix + '%',
        ).n
  return prefix + String(n).padStart(3, '0')
}
export function attachmentDir(id) {
  if (!/^[A-Za-z0-9_-]+$/.test(id)) fail('附件目录不正确')
  const base = path.join(data, 'attachments'),
    dir = path.join(base, id)
  for (const p of [base, dir])
    if (fs.lstatSync(p, { throwIfNoEntry: false })?.isSymbolicLink())
      fail('无效附件目录')
  return dir
}
