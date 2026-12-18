#!/usr/bin/env node
/**
 * Zero-dependency launcher for Data Cleaner.
 *
 *   node scripts/dev.mjs          FastAPI (:8000) + Vite (:5173)  - everyday dev
 *   node scripts/dev.mjs api      FastAPI only
 *   node scripts/dev.mjs web      Vite only
 *   node scripts/dev.mjs prod     FastAPI serving the built frontend (:8000)
 *
 * No global Python/Node tooling is assumed: the backend is started with the
 * interpreter found in ./.venv (Windows: .venv\Scripts\python.exe) and the
 * frontend through npm in ./frontend. Works in cmd, PowerShell, bash and zsh.
 */
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const MODE = (process.argv[2] || 'dev').toLowerCase();

const ESC = String.fromCharCode(27);
const RESET = ESC + '[0m';
const RED = ESC + '[31m';
const BOLD = ESC + '[1m';
const COLORS = { api: ESC + '[36m', web: ESC + '[35m' };
const NPM = process.platform === 'win32' ? 'npm.cmd' : 'npm';

/* ------------------------------------------------------------------ utils */

function findPython() {
  const candidates = [
    ['.venv', 'Scripts', 'python.exe'],
    ['.venv', 'bin', 'python'],
    ['venv', 'Scripts', 'python.exe'],
    ['venv', 'bin', 'python'],
  ].map((parts) => path.join(ROOT, ...parts));
  return candidates.find((candidate) => existsSync(candidate)) || null;
}

function fail(message, hint) {
  console.error(RED + 'x ' + message + RESET);
  if (hint) console.error('  ' + hint);
  process.exit(1);
}

/** Prefix every line of a child stream with its service tag. */
function pipe(stream, name) {
  const tag = (COLORS[name] || '') + '[' + name + ']' + RESET + ' ';
  let buffer = '';
  stream.setEncoding('utf8');
  stream.on('data', (chunk) => {
    buffer += chunk;
    const lines = buffer.split(/\r?\n/);
    buffer = lines.pop() ?? '';
    for (const line of lines) {
      if (line.trim()) console.log(tag + line);
    }
  });
  stream.on('end', () => {
    if (buffer.trim()) console.log(tag + buffer);
  });
}

function killTree(child) {
  if (!child || child.exitCode !== null || child.killed) return;
  if (process.platform === 'win32') {
    spawn('taskkill', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' });
  } else {
    child.kill('SIGTERM');
  }
}

/**
 * Windows ships npm as a `npm.cmd` shim, which Node refuses to spawn directly
 * (spawn EINVAL since Node 20.12 / 18.20, the CVE-2024-27980 hardening).
 * Such shims are therefore invoked through `cmd.exe` explicitly instead of the
 * `shell: true` option, which would concatenate the arguments unescaped.
 */
function spawnTarget(target) {
  const isWindowsShim =
    process.platform === 'win32' && /\.(cmd|bat)$/i.test(target.command);
  const command = isWindowsShim ? 'cmd.exe' : target.command;
  const args = isWindowsShim
    ? ['/d', '/s', '/c', target.command, ...target.args]
    : target.args;

  return spawn(command, args, {
    cwd: ROOT,
    env: { ...process.env, ...target.env },
    stdio: ['ignore', 'pipe', 'pipe'],
    windowsHide: false,
  });
}

/* ---------------------------------------------------------------- targets */

function apiTarget(serveFrontend) {
  const python = findPython();
  if (!python) {
    fail(
      'No Python virtualenv found (.venv / venv).',
      'Create one:  python -m venv .venv && .venv/Scripts/pip install -r backend/requirements.txt',
    );
  }
  if (serveFrontend && !existsSync(path.join(ROOT, 'frontend', 'dist', 'index.html'))) {
    fail(
      'frontend/dist/index.html is missing - nothing to serve.',
      'Build the UI first:  npm run build',
    );
  }
  return {
    name: 'api',
    command: python,
    args: [
      '-m',
      'uvicorn',
      'app.main:app',
      ...(serveFrontend ? [] : ['--reload']),
      '--port',
      '8000',
      '--app-dir',
      'backend',
    ],
    env: { SERVE_FRONTEND: serveFrontend ? 'true' : 'false' },
  };
}

function webTarget() {
  return { name: 'web', command: NPM, args: ['--prefix', 'frontend', 'run', 'dev'], env: {} };
}

/* ------------------------------------------------------------------ main */

const targets =
  MODE === 'api'
    ? [apiTarget(false)]
    : MODE === 'web'
      ? [webTarget()]
      : MODE === 'prod'
        ? [apiTarget(true)]
        : MODE === 'dev'
          ? [apiTarget(false), webTarget()]
          : fail('Unknown mode "' + MODE + '".', 'Use: dev | api | web | prod');

const children = [];
let shuttingDown = false;

function shutdown(code) {
  if (shuttingDown) return;
  shuttingDown = true;
  for (const child of children) killTree(child);
  setTimeout(() => process.exit(code ?? 0), 400).unref();
}

for (const target of targets) {
  let child;
  try {
    child = spawnTarget(target);
  } catch (error) {
    console.error('[' + target.name + '] failed to start: ' + error.message);
    shutdown(1);
    break;
  }
  children.push(child);

  pipe(child.stdout, target.name);
  pipe(child.stderr, target.name);

  child.on('error', (error) => {
    console.error('[' + target.name + '] failed to start: ' + error.message);
    shutdown(1);
  });

  child.on('exit', (code, signal) => {
    if (shuttingDown) return;
    console.log('[' + target.name + '] exited (' + (signal || 'code ' + code) + ')');
    shutdown(code ?? 1);
  });
}

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => shutdown(0));
}

const urls =
  MODE === 'prod' || MODE === 'api'
    ? ['http://127.0.0.1:8000']
    : MODE === 'web'
      ? ['http://localhost:5173']
      : ['http://localhost:5173', 'http://127.0.0.1:8000/api/docs'];

console.log('');
console.log(BOLD + 'Data Cleaner' + RESET + ' - starting ' + MODE + ' ...');
for (const url of urls) console.log('  > ' + url);
console.log('  Press Ctrl+C to stop everything.');
console.log('');
