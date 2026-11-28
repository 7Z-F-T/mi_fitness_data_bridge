import type { CoachApi, FitnessApi, SettingsApi, SystemApi } from './types'
import {
  mockApi,
  mockCoachApi,
  mockSettingsApi,
  mockSystemApi,
} from './mock'
import {
  createCoachHttpApi,
  createHttpApi,
  createSettingsHttpApi,
  createSystemHttpApi,
} from './http'

// The local FastAPI server injects this runtime marker when it serves the
// built dashboard. A static build (GitHub Pages demo or `pnpm preview`) has no
// marker and keeps the synthetic demo data unless VITE_API_BASE_URL is set.
const runtimeBaseUrl =
  typeof window !== 'undefined'
    ? window.__MI_FITNESS_RUNTIME__?.apiBase?.trim()
    : undefined

const baseUrl = runtimeBaseUrl || import.meta.env.VITE_API_BASE_URL?.trim()

/**
 * Default to synthetic demo data. Set VITE_API_BASE_URL to a local,
 * read-only HTTP API to connect the real SQLite cache (see README), or serve
 * the built dashboard from `mi-fitness-bridge desktop` / `web`.
 */
export const isMockApi = !baseUrl

export const api: FitnessApi = baseUrl ? createHttpApi(baseUrl) : mockApi
export const coachApi: CoachApi = baseUrl ? createCoachHttpApi(baseUrl) : mockCoachApi
export const settingsApi: SettingsApi = baseUrl
  ? createSettingsHttpApi(baseUrl)
  : mockSettingsApi
export const systemApi: SystemApi = baseUrl
  ? createSystemHttpApi(baseUrl)
  : mockSystemApi
