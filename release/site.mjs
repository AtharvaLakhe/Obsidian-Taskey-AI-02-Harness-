import { createHash, verify } from 'node:crypto'
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'

// Git deployments use the same signed metadata as the Windows updater.
const manifest = readFileSync('release/latest.json')
const { version, size, sha256, signature } = JSON.parse(manifest)
const publicKey = Buffer.concat([
  Buffer.from('302a300506032b6570032100', 'hex'), // Ed25519 SPKI header
  readFileSync('backend/services/update.pub'),
])
// Match release/sign.py's sorted JSON with spaces after separators.
const payload = Buffer.from(`{"sha256": "${sha256}", "size": ${size}, "version": "${version}"}`)
if (!verify(null, payload, { key: publicKey, format: 'der', type: 'spki' }, Buffer.from(signature, 'base64'))) {
  throw new Error('Invalid Taskey release signature')
}

const filename = `Taskey-${version}-Setup.exe`
const releases = 'https://github.com/AtharvaLakhe/Obsidian-Taskey-AI-02-Harness-/releases/download'
const response = await fetch(`${releases}/v${version}/${filename}`)
if (!response.ok) throw new Error(`Installer download failed with HTTP ${response.status}`)
const installer = Buffer.from(await response.arrayBuffer())
if (installer.length !== size || createHash('sha256').update(installer).digest('hex') !== sha256) {
  throw new Error('Installer does not match signed manifest')
}

const out = 'release/site'
mkdirSync(out, { recursive: true })
writeFileSync(`${out}/${filename}`, installer)
writeFileSync(`${out}/latest.json`, manifest)
for (const file of ['index.html', 'release.js', 'style.css']) {
  copyFileSync(`download/${file}`, `${out}/${file}`)
}
for (const file of ['favicon.svg', 'DM-Sans-LICENSE.txt', 'Fraunces-LICENSE.txt']) {
  copyFileSync(`frontend/public/${file}`, `${out}/${file}`)
}
copyFileSync('frontend/public/art/positano.jpg', `${out}/positano.jpg`)
for (const [font, name] of [['fraunces', 'serif'], ['dm-sans', 'sans']]) {
  copyFileSync(`frontend/node_modules/@fontsource-variable/${font}/files/${font}-latin-wght-normal.woff2`, `${out}/${name}.woff2`)
}
