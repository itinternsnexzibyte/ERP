import tailwind from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { defineConfig, type Plugin } from 'vite'

/** Writes /sw.js with the exact files of this build, so that the app opens without internet. A new build makes a new list. */
const offline = (): Plugin => ({
  name: 'offline', apply: 'build', enforce: 'post',
  generateBundle(_, bundle) {
    const files = ['/', '/theme.js', '/icon.svg', '/nexzibyte.png', ...Object.keys(bundle).filter((f) => !f.endsWith('.html') && !f.endsWith('.map')).map((f) => '/' + f)]
    const body = readFileSync(new URL('./src/sw.js', import.meta.url), 'utf8'), id = createHash('sha256').update(files.join() + body).digest('hex').slice(0, 12)
    this.emitFile({ type: 'asset', fileName: 'sw.js', source: `const ID = '${id}', FILES = ${JSON.stringify(files)}\n${body}` })
  },
})

export default defineConfig({
  plugins: [react(), tailwind(), offline()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: { port: 5210, strictPort: true, proxy: { '/api': { target: 'http://127.0.0.1:8210', ws: true } } },
})
