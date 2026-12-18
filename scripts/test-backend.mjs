#!/usr/bin/env node
/**
 * Runs the backend test suite with the repository virtualenv.
 *
 *   npm test                     smoke test (no server required)
 *   npm test -- tests/api_test.py   HTTP contract test (needs the API on :8000)
 *
 * PYTHONUTF8=1 is forced: without it Python on Windows crashes with a
 * UnicodeEncodeError as soon as a non-ASCII detail string is printed.
 */
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const BACKEND = path.join(ROOT, 'backend');
const SCRIPT = process.argv[2] || 'tests/smoke_test.py';

const python = [
  ['.venv', 'Scripts', 'python.exe'],
  ['.venv', 'bin', 'python'],
  ['venv', 'Scripts', 'python.exe'],
  ['venv', 'bin', 'python'],
]
  .map((parts) => path.join(ROOT, ...parts))
  .find((candidate) => existsSync(candidate));

if (!python) {
  console.error('x No Python virtualenv found (.venv / venv).');
  console.error('  Create one:  python -m venv .venv && .venv/Scripts/pip install -r backend/requirements.txt');
  process.exit(1);
}

const child = spawn(python, [SCRIPT], {
  cwd: BACKEND,
  env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
  stdio: 'inherit',
});

child.on('error', (error) => {
  console.error('x Failed to start Python: ' + error.message);
  process.exit(1);
});

child.on('exit', (code, signal) => {
  process.exit(signal ? 1 : (code ?? 1));
});
