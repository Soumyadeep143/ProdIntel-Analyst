#!/usr/bin/env node
// Injects the static frame into the built index.html.
//
// Runs after `vite build`, so the stylesheet the frame relies on is already
// linked from the same document. React replaces the frame when it mounts; until
// then the page has real, styled content instead of an empty div, which is what
// makes the largest contentful paint happen at first paint.
import { readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { renderShell } from './shell.mjs'

const here = dirname(fileURLToPath(import.meta.url))
const indexFile = resolve(here, '..', 'dist', 'index.html')

const shell = renderToStaticMarkup(createElement(renderShell))
const html = await readFile(indexFile, 'utf8')

const target = /<div id="root">\s*<\/div>/
if (!target.test(html)) {
  console.error('prerender: could not find an empty <div id="root"></div> in dist/index.html')
  process.exit(1)
}

await writeFile(indexFile, html.replace(target, `<div id="root">${shell}</div>`), 'utf8')
console.log(`prerender: injected ${shell.length} bytes of static frame into dist/index.html`)
