import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'path'

export default defineConfig({
  plugins: [vue()],
  
  resolve: {
    alias: {
      '@': resolve(__dirname, 'src')
    }
  },
  
  server: {
    port: 3030,
    host: true,
    proxy: {
      '/api/v1': {
        target: 'http://localhost:8008',
        changeOrigin: true,
        secure: false
      },
      // 附件静态访问（后端挂载 /uploads）
      '/uploads': {
        target: 'http://localhost:8008',
        changeOrigin: true,
        secure: false
      }
    }
  },
  
  build: {
    outDir: 'dist',
    assetsDir: 'static'
  }
})
