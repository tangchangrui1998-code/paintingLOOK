import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const backend = 'http://127.0.0.1:8769'
export default defineConfig({
  plugins: [vue()],
  base: '/app/',
  envDir: false,
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '^/(?!app/|@|node_modules/|src/)': {
        target: backend,
        changeOrigin: true,
        configure(proxy) {
          proxy.on('proxyReq', (outgoing, request) => {
            if (request.headers.origin === 'http://127.0.0.1:5173') {
              outgoing.setHeader('origin', backend)
            }
          })
        },
      },
    },
  },
})
