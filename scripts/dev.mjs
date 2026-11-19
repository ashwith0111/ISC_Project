#!/usr/bin/env node
// MedSecure AI dev launcher: migrates + seeds the database, then runs backend and frontend together.
//   npm run dev             -> local SQLite database (backend/medsecure_dev.db)
//   npm run dev:postgres    -> PostgreSQL from backend/.env
// Press Ctrl+C once to stop both servers.
import { spawn, spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const backend = path.join(root, 'backend')
const frontend = path.join(root, 'frontend')
const win = process.platform === 'win32'
const python = path.join(backend, '.venv', win ? 'Scripts' : 'bin', win ? 'python.exe' : 'python')
const usePostgres = process.argv.includes('--postgres')

const env = { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' }
if (!usePostgres) env.DATABASE_URL = 'sqlite:///./medsecure_dev.db'

const c = { blue: '\x1b[34m', magenta: '\x1b[35m', yellow: '\x1b[33m', red: '\x1b[31m', reset: '\x1b[0m' }
const log = (msg, color = c.yellow) => console.log(`${color}[medsecure]${c.reset} ${msg}`)

if (!existsSync(python)) {
  log(`Python virtual environment not found at ${python}`, c.red)
  log('Create it: cd backend && python -m venv .venv && .venv/Scripts/pip install -r requirements.txt', c.red)
  process.exit(1)
}
if (process.argv.includes('--test')) {
  const r = spawnSync(python, ['-m', 'pytest'], { cwd: backend, stdio: 'inherit' })
  process.exit(r.status ?? 1)
}
if (!existsSync(path.join(frontend, 'node_modules'))) {
  log('Installing frontend dependencies (first run)...')
  spawnSync('npm', ['install'], { cwd: frontend, stdio: 'inherit', shell: true })
}

log(usePostgres ? 'Database: PostgreSQL (backend/.env)' : 'Database: SQLite (backend/medsecure_dev.db)')
for (const args of [['-m', 'alembic', 'upgrade', 'head'], ['scripts/seed.py']]) {
  const r = spawnSync(python, args, { cwd: backend, env, stdio: 'inherit' })
  if (r.status !== 0) { log(`Failed: python ${args.join(' ')}`, c.red); process.exit(1) }
}

const procs = []
function run(name, color, cmd, args, cwd, shell = false) {
  const p = spawn(cmd, args, { cwd, env, shell })
  const prefix = `${color}[${name}]${c.reset} `
  const pipe = (stream, out) => {
    let buf = ''
    stream.on('data', (d) => {
      buf += d.toString()
      const lines = buf.split(/\r?\n/)
      buf = lines.pop()
      for (const l of lines) out.write(prefix + l + '\n')
    })
  }
  pipe(p.stdout, process.stdout)
  pipe(p.stderr, process.stderr)
  p.on('exit', (code) => { log(`${name} exited (${code})`, code ? c.red : c.yellow); shutdown(code ?? 0) })
  procs.push(p)
}

run('api', c.blue, python, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8443',
  '--ssl-keyfile', '../certs/dev-key.pem', '--ssl-certfile', '../certs/dev-cert.pem'], backend)
run('web', c.magenta, 'npm', ['run', 'dev'], frontend, true)

log('Backend  https://localhost:8443/docs   (accept the certificate warning once)')
log('Frontend https://localhost:5173')

let stopping = false
function shutdown(code = 0) {
  if (stopping) return
  stopping = true
  for (const p of procs) {
    if (p.exitCode !== null) continue
    if (win) spawnSync('taskkill', ['/pid', String(p.pid), '/T', '/F'], { stdio: 'ignore' })
    else p.kill('SIGTERM')
  }
  setTimeout(() => process.exit(code), 300)
}
process.on('SIGINT', () => shutdown(0))
process.on('SIGTERM', () => shutdown(0))
