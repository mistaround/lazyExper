#!/usr/bin/env node
import { existsSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const entry = new URL('./app_cli.py', import.meta.url)
const script = fileURLToPath(
  existsSync(entry) ? entry : new URL('../../app_cli.py', import.meta.url),
)
const result = spawnSync('python3', ['-I', script, ...process.argv.slice(2)], {
  stdio: 'inherit',
})
if (result.error) console.error(result.error.message)
process.exitCode = result.status ?? 1
