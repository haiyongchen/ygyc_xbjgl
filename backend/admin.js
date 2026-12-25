import fs from 'node:fs'
import path from 'node:path'
import { createInterface } from 'node:readline/promises'
import { Writable } from 'node:stream'
import {
  transaction,
  insert,
  update,
  all,
  run,
  get,
  token,
  hash,
  data,
  attachmentDir,
} from './db.js'
const operators = {
  wuyufei: '吴宇飞',
  zhuxiaoye: '朱晓野',
  zhangqiyao: '张琪瑶',
}
const [action, arg] = process.argv.slice(2)
function save(account, password) {
  const old = get('select id from users where account=?', account)
  const salt = token(),
    row = { salt, password_hash: hash(password, salt).toString('hex') }
  if (old) {
    update('users', old.id, row)
    run('delete from sessions where user_id=?', old.id)
  } else {
    if (!Object.hasOwn(operators, account)) throw Error('账号不存在')
    insert('users', {
      ...row,
      account,
      name: operators[account],
      label: '运营-' + operators[account],
    })
  }
}
async function secret() {
  if (!process.stdin.isTTY)
    return fs.readFileSync(0, 'utf8').split(/\r?\n/)[0].trimEnd()
  const rl = createInterface({
    input: process.stdin,
    terminal: true,
    output: new Writable({
      write(chunk, enc, cb) {
        cb()
      },
    }),
  })
  try {
    process.stdout.write('新密码：')
    const first = await rl.question('')
    process.stdout.write('\n再次输入：')
    if (first !== (await rl.question(''))) throw Error('两次输入不一致')
    return first
  } finally {
    rl.close()
    console.log()
  }
}
if (action === 'ensure-operators') {
  transaction(() => {
    const lines = []
    for (const account of Object.keys(operators)) {
      if (get('select id from users where account=?', account)) continue
      const password = token().slice(0, 20)
      save(account, password)
      lines.push(account + ' ' + password)
    }
    if (!lines.length) return console.log('运营账号均已存在')
    if (arg === '--print') console.log(lines.join('\n'))
    else {
      const file = path.join(data, 'initial-passwords.txt')
      fs.appendFileSync(file, lines.join('\n') + '\n', { mode: 0o600 })
      console.log('已生成初始密码，请保存后删除文件', file)
    }
  })
} else if (action === 'set-password' && arg) {
  const password = await secret()
  if (password.length < 8) throw Error('密码至少 8 位')
  transaction(() => save(arg, password))
  console.log('密码已更新')
} else if (action === 'cleanup-demo') {
  if (arg !== '--i-backed-up') throw Error('请备份 data 后加 --i-backed-up')
  const labels = ['运营-王倩', '运营-李娜', '运营-赵磊']
  const files = []
  transaction(() => {
    for (const table of ['demands', 'abnormals', 'issues']) {
      const rows = all(
        'select id from ' +
          table +
          ' where owner in (?,?,?)' +
          (table === 'demands' ? ' or getter in (?,?,?)' : ''),
        ...labels,
        ...(table === 'demands' ? labels : []),
      )
      for (const { id } of rows) {
        if (table === 'demands')
          for (const a of all(
            'select stored_name from attachments where demand_id=?',
            id,
          )) {
            const dir = attachmentDir(id),
              file = path.join(dir, a.stored_name)
            if (path.dirname(file) !== dir) throw Error('附件路径错误')
            files.push(file)
          }
        if (table === 'abnormals') {
          const dir = attachmentDir('abnormal-files')
          for (const row of all(
            'select stored_name from abnormal_attachments where abnormal_id=?',
            id,
          )) {
            const file = path.join(dir, row.stored_name)
            if (path.dirname(file) !== dir) throw Error('附件路径错误')
            files.push(file)
          }
        }
        run(
          'delete from logs where kind=? and rec_id=?',
          table.slice(0, -1),
          id,
        )
        run('delete from ' + table + ' where id=?', id)
      }
      console.log(table, rows.length)
    }
    run("delete from users where account in ('wangqian','lina','zhaolei')")
  })
  for (const file of files) fs.rmSync(file, { force: true })
} else throw Error('使用 ensure-operators、set-password 账号 或 cleanup-demo')
