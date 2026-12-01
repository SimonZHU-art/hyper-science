import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backendPort = Number(process.env.HYPER_SCIENCE_PORT ?? '8765')
if (!Number.isInteger(backendPort) || backendPort < 1024 || backendPort > 65535) {
  throw new Error('HYPER_SCIENCE_PORT must be a port between 1024 and 65535.')
}

export default defineConfig({
  plugins: [react()],
  server: { host: '127.0.0.1', port: 5173, strictPort: true, proxy: { '/api': `http://127.0.0.1:${backendPort}` } },
})
