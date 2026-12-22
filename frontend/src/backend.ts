/// <reference types="vite/client" />

// All VITE_* values are public. Use a server-side proxy for private services.
export type Backend =
  | { kind: 'api'; destination: string; external: boolean }
  | { kind: 'space'; destination: string; external: true; space: string }
  | { kind: 'disabled'; destination: string; external: false }

function deployment(): Backend {
  const mode = import.meta.env.VITE_BACKEND?.trim() || 'api'
  const base = import.meta.env.VITE_API_BASE?.trim()
  const space = import.meta.env.VITE_HF_SPACE?.trim()
  if (mode === 'space' && !base && space && /^[\w.-]+\/[\w.-]+$/.test(space)) {
    return { kind: 'space', destination: `Hugging Face Space ${space}`, external: true, space }
  }
  if (mode === 'api') {
    try {
      const url = new URL((base || '').replace(/\/+$/, '') + '/process', window.location.origin)
      if (['http:', 'https:'].includes(url.protocol) && !url.username && !url.password && !url.search && !url.hash) {
        return { kind: 'api', destination: url.href, external: url.origin !== window.location.origin }
      }
    } catch {
      // Never silently switch destinations when deployment configuration is invalid.
    }
  }
  return { kind: 'disabled', destination: 'Uploads disabled. Check the extraction service configuration.', external: false }
}

export const backend = deployment()
