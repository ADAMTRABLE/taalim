import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'

// Lists every built file so the service worker can precache ALL screens
// (lazy chunks included) on first visit — otherwise a screen the user hasn't
// opened yet would not exist offline.
function assetManifest(): Plugin {
  return {
    name: 'asset-manifest',
    generateBundle(_, bundle) {
      const files = Object.keys(bundle).filter((f) => /\.(js|css)$/.test(f)).map((f) => `/${f}`)
      this.emitFile({ type: 'asset', fileName: 'asset-manifest.json', source: JSON.stringify(files) })
    },
  }
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), assetManifest()],
})
