import fs from 'node:fs'
import path from 'node:path'
import net from 'node:net'
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { fileURLToPath } from 'node:url'
const root = path.dirname(import.meta.dirname),
  data = path.resolve(process.env.YG_DATA || path.join(root, 'data'))
const key = createHash('sha256').update(data).digest('hex').slice(0, 24)
const endpoint =
  process.platform === 'win32'
    ? '\\\\.\\pipe\\ygyc-' + key
    : path.join(data, 'service.sock')
const pid = path.join(data, 'server.pid'),
  log = path.join(data, 'server.log')
const action = process.argv[2]
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
function send(cmd) {
  return new Promise((resolve) => {
    const socket = net.connect(endpoint, () => socket.write(cmd))
    socket.setTimeout(1500, () => socket.destroy())
    socket
      .on('data', (buf) => resolve(buf.toString()))
      .on('error', () => resolve(''))
      .on('close', () => resolve(''))
  })
}
fs.mkdirSync(data, { recursive: true })
if (action === 'run') {
  const { server } = await import('./server.js')
  const port = Number(process.env.PORT || 8082)
  if (!Number.isInteger(port) || port < 1 || port > 65535)
    throw Error('无效端口')
  const ctl = net.createServer((socket) => {
    socket.setTimeout(2000, () => socket.destroy())
    socket.once('data', (chunk) => {
      if (chunk.toString() !== 'stop') return socket.end('running')
      socket.end('stopping')
      stop()
    })
  })
  function stop() {
    ctl.close()
    server.close(() => {
      fs.rmSync(pid, { force: true })
      process.exit()
    })
  }
  process.on('SIGTERM', stop)
  process.on('SIGINT', stop)
  server.listen(port, process.env.HOST || '0.0.0.0', () => {
    ctl.listen(endpoint, () => {
      fs.writeFileSync(pid, String(process.pid))
      console.log('started', new Date(), port)
    })
  })
} else if (action === 'start') {
  if (await send('status')) console.log('服务正在运行')
  else {
    if (
      process.platform !== 'win32' &&
      fs.lstatSync(endpoint, { throwIfNoEntry: false })?.isSocket()
    )
      fs.unlinkSync(endpoint)
    const fd = fs.openSync(log, 'a')
    const child = spawn(
      process.execPath,
      [fileURLToPath(import.meta.url), 'run'],
      {
        cwd: root,
        detached: true,
        windowsHide: true,
        stdio: ['ignore', fd, fd],
      },
    )
    child.unref()
    fs.closeSync(fd)
    for (let i = 0; i < 50 && child.exitCode === null; i++) {
      await sleep(100)
      if (await send('status')) break
    }
    if (!(await send('status'))) throw Error('启动失败，请检查 ' + log)
    console.log('服务已启动，端口', process.env.PORT || 8082)
  }
} else if (action === 'stop') {
  if (await send('stop')) {
    for (let i = 0; i < 50 && fs.existsSync(pid); i++) await sleep(100)
    if (fs.existsSync(pid)) throw Error('服务仍在停止中')
    console.log('服务已停止')
  } else console.log('未找到由本项目启动的后台服务')
} else throw Error('使用 start 或 stop')
