import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { resolve } from 'node:path'
export default defineConfig(({ mode }) => {
  const admin = mode === 'admin'
  const target = process.env.BAY_DEV_API || 'http://127.0.0.1:8000'
  const root = resolve(admin ? 'apps/admin-web' : 'apps/game-web')
  const proxy = {
    '/api': target,
    '/assets': target,
    '/ws': { target: process.env.BAY_DEV_WS || target, ws: true },
  }
  return {
    root,
    cacheDir: resolve('node_modules/.vite', admin ? 'admin' : 'game'),
    base: './',
    envDir: process.cwd(),
    plugins: [react()],
    server: {
      port: admin ? 5174 : 5173,
      strictPort: true,
      host: '127.0.0.1',
      proxy,
      fs: { allow: [root, resolve('packages'), resolve('node_modules')] },
    },
    preview: { proxy },
    build: {
      outDir: resolve(admin ? 'dist/admin' : 'dist/game'),
      emptyOutDir: true,
      assetsDir: 'client',
      rollupOptions: {
        output: {
          manualChunks(id) {
            if (id.includes('/node_modules/three/')) return 'three'
            if (id.includes('/node_modules/react-dom/')) return 'react-dom'
          },
        },
      },
    },
  }
})
