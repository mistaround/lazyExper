import { build } from 'esbuild'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import {
  copyFile,
  mkdir,
  writeFile,
  mkdtemp,
  readFile,
  rm,
} from 'node:fs/promises'

const common = { bundle: true, loader: { '.css': 'text' } }
async function buildPlugin(directory) {
  await build({
    ...common,
    entryPoints: ['adapters/dsh/entry.jsx'],
    format: 'cjs',
    external: ['react'],
    outfile: join(directory, 'client.js'),
    banner: {
      js: 'window.__ModuleLoader__.load({id:"@mistaround/dsh-plugin-lazyexper",factory(require){const module={exports:{}};',
    },
    footer: { js: 'return module.exports;}});' },
  })
}

async function buildServer(root) {
  await mkdir(join(root, 'dist/server'), { recursive: true })
  await copyFile('ui/server/index.html', join(root, 'dist/server/index.html'))
  await build({
    ...common,
    entryPoints: ['ui/server/main.jsx'],
    outfile: join(root, 'dist/server/app.js'),
    minify: true,
  })
}

// Stage only the distributable files. Never ship a local user's exported tree.
if (process.argv.includes('--pack')) {
  const stage = await mkdtemp(join(tmpdir(), 'lazyexper-pack-'))
  try {
    const manifest = JSON.parse(
      await readFile('adapters/dsh/package.json', 'utf8'),
    )
    delete manifest.private
    const cli = process.argv.includes('--cli')
    if (cli) {
      for (const key of ['dsh', 'main', 'exports']) delete manifest[key]
      manifest.bin = { lazyexper: 'cli.js' }
      manifest.name = '@mistaround/lazyexper'
      manifest.description = 'Standalone CLI for lazyExper memory servers'
      manifest.files = ['cli.js', 'app_cli.py', 'server/*.py', 'README.md']
    }
    await writeFile(
      join(stage, 'package.json'),
      JSON.stringify(manifest, null, 2),
    )
    const files = cli
      ? ['cli.js', 'README.md']
      : [
          'index.js',
          'capture.js',
          'connection.js',
          'cordis.patch.yml',
          'README.md',
          'skills/lazyexper/SKILL.md',
        ]
    await mkdir(join(stage, 'skills/lazyexper'), { recursive: true })
    for (const file of files)
      await copyFile(join('adapters/dsh', file), join(stage, file))
    if (cli) {
      await mkdir(join(stage, 'server'))
      for (const file of [
        'app_cli.py',
        'server/__init__.py',
        'server/client.py',
        'server/connection.py',
      ])
        await copyFile(file, join(stage, file))
    } else await buildPlugin(stage)
    await mkdir('dist', { recursive: true })
    execFileSync(
      process.execPath,
      [
        process.env.npm_execpath,
        'pack',
        '--ignore-scripts',
        '--pack-destination',
        join(process.cwd(), 'dist'),
      ],
      { cwd: stage, stdio: 'inherit' },
    )
  } finally {
    await rm(stage, { recursive: true, force: true })
  }
} else {
  await buildPlugin('adapters/dsh')
  await buildServer('.')
  // Isolated harness for testing the same component without DSH.
  await mkdir('dist/lazyexper', { recursive: true })
  await copyFile('examples/tree.json', 'dist/lazyexper/tree.json')
  await writeFile(
    'dist/index.html',
    '<!doctype html><meta charset="utf-8"><title>lazyExper</title><body style="margin:0;height:100vh"><script src="demo.js"></script></body>',
  )
  await build({
    ...common,
    stdin: {
      resolveDir: process.cwd(),
      contents: `
  import React from 'react'
  import {createRoot} from 'react-dom/client'
  import {Panel} from './ui/tree/Panel.jsx'
  createRoot(document.body).render(React.createElement(Panel,{demo:true}))
`,
    },
    outfile: 'dist/demo.js',
  })
}
