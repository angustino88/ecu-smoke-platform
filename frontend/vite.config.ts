import { readFileSync } from 'node:fs'
import react from '@vitejs/plugin-react'
import { configDefaults, defineConfig } from 'vitest/config'

// `vite preview` answers with the same policy as nginx, so the browser tests find a page that breaks it.
const policy = () => /Content-Security-Policy "([^"]+)"/.exec(readFileSync('../infra/nginx/app.inc', 'utf8'))![1]!

export default defineConfig(({ isPreview }) => ({
  plugins: [react()],
  build: { assetsInlineLimit: 0, chunkSizeWarningLimit: 700 }, // the Content-Security-Policy does not allow data: fonts
  // The API compares Origin and Host, so the proxy must keep the original Host.
  server: { proxy: { '/api': { target: 'http://localhost:8000', changeOrigin: false } } },
  preview: isPreview ? { headers: { 'Content-Security-Policy': policy() } } : undefined,
  test: { exclude: [...configDefaults.exclude, 'e2e/**'] },
}))
