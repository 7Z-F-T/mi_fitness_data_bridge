import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { isMockApi, systemApi } from '../api'
import { ApiRequestError } from '../api/http'
import type { AccountSettings, DatabaseStatus } from '../api/types'

export type DatabaseOnboardingMode = 'setup' | 'invalid' | 'account' | 'empty' | null

export const useDatabaseStore = defineStore('database', () => {
  const database = ref<DatabaseStatus | null>(null)
  const account = ref<AccountSettings | null>(null)
  const loading = ref(false)
  const busy = ref(false)
  const error = ref('')
  const errorCode = ref<string | null>(null)

  function recordError(cause: unknown): void {
    error.value = cause instanceof Error ? cause.message : ''
    errorCode.value =
      cause instanceof ApiRequestError ? (cause.code ?? null) : null
  }

  const onboardingMode = computed<DatabaseOnboardingMode>(() => {
    if (isMockApi || database.value === null) return null
    if (
      database.value.state === 'missing' ||
      database.value.state === 'uninitialized'
    ) {
      return 'setup'
    }
    if (database.value.state === 'invalid') return 'invalid'
    if (database.value.state === 'ready' && !database.value.hasData) {
      return account.value?.configured ? 'empty' : 'account'
    }
    return null
  })

  async function refresh(): Promise<void> {
    if (isMockApi || loading.value) return
    loading.value = true
    error.value = ''
    errorCode.value = null
    try {
      const status = await systemApi.getStatus()
      database.value = status.database
      account.value = status.account
    } catch (cause) {
      recordError(cause)
    } finally {
      loading.value = false
    }
  }

  async function initialize(): Promise<boolean> {
    if (isMockApi || busy.value) return false
    busy.value = true
    error.value = ''
    errorCode.value = null
    try {
      database.value = await systemApi.initializeDatabase()
      await refresh()
      return true
    } catch (cause) {
      recordError(cause)
      return false
    } finally {
      busy.value = false
    }
  }

  async function switchTo(path: string): Promise<boolean> {
    if (isMockApi || busy.value) return false
    busy.value = true
    error.value = ''
    errorCode.value = null
    try {
      database.value = await systemApi.switchDatabase(path)
      await refresh()
      return true
    } catch (cause) {
      recordError(cause)
      return false
    } finally {
      busy.value = false
    }
  }

  return {
    database,
    account,
    loading,
    busy,
    error,
    errorCode,
    onboardingMode,
    refresh,
    initialize,
    switchTo,
  }
})
