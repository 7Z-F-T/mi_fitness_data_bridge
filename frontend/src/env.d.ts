/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

interface Window {
  /** Injected by the local FastAPI server when it serves the built dashboard. */
  __MI_FITNESS_RUNTIME__?: {
    apiBase?: string
  }
}
