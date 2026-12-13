import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // Vitest transforms JSX without the React plugin, so pin the automatic runtime
  // here too: no component file needs a React import for JSX to work.
  esbuild: { jsx: 'automatic', jsxImportSource: 'react' },
  build: {
    target: 'es2020',
    cssCodeSplit: true,
    assetsInlineLimit: 2048,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('node_modules')) {
            if (id.includes('/motion') || id.includes('framer-motion')) return 'motion'
            if (id.includes('react') || id.includes('scheduler')) return 'react'
            return 'vendor'
          }
          return undefined
        },
      },
    },
  },
  server: { port: 5173 },
  preview: { port: 4173 },
})

// Vitest picks this up; tests run in node and cover pure logic plus the
// server-rendered markdown output, so no jsdom dependency is needed.
