// Renders the app icon to PNG. Run `npm run icons` after changing the drawing.
import { mkdirSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import sharp from 'sharp'

const out = fileURLToPath(new URL('../public/', import.meta.url))
mkdirSync(`${out}icons`, { recursive: true })

// A bowl inside a railway numbering ring.
const mark = (scale) => `<g transform="translate(256 256) scale(${scale})">
  <circle r="196" fill="#FFFDF8" stroke="#C8371B" stroke-width="52"/>
  <g fill="none" stroke="#1E1C19" stroke-width="22" stroke-linecap="round" stroke-linejoin="round">
    <path d="M-106 4H106C106 58 72 96 36 108H-36C-72 96-106 58-106 4Z" fill="#1E1C19"/>
    <path d="M-44-34V-92M0-34V-100M-92-66L100-108"/>
  </g></g>`
const svg = (scale, radius) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" rx="${radius}" fill="#F6F2E9"/>${mark(scale)}</svg>`

writeFileSync(`${out}favicon.svg`, `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">${mark(1.12)}</svg>\n`)
for (const [name, size, scale, radius] of [
  ['icon-192', 192, 0.94, 96], ['icon-512', 512, 0.94, 96], ['icon-maskable-512', 512, 0.72, 0], ['apple-touch-icon', 180, 0.88, 0],
]) {
  await sharp(Buffer.from(svg(scale, radius))).resize(size, size).png({ compressionLevel: 9 }).toFile(`${out}icons/${name}.png`)
  console.log(name)
}
