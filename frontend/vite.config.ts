import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  // The build can run from a working tree with local scans. Publish only the demos.
  publicDir: false,
  plugins: [
    react(),
    {
      name: 'synthetic-marksheet-demos',
      apply: 'build',
      generateBundle() {
        for (const name of ['demo-cbse.png', 'demo-state.png']) {
          const fileName = 'dataset/' + name
          const source = readFileSync(new URL('./public/' + fileName, import.meta.url))
          this.emitFile({ type: 'asset', fileName, source })
        }
      },
    },
  ],
  server: {
    port: 5174,
    proxy: {
      '/process': { target: 'http://localhost:8000', changeOrigin: true },
      '/submit': { target: 'http://localhost:8000', changeOrigin: true },
      '/health': { target: 'http://localhost:8000', changeOrigin: true },
      '/samples': { target: 'http://localhost:8000', changeOrigin: true },
      '/dataset': { target: 'http://localhost:8000', changeOrigin: true },
    }
  }
})
