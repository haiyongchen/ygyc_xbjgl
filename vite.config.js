import { pathToFileURL } from 'node:url'
import { resolve } from 'node:path'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

const target = process.env.API_TARGET
const prefix = (process.env.BASE_PATH ?? '/xbjgl').replace(/\/+$/, '')
const proxy = target && {
  '/api': { target, rewrite: (path) => prefix + path, cookiePathRewrite: '/' },
}

async function mountApi(vite) {
  if (target) return
  const entry = resolve(vite.config.root, '../backend/server.js')
  const { handleRequest } = await import(pathToFileURL(entry).href)
  vite.middlewares.use((req, res, next) => {
    if (!req.url.startsWith('/api/')) return next()
    return handleRequest(req, res, '')
  })
}

export default defineConfig({
  root: 'frontend',
  base: './',
  plugins: [
    vue(),
    {
      name: 'ygyc-api',
      configureServer: mountApi,
      configurePreviewServer: mountApi,
    },
  ],
  server: {
    host: '0.0.0.0',
    port: 9000,
    strictPort: true,
    fs: {
      allow: [
        resolve(import.meta.dirname, 'frontend'),
        resolve(import.meta.dirname, 'node_modules'),
      ],
    },
    proxy,
  },
  preview: { proxy },
  build: {
    outDir: '../backend/static',
    emptyOutDir: false,
    cssCodeSplit: false,
    rolldownOptions: {
      output: {
        entryFileNames: 'app.js',
        chunkFileNames: '[name].js',
        assetFileNames: 'styles[extname]',
      },
    },
  },
})
