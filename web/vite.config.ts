import { readdirSync, readFileSync, rmSync } from 'node:fs'
import { join } from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import type { Plugin } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'
import { defineConfig } from 'vitest/config'

/** The drive is exFAT, so macOS leaves `._*` companion files that Vite would copy into dist. */
function removeAppleDoubleFiles(): Plugin {
  const clean = (dir: string) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const path = join(dir, entry.name)
      if (entry.name.startsWith('._')) rmSync(path, { force: true })
      else if (entry.isDirectory()) clean(path)
    }
  }
  let outDir = 'dist'
  return {
    name: 'remove-apple-double-files',
    apply: 'build',
    configResolved(config) {
      outDir = join(config.root, config.build.outDir)
    },
    closeBundle: { order: 'post', sequential: true, handler: () => clean(outDir) },
  }
}

/** Serve the production headers in `vite preview`, so the CSP is exercised by the e2e tests. */
function previewHeaders(): Plugin {
  return {
    name: 'preview-headers',
    configurePreviewServer(server) {
      const lines = readFileSync(join(import.meta.dirname, 'public/_headers'), 'utf8').split('\n')
      const start = lines.indexOf('/*')
      const headers: [string, string][] = []
      for (const line of lines.slice(start + 1)) {
        if (!/^\s+\S/.test(line)) break
        const at = line.indexOf(':')
        headers.push([line.slice(0, at).trim(), line.slice(at + 1).trim()])
      }
      server.middlewares.use((_req, res, next) => {
        for (const [name, value] of headers) res.setHeader(name, value)
        next()
      })
    },
  }
}

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      registerType: 'autoUpdate',
      injectRegister: false,
      includeAssets: ['favicon.svg', 'icons/apple-touch-icon.png'],
      manifest: {
        id: '/',
        // An installed app has one manifest for every language, so it uses the fallback language.
        name: 'UmaMap',
        short_name: 'UmaMap',
        description: "Discover Japan's best food without the homework.",
        lang: 'en',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        background_color: '#F6F2E9',
        theme_color: '#F6F2E9',
        categories: ['food', 'travel'],
        icons: [
          { src: 'icons/icon-192.png', sizes: '192x192', type: 'image/png' },
          { src: 'icons/icon-512.png', sizes: '512x512', type: 'image/png' },
          { src: 'icons/icon-maskable-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
      },
      workbox: {
        globPatterns: ['**/*.{js,mjs,css,html,svg,png}'],
        globIgnores: ['**/._*', 'data/**', '404.html'],
        maximumFileSizeToCacheInBytes: 3_000_000,
        clientsClaim: true,
        skipWaiting: true,
        cleanupOutdatedCaches: true,
        navigateFallbackDenylist: [/^\/data\//],
        // Map tiles are deliberately not cached here.
        runtimeCaching: [
          {
            urlPattern: ({ url, sameOrigin }) => sameOrigin && /^\/data\/(umamap|areas\/[\w-]+)\.json$/.test(url.pathname) && url.search === '',
            handler: 'NetworkFirst',
            options: {
              cacheName: 'umamap-data',
              networkTimeoutSeconds: 5,
              cacheableResponse: { statuses: [200] },
              matchOptions: { ignoreVary: true },
            },
          },
        ],
      },
    }),
    removeAppleDoubleFiles(),
    previewHeaders(),
  ],
  server: { port: 5178, strictPort: true },
  preview: { port: 5178, strictPort: true },
  build: {
    target: 'es2022',
    chunkSizeWarningLimit: 1200,
    // "-2-": some browsers stored the home page under the first names, for a year. New names make them ask again.
    rollupOptions: {
      output: {
        entryFileNames: 'assets/[name]-2-[hash].js',
        chunkFileNames: 'assets/[name]-2-[hash].js',
        assetFileNames: 'assets/[name]-2-[hash][extname]',
      },
    },
  },
  test: {
    include: ['tests/unit/**/*.test.ts'],
    exclude: ['**/._*', '**/node_modules/**'],
    environment: 'node',
  },
})
