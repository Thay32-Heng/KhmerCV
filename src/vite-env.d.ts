/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Backend base URL. Defaults to http://127.0.0.1:8000. */
  readonly VITE_API_BASE_URL?: string;
  /** "server" forces account-based mode (hosted builds); "browser" forces localStorage. */
  readonly VITE_STORAGE_MODE?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

