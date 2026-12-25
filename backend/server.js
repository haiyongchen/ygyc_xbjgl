import http from 'node:http'
import { timingSafeEqual } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import {
  get,
  run,
  insert,
  transaction,
  now,
  token,
  hash,
  fail,
  zones,
} from './db.js'
import { stats, counts } from './queries.js'
import { business } from './business.js'
const prefix = (process.env.BASE_PATH ?? '/xbjgl')
  .replace(/\/+$/, '')
  .replace(/^([^/])/, '/$1')
if (!/^(\/[\w~-][\w.~-]*)*$/.test(prefix)) throw Error('BASE_PATH 无效')
const cookie = (id, base) =>
  'ygyc_session=' +
  id +
  '; HttpOnly; SameSite=Lax; Path=' +
  (base || '/') +
  '; Max-Age=' +
  (id ? 1209600 : 0)
function api(req, res, route, q, b, effects, base) {
  const sid =
    req.headers.cookie?.match(/(?:^|;\s*)ygyc_session=([a-f0-9]+)/)?.[1] || ''
  const method = req.method
  if (route === '/login' && method === 'POST') {
    const row = get(
      'select * from users where account=?',
      String(b.account || '').trim(),
    )
    if (
      !row ||
      !timingSafeEqual(
        hash(String(b.password || ''), row.salt),
        Buffer.from(row.password_hash, 'hex'),
      )
    )
      fail('账号或密码不正确', 401)
    const id = token()
    insert('sessions', {
      token: id,
      user_id: row.id,
      expires_at: now(1209600000),
    })
    res.setHeader('Set-Cookie', cookie(id, base))
    return { user: { account: row.account, name: row.name, label: row.label } }
  }
  if (route === '/logout' && method === 'POST') {
    run('delete from sessions where token=?', sid)
    res.setHeader('Set-Cookie', cookie('', base))
    return {}
  }
  const user = get(
    'select account,name,label from users join sessions on users.id=sessions.user_id where token=? and expires_at>?',
    sid,
    now(),
  )
  if (!user) fail('请先登录', 401)
  if (method === 'GET') {
    if (route === '/me') return { user }
    if (route === '/bootstrap') return { user, counts: counts() }
    if (route === '/zones') return { zones: zones.zones.map((z) => z.name) }
    if (route === '/stats') return stats()
  }
  return business(method, route, q, b, user.label, effects)
}
async function body(req) {
  const chunks = []
  let size = 0
  const type = req.headers['content-type'] || '',
    multi = type.startsWith('multipart/form-data')
  for await (const chunk of req) {
    size += chunk.length
    if (size > (multi ? 64 : 2) * 1024 * 1024) fail('请求体过大', 413)
    chunks.push(chunk)
  }
  if (!size) return {}
  const raw = Buffer.concat(chunks)
  if (multi) {
    const form = await new Response(raw, {
      headers: { 'Content-Type': type },
    }).formData()
    const files = await Promise.all(
      [...form.values()]
        .filter((f) => f instanceof File)
        .map(async (f) => ({
          name: f.name,
          bytes: Buffer.from(await f.arrayBuffer()),
        })),
    )
    if (!form.has('record')) return files
    const fields = JSON.parse(form.get('record'))
    if (!fields || typeof fields !== 'object' || Array.isArray(fields))
      fail('订单数据不正确')
    return { ...fields, uploads: files }
  }
  if (!type.startsWith('application/json')) fail('需要 JSON', 415)
  const obj = JSON.parse(raw)
  if (!obj || Array.isArray(obj) || typeof obj !== 'object')
    fail('请求体必须是对象')
  return obj
}
function serve(res, route) {
  const file = route === '/' ? 'index.html' : route.slice(1)
  if (!/^[\w.-]+\.(html|js|css|svg|png|woff2)$/.test(file))
    fail('文件不存在', 404)
  const p = path.join(import.meta.dirname, 'static', file)
  if (!fs.existsSync(p)) fail('文件不存在', 404)
  const mime = {
    js: 'text/javascript',
    html: 'text/html',
    css: 'text/css',
    svg: 'image/svg+xml',
    png: 'image/png',
    woff2: 'font/woff2',
  }
  res.setHeader('Content-Type', mime[file.split('.').pop()])
  const bytes = fs.readFileSync(p)
  res.end(
    file === 'index.html'
      ? bytes
          .toString()
          .replace(
            '<head>',
            '<head><script>window.APP_BASE=' +
              JSON.stringify(prefix) +
              '</script>',
          )
      : bytes,
  )
}
export async function handleRequest(req, res, base = prefix) {
  res.setHeader('Cache-Control', 'no-store')
  res.setHeader('X-Content-Type-Options', 'nosniff')
  res.setHeader('Content-Type', 'application/json; charset=utf-8')
  const effects = { commit: [], rollback: [] }
  try {
    const url = new URL(req.url, 'http://localhost')
    if (base && (url.pathname === '/' || url.pathname === base)) {
      res.writeHead(302, { Location: base + '/' })
      return res.end()
    }
    if (!url.pathname.startsWith(base + '/')) fail('路径不存在', 404)
    const route = url.pathname.slice(base.length)
    if (!route.startsWith('/api/')) return serve(res, route)
    const b = await body(req)
    const result = transaction(() =>
      api(
        req,
        res,
        route.slice(4),
        Object.fromEntries(url.searchParams),
        b,
        effects,
        base,
      ),
    )
    effects.rollback.length = 0
    for (const file of effects.commit)
      try {
        fs.rmSync(file, { force: true })
      } catch {
        result.warning = '记录已更新，附件文件未能移除'
      }
    if (result.file) {
      const bytes = fs.readFileSync(result.file)
      res.setHeader('Content-Type', 'application/octet-stream')
      res.setHeader(
        'Content-Disposition',
        "attachment; filename*=UTF-8''" + encodeURIComponent(result.filename),
      )
      return res.end(bytes)
    }
    res.end(JSON.stringify({ ok: true, ...result }))
  } catch (e) {
    for (const file of effects.rollback)
      try {
        fs.unlinkSync(file)
      } catch {}
    res.statusCode = e.status || (e instanceof SyntaxError ? 400 : 500)
    if (res.statusCode === 500) console.error(e)
    res.end(
      JSON.stringify({
        ok: false,
        error: e.status ? e.message : '请求处理失败',
      }),
    )
  }
}
export const server = http.createServer(handleRequest)
if (import.meta.main) {
  const port = Number(process.env.PORT || 8082)
  if (!Number.isInteger(port) || port < 1 || port > 65535)
    throw Error('端口无效')
  server.listen(port, process.env.HOST || '0.0.0.0', () =>
    console.log('阳光优采 http://127.0.0.1:' + port + prefix + '/'),
  )
}
