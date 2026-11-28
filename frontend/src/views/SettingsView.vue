<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  Database,
  ExternalLink,
  FolderOpen,
  KeyRound,
  LogIn,
  QrCode,
  Save,
  ShieldCheck,
  Sparkles,
} from '@lucide/vue'
import { isMockApi, settingsApi } from '../api'
import { ApiRequestError } from '../api/http'
import { useDatabaseStore } from '../stores/database'
import type {
  AccountSettings,
  CoachSettings,
  QrLoginStatusValue,
} from '../api/types'

const { t } = useI18n()
const databaseStore = useDatabaseStore()

const xiaomiLoginUrl =
  'https://account.xiaomi.com/fe/service/login/qrcode?_locale=zh_CN'

const account = ref<AccountSettings | null>(null)
const coach = ref<CoachSettings | null>(null)
const loading = ref(true)
const loadError = ref('')
const accountBusy = ref(false)
const coachBusy = ref(false)
const accountMessage = ref('')
const accountError = ref('')
const accountErrorCode = ref<string | null>(null)
const accountRequestId = ref<string | null>(null)
const cookieInput = ref('')
const cookieMessage = ref('')
const cookieError = ref('')
const qrBusy = ref(false)
const qrSessionId = ref('')
const qrImage = ref('')
const qrStatus = ref<QrLoginStatusValue | null>(null)
const qrMessage = ref('')
const qrError = ref('')
const qrErrorCode = ref<string | null>(null)
const qrExpiresAt = ref<string | null>(null)
let qrTimer: number | null = null
let qrPollSeconds = 2
const coachMessage = ref('')
const coachError = ref('')
const coachErrorCode = ref<string | null>(null)
const coachRequestId = ref<string | null>(null)

const accountForm = reactive({
  userId: '',
  passToken: '',
  region: '',
})

const coachForm = reactive<{
  enabled: boolean
  provider: 'anthropic' | 'openai_compatible'
  model: string
  baseUrl: string
  language: 'zh-CN' | 'en'
  profileWeeks: number
  defaultPlanWeeks: number
  allowDeterministicFallback: boolean
  apiKey: string
  consent: boolean
  clearApiKey: boolean
}>({
  enabled: false,
  provider: 'anthropic',
  model: 'claude-opus-5-5',
  baseUrl: '',
  language: 'zh-CN',
  profileWeeks: 8,
  defaultPlanWeeks: 8,
  allowDeterministicFallback: true,
  apiKey: '',
  consent: false,
  clearApiKey: false,
})

const databasePathInput = ref('')
const databaseMessage = ref('')
const databaseError = ref('')

const databaseStateLabel = computed(() => {
  switch (databaseStore.database?.state) {
    case 'ready':
      return t('settings.databaseReady')
    case 'missing':
      return t('settings.databaseMissing')
    case 'uninitialized':
      return t('settings.databaseUninitialized')
    case 'invalid':
      return t('settings.databaseInvalidState')
    case 'busy':
      return t('settings.databaseBusy')
    default:
      return '—'
  }
})

const databaseSourceLabel = computed(() => {
  switch (databaseStore.database?.source) {
    case 'cli':
      return t('settings.databaseSourceCli')
    case 'env':
      return t('settings.databaseSourceEnv')
    case 'config':
      return t('settings.databaseSourceConfig')
    case 'default':
      return t('settings.databaseSourceDefault')
    default:
      return '—'
  }
})

const databaseInitializeDisabled = computed(
  () =>
    isMockApi ||
    databaseStore.busy ||
    !databaseStore.database?.canInitialize,
)

const databaseSubmitDisabled = computed(
  () =>
    isMockApi ||
    databaseStore.busy ||
    !databaseStore.database?.canSwitch ||
    !databasePathInput.value.trim(),
)

watch(
  () => databaseStore.database?.path,
  (path) => {
    if (path) databasePathInput.value = path
  },
  { immediate: true },
)

const formEndpointKind = computed<'local' | 'remote'>(() => {
  if (coachForm.provider === 'anthropic') return 'remote'
  const value = coachForm.baseUrl.trim()
  if (!value) return 'remote'
  try {
    const host = new URL(value).hostname.toLowerCase()
    if (host === 'localhost' || host.endsWith('.localhost')) return 'local'
    if (host === '::1' || host === '[::1]' || host.startsWith('127.')) {
      return 'local'
    }
    return 'remote'
  } catch {
    return 'remote'
  }
})

const accountSubmitDisabled = computed(
  () =>
    isMockApi ||
    accountBusy.value ||
    !(accountForm.userId.trim() || account.value?.userIdMasked) ||
    !accountForm.passToken.trim(),
)

const coachSubmitDisabled = computed(
  () => isMockApi || coachBusy.value || !coachForm.model.trim(),
)

function applyCoach(value: CoachSettings) {
  coachForm.enabled = value.enabled
  coachForm.provider = value.provider
  coachForm.model = value.model
  coachForm.baseUrl = value.baseUrl ?? ''
  coachForm.language = value.language
  coachForm.profileWeeks = value.profileWeeks
  coachForm.defaultPlanWeeks = value.defaultPlanWeeks
  coachForm.allowDeterministicFallback = value.allowDeterministicFallback
  coachForm.apiKey = ''
  coachForm.consent = false
  coachForm.clearApiKey = false
}

function errorText(cause: unknown, fallback: string): string {
  return cause instanceof Error ? cause.message : fallback
}

/**
 * Cookie values are easy to copy with quotes, a `name=` prefix, a trailing
 * semicolon or a line break. Tokens never contain whitespace, so normalizing
 * here turns a common paste mistake into a useful login attempt instead of a
 * 401/422.
 */
function normalizeCookieValue(value: string, name: 'userId' | 'passToken'): string {
  let result = value.trim()
  if (
    (result.startsWith('"') && result.endsWith('"')) ||
    (result.startsWith("'") && result.endsWith("'"))
  ) {
    result = result.slice(1, -1).trim()
  }
  result = result.replace(new RegExp(`^${name}\\s*=\\s*`, 'i'), '')
  result = result.replace(/;.*$/, '')
  return result.replace(/\s+/g, '')
}

type ParsedCookie = {
  userId: string | null
  passToken: string | null
}

function parseCookieText(raw: string): ParsedCookie {
  const result: ParsedCookie = { userId: null, passToken: null }
  // Accept a Cookie header, a devtools multi-line copy, or tab-separated rows.
  // Cookie values never contain raw newlines, so treating them as separators is
  // safe. A leading `Cookie:` header prefix is optional.
  const normalized = raw
    .replace(/^\s*cookie\s*:\s*/i, '')
    .replace(/[\r\n]+/g, ';')
  for (const part of normalized.split(';')) {
    const item = part.trim()
    if (!item) continue
    let name = ''
    let value = ''
    const tabbed = item.match(/^(userId|passToken)\s*\t\s*(.+)$/i)
    if (tabbed) {
      name = tabbed[1].trim().toLowerCase()
      value = tabbed[2].trim()
    } else {
      const separator = item.indexOf('=')
      if (separator <= 0) continue
      name = item.slice(0, separator).trim().toLowerCase()
      value = item.slice(separator + 1).trim()
    }
    if (!value) continue
    if (
      (value.startsWith('"') && value.endsWith('"')) ||
      (value.startsWith("'") && value.endsWith("'"))
    ) {
      value = value.slice(1, -1).trim()
    }
    if (name === 'userid') result.userId = value
    else if (name === 'passtoken') result.passToken = value
  }
  return result
}

function applyCookieText(raw: string) {
  const parsed = parseCookieText(raw)
  const found: string[] = []
  const missing: string[] = []
  if (parsed.userId) {
    accountForm.userId = parsed.userId
    found.push('userId')
  } else {
    missing.push('userId')
  }
  if (parsed.passToken) {
    accountForm.passToken = parsed.passToken
    found.push('passToken')
  } else {
    missing.push('passToken')
  }

  if (found.length) {
    // Do not keep the full cookie string around once the values are extracted.
    cookieInput.value = ''
    cookieMessage.value = missing.length
      ? t('settings.cookieParsedPartial', {
          found: found.join(', '),
          missing: missing.join(', '),
        })
      : t('settings.cookieParsed')
    cookieError.value = ''
  } else {
    cookieMessage.value = ''
    cookieError.value = t('settings.cookieParseFailed')
  }
}

function parseCookieInput() {
  if (cookieInput.value.trim()) applyCookieText(cookieInput.value)
}

function onCookiePaste(event: ClipboardEvent) {
  const text = event.clipboardData?.getData('text') ?? ''
  if (!text.trim()) return
  const parsed = parseCookieText(text)
  if (parsed.userId || parsed.passToken) {
    // Swallow the paste so the raw cookie never lands in the textarea.
    event.preventDefault()
    applyCookieText(text)
  }
}

function setApiError(
  cause: unknown,
  fallback: string,
  codeRef: { value: string | null },
  requestRef: { value: string | null },
): string {
  if (cause instanceof ApiRequestError) {
    codeRef.value = cause.code ?? null
    requestRef.value = cause.requestId ?? null
  } else {
    codeRef.value = null
    requestRef.value = null
  }
  return errorText(cause, fallback)
}

async function refresh() {
  loading.value = true
  loadError.value = ''
  try {
    const [accountValue, coachValue] = await Promise.all([
      settingsApi.getAccount(),
      settingsApi.getCoach(),
    ])
    account.value = accountValue
    coach.value = coachValue
    accountForm.region = accountValue.region
    applyCoach(coachValue)
  } catch (cause) {
    loadError.value = errorText(cause, t('settings.loadFailed'))
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void refresh()
  void databaseStore.refresh()
})

function databaseErrorText(fallback: string): string {
  switch (databaseStore.errorCode) {
    case 'DATABASE_PATH_INVALID':
      return t('settings.databasePathInvalid')
    case 'DATABASE_INVALID':
      return t('settings.databaseInvalid')
    case 'DATABASE_INIT_FAILED':
      return t('settings.databaseInitializationFailed')
    case 'DATABASE_PATH_LOCKED':
      return t('settings.databaseLocked')
    case 'SYNC_IN_PROGRESS':
      return t('settings.databaseSyncBusy')
    default:
      return databaseStore.error || fallback
  }
}

async function initializeDatabase() {
  if (databaseInitializeDisabled.value) return
  databaseMessage.value = ''
  databaseError.value = ''
  const ok = await databaseStore.initialize()
  if (ok) {
    databaseMessage.value = t('settings.databaseInitialized')
    databasePathInput.value = databaseStore.database?.path ?? databasePathInput.value
  } else {
    databaseError.value = databaseErrorText(
      t('settings.databaseInitializationFailed'),
    )
  }
}

async function switchDatabase() {
  const path = databasePathInput.value.trim()
  if (!path) {
    databaseError.value = t('settings.databasePathRequired')
    return
  }
  if (!/\.(db|sqlite|sqlite3)$/i.test(path)) {
    databaseError.value = t('settings.databasePathInvalid')
    return
  }
  if (databaseSubmitDisabled.value) return
  if (!window.confirm(t('settings.databaseSwitchConfirm', { path }))) return
  databaseMessage.value = ''
  databaseError.value = ''
  const ok = await databaseStore.switchTo(path)
  if (ok) {
    // Every view should refetch from the newly selected cache.
    window.location.reload()
  } else {
    databaseError.value = databaseErrorText(t('settings.databaseSwitchFailed'))
  }
}

const qrExpiresLabel = computed(() => {
  if (!qrExpiresAt.value) return ''
  const value = new Date(qrExpiresAt.value)
  return Number.isNaN(value.getTime()) ? '' : value.toLocaleTimeString()
})

function qrStartError(cause: unknown): string {
  if (cause instanceof ApiRequestError) {
    switch (cause.code) {
      case 'QR_LOGIN_IN_PROGRESS':
        return t('settings.qrInProgress')
      case 'QR_RATE_LIMITED':
        return t('settings.qrRateLimited')
      case 'QR_LOGIN_START_FAILED':
        return t('settings.qrStartFailed')
    }
  }
  return errorText(cause, t('settings.qrStartFailed'))
}

function qrErrorMessage(code: string | null, fallback: string | null): string {
  switch (code) {
    case 'QR_LOGIN_START_FAILED':
      return t('settings.qrStartFailed')
    case 'QR_LOGIN_REJECTED':
      return t('settings.qrRiskHint')
    case 'QR_LOGIN_LIMIT':
      return t('settings.qrLimit')
    case 'KEYRING_UNAVAILABLE':
      return t('settings.qrKeyring')
    case 'SETTINGS_STORAGE_ERROR':
      return t('settings.qrStorage')
    case 'QR_LOGIN_INVALID':
    case 'QR_LOGIN_ERROR':
      return t('settings.qrFailed')
    default:
      return fallback ?? t('settings.qrFailed')
  }
}

function stopQrPolling() {
  if (qrTimer !== null) {
    window.clearInterval(qrTimer)
    qrTimer = null
  }
}

function startQrPolling() {
  stopQrPolling()
  qrTimer = window.setInterval(
    () => {
      void pollQrStatus()
    },
    Math.max(1, qrPollSeconds) * 1000,
  )
}

async function pollQrStatus() {
  const sessionId = qrSessionId.value
  if (!sessionId) {
    stopQrPolling()
    return
  }
  try {
    const status = await settingsApi.getQrLoginStatus(sessionId)
    if (qrSessionId.value !== sessionId) return
    qrStatus.value = status.status
    qrErrorCode.value = status.errorCode
    if (status.status === 'pending') return

    stopQrPolling()
    qrImage.value = ''
    qrSessionId.value = ''
    if (status.status === 'success') {
      qrError.value = ''
      qrMessage.value = t('settings.qrSuccess')
      try {
        const accountValue = await settingsApi.getAccount()
        account.value = accountValue
        accountForm.region = accountValue.region
      } catch {
        // The success message is still valid; the account refresh is best-effort.
      }
    } else if (status.status === 'error') {
      qrMessage.value = ''
      qrError.value = qrErrorMessage(status.errorCode, null)
    } else {
      qrError.value = ''
      qrMessage.value =
        status.status === 'expired'
          ? t('settings.qrExpired')
          : t('settings.qrCancelled')
    }
  } catch (cause) {
    stopQrPolling()
    qrSessionId.value = ''
    qrImage.value = ''
    qrError.value =
      cause instanceof ApiRequestError && cause.code === 'QR_SESSION_NOT_FOUND'
        ? t('settings.qrExpired')
        : errorText(cause, t('settings.qrPollFailed'))
    qrErrorCode.value =
      cause instanceof ApiRequestError ? (cause.code ?? null) : null
  }
}

async function startQrLogin() {
  if (isMockApi || qrBusy.value || qrSessionId.value) return
  qrBusy.value = true
  qrMessage.value = ''
  qrError.value = ''
  qrErrorCode.value = null
  qrStatus.value = null
  try {
    const result = await settingsApi.startQrLogin()
    qrSessionId.value = result.sessionId
    qrImage.value = result.qrImage
    qrExpiresAt.value = result.expiresAt
    qrStatus.value = 'pending'
    qrMessage.value = t('settings.qrHint')
    qrPollSeconds = result.pollIntervalSeconds || 2
    startQrPolling()
  } catch (cause) {
    qrError.value = qrStartError(cause)
    qrErrorCode.value =
      cause instanceof ApiRequestError ? (cause.code ?? null) : null
  } finally {
    qrBusy.value = false
  }
}

async function cancelQrLogin() {
  const sessionId = qrSessionId.value
  if (!sessionId) return
  stopQrPolling()
  qrSessionId.value = ''
  qrImage.value = ''
  qrStatus.value = 'cancelled'
  qrError.value = ''
  qrErrorCode.value = null
  qrMessage.value = t('settings.qrCancelled')
  try {
    await settingsApi.cancelQrLogin(sessionId)
  } catch {
    // The local state is already cleared; the backend session expires on its own.
  }
}

onBeforeUnmount(() => {
  stopQrPolling()
  const sessionId = qrSessionId.value
  qrSessionId.value = ''
  if (sessionId) {
    void settingsApi.cancelQrLogin(sessionId).catch(() => {})
  }
})

async function saveAccount() {
  if (qrSessionId.value) {
    await cancelQrLogin()
  }
  qrMessage.value = ''
  qrError.value = ''
  qrErrorCode.value = null
  if (accountSubmitDisabled.value) return
  accountBusy.value = true
  accountMessage.value = ''
  accountError.value = ''
  accountErrorCode.value = null
  accountRequestId.value = null
  cookieInput.value = ''
  cookieMessage.value = ''
  cookieError.value = ''
  try {
    const result = await settingsApi.loginAccount({
      userId: normalizeCookieValue(accountForm.userId, 'userId') || null,
      passToken: normalizeCookieValue(accountForm.passToken, 'passToken'),
      region: accountForm.region.trim().toLowerCase() || null,
    })
    account.value = result
    accountForm.userId = ''
    accountForm.passToken = ''
    accountForm.region = result.region
    cookieInput.value = ''
    accountMessage.value = t('settings.accountSaved')
  } catch (cause) {
    accountError.value = setApiError(
      cause,
      t('settings.accountFailed'),
      accountErrorCode,
      accountRequestId,
    )
  } finally {
    accountBusy.value = false
  }
}

async function saveCoach() {
  if (coachSubmitDisabled.value) return
  coachBusy.value = true
  coachMessage.value = ''
  coachError.value = ''
  coachErrorCode.value = null
  coachRequestId.value = null
  try {
    const result = await settingsApi.updateCoach({
      enabled: coachForm.enabled,
      provider: coachForm.provider,
      model: coachForm.model.trim(),
      baseUrl:
        coachForm.provider === 'openai_compatible'
          ? coachForm.baseUrl.trim() || null
          : null,
      language: coachForm.language,
      profileWeeks: Number(coachForm.profileWeeks) || 8,
      defaultPlanWeeks: Number(coachForm.defaultPlanWeeks) || 8,
      allowDeterministicFallback: coachForm.allowDeterministicFallback,
      apiKey: coachForm.apiKey.trim() || null,
      consent: coachForm.consent,
      clearApiKey: coachForm.clearApiKey,
    })
    coach.value = result
    applyCoach(result)
    coachMessage.value = t('settings.saved')
  } catch (cause) {
    coachError.value = setApiError(
      cause,
      t('settings.saveFailed'),
      coachErrorCode,
      coachRequestId,
    )
  } finally {
    coachBusy.value = false
  }
}
</script>

<template>
  <div class="container">
    <section class="page-heading">
      <div>
        <p class="eyebrow">{{ t('nav.settings') }}</p>
        <h1>{{ t('settings.title') }}</h1>
        <p>{{ t('settings.subtitle') }}</p>
      </div>
      <span v-if="isMockApi" class="badge demo-badge">{{ t('settings.demo') }}</span>
    </section>

    <div v-if="isMockApi" class="settings-notice">
      {{ t('settings.demoNotice') }}
    </div>

    <p v-if="loading" class="local-note">{{ t('common.loading') }}</p>
    <p v-else-if="loadError" class="local-note error-text">{{ loadError }}</p>

    <template v-else>
      <section class="settings-card card">
        <div class="settings-head">
          <span class="settings-icon"><Database :size="20" /></span>
          <div>
            <h2>{{ t('settings.databaseTitle') }}</h2>
            <p class="muted">{{ t('settings.databaseIntro') }}</p>
          </div>
          <span
            class="badge"
            :class="{ 'badge-ok': databaseStore.database?.state === 'ready' }"
          >
            {{ databaseStateLabel }}
          </span>
        </div>

        <p v-if="databaseStore.loading" class="local-note">
          {{ t('settings.databaseLoading') }}
        </p>
        <p
          v-else-if="databaseStore.error && !databaseStore.database"
          class="local-note error-text"
        >
          {{ databaseStore.error || t('settings.databaseUnavailable') }}
        </p>

        <dl v-if="databaseStore.database" class="status-grid">
          <div class="span-2">
            <dt>{{ t('settings.databasePath') }}</dt>
            <dd class="database-path">{{ databaseStore.database.path }}</dd>
          </div>
          <div>
            <dt>{{ t('settings.databaseSource') }}</dt>
            <dd>{{ databaseSourceLabel }}</dd>
          </div>
          <div>
            <dt>{{ t('settings.databaseData') }}</dt>
            <dd>
              {{
                databaseStore.database?.hasData
                  ? t('settings.databaseHasData')
                  : t('settings.databaseNoData')
              }}
            </dd>
          </div>
        </dl>

        <p
          v-if="databaseStore.database?.state === 'invalid'"
          class="local-note error-text"
        >
          {{ t('settings.databaseInvalid') }}
        </p>
        <p
          v-if="databaseStore.database && !databaseStore.database.canSwitch"
          class="local-note warning-text"
        >
          {{ t('settings.databaseLocked') }}
        </p>

        <div v-if="databaseStore.database?.canInitialize" class="form-actions">
          <button
            type="button"
            class="ghost-button"
            :disabled="databaseInitializeDisabled"
            @click="initializeDatabase"
          >
            <Database :size="15" />
            {{
              databaseStore.busy
                ? t('settings.databaseInitializing')
                : t('settings.databaseInitialize')
            }}
          </button>
        </div>

        <form class="settings-form" @submit.prevent="switchDatabase">
          <label class="span-2">
            {{ t('settings.databaseSwitchLabel') }}
            <input
              v-model="databasePathInput"
              :disabled="
                !databaseStore.database?.canSwitch || databaseStore.busy
              "
              spellcheck="false"
            />
          </label>
          <div class="form-actions">
            <button
              class="primary-button"
              type="submit"
              :disabled="databaseSubmitDisabled"
            >
              <FolderOpen :size="15" />
              {{ t('settings.databaseSwitch') }}
            </button>
          </div>
        </form>

        <p class="local-note">{{ t('settings.databaseSwitchHint') }}</p>
        <p v-if="databaseMessage" class="local-note success-text">
          {{ databaseMessage }}
        </p>
        <p v-if="databaseError" class="local-note error-text">
          {{ databaseError }}
        </p>
      </section>

      <section class="settings-card card">
        <div class="settings-head">
          <span class="settings-icon"><ShieldCheck :size="20" /></span>
          <div>
            <h2>{{ t('settings.accountTitle') }}</h2>
            <p class="muted">{{ t('settings.accountIntro') }}</p>
          </div>
          <span class="badge" :class="{ 'badge-ok': account?.configured }">
            {{
              account?.configured
                ? t('settings.accountConfigured')
                : t('settings.accountMissing')
            }}
          </span>
        </div>

        <dl class="status-grid">
          <div>
            <dt>{{ t('settings.accountUser') }}</dt>
            <dd>{{ account?.userIdMasked ?? '—' }}</dd>
          </div>
          <div>
            <dt>{{ t('settings.accountRegion') }}</dt>
            <dd>{{ account?.region ?? '—' }}</dd>
          </div>
          <div>
            <dt>{{ t('settings.accountMode') }}</dt>
            <dd>{{ account?.mode ?? '—' }}</dd>
          </div>
        </dl>

        <p v-if="account?.keyringWarning" class="local-note error-text">
          {{ account.keyringWarning }}
        </p>

        <form class="settings-form" @submit.prevent="saveAccount">
          <div class="field span-2">
            <label for="account-cookie">{{ t('settings.cookiePasteLabel') }}</label>
            <textarea
              id="account-cookie"
              v-model="cookieInput"
              rows="2"
              spellcheck="false"
              :placeholder="t('settings.cookiePastePlaceholder')"
              @paste="onCookiePaste"
            ></textarea>
            <div class="cookie-parse-actions">
              <button
                type="button"
                class="ghost-button"
                :disabled="!cookieInput.trim()"
                @click="parseCookieInput"
              >
                {{ t('settings.cookieParse') }}
              </button>
              <span class="local-note">{{ t('settings.cookiePasteHint') }}</span>
            </div>
            <p v-if="cookieMessage" class="local-note success-text">
              {{ cookieMessage }}
            </p>
            <p v-if="cookieError" class="local-note error-text">
              {{ cookieError }}
            </p>
          </div>

          <label>
            {{ t('settings.userId') }}
            <input
              v-model="accountForm.userId"
              autocomplete="off"
              spellcheck="false"
              maxlength="128"
              :placeholder="
                account?.userIdMasked
                  ? t('settings.userIdKeep')
                  : t('settings.userIdPlaceholder')
              "
            />
          </label>
          <label>
            {{ t('settings.passToken') }}
            <input
              v-model="accountForm.passToken"
              type="password"
              autocomplete="off"
              spellcheck="false"
              maxlength="4096"
              required
            />
          </label>
          <label>
            {{ t('settings.region') }}
            <input v-model="accountForm.region" maxlength="16" placeholder="cn" />
          </label>
          <div class="form-actions">
            <button
              class="primary-button"
              type="submit"
              :disabled="accountSubmitDisabled"
            >
              <LogIn :size="15" />
              {{ accountBusy ? t('settings.loggingIn') : t('settings.login') }}
            </button>
            <a
              class="ghost-button"
              :href="xiaomiLoginUrl"
              target="_blank"
              rel="noreferrer"
            >
              <ExternalLink :size="14" />
              {{ t('settings.openXiaomi') }}
            </a>
            <button
              type="button"
              class="ghost-button"
              :disabled="isMockApi || qrBusy || Boolean(qrSessionId)"
              @click="startQrLogin"
            >
              <QrCode :size="15" />
              {{ qrBusy ? t('settings.qrStarting') : t('settings.qrLogin') }}
            </button>
          </div>
        </form>

        <div v-if="qrSessionId" class="qr-panel">
          <div class="qr-head">
            <strong>{{ t('settings.qrTitle') }}</strong>
            <span class="badge">{{ t('settings.experimental') }}</span>
          </div>
          <img
            v-if="qrImage"
            class="qr-image"
            :src="qrImage"
            :alt="t('settings.qrAlt')"
          />
          <p class="local-note">{{ qrMessage || t('settings.qrHint') }}</p>
          <p v-if="qrExpiresLabel" class="local-note">
            {{ t('settings.qrExpires', { time: qrExpiresLabel }) }}
          </p>
          <p class="local-note warning-text">{{ t('settings.qrRiskHint') }}</p>
          <button type="button" class="ghost-button" @click="cancelQrLogin">
            {{ t('settings.qrCancel') }}
          </button>
        </div>

        <p class="local-note">{{ t('settings.howTo') }}</p>
        <p v-if="qrMessage && !qrSessionId" class="local-note success-text">
          {{ qrMessage }}
        </p>
        <p v-if="qrError" class="local-note error-text">{{ qrError }}</p>
        <p v-if="qrErrorCode" class="local-note error-meta">
          <code>{{ qrErrorCode }}</code>
        </p>
        <p v-if="accountMessage" class="local-note success-text">
          {{ accountMessage }}
        </p>
        <p v-if="accountError" class="local-note error-text">{{ accountError }}</p>
        <p v-if="accountErrorCode" class="local-note error-meta">
          <code>{{ accountErrorCode }}</code>
          <span v-if="accountRequestId">
            · requestId {{ accountRequestId }}
          </span>
        </p>
        <ul v-if="accountErrorCode === 'ACCOUNT_LOGIN_FAILED'" class="error-hints">
          <li>{{ t('settings.accountHint1') }}</li>
          <li>{{ t('settings.accountHint2') }}</li>
          <li>{{ t('settings.accountHint3') }}</li>
        </ul>
      </section>

      <section class="settings-card card">
        <div class="settings-head">
          <span class="settings-icon"><Sparkles :size="20" /></span>
          <div>
            <h2>{{ t('settings.coachTitle') }}</h2>
            <p class="muted">{{ t('settings.coachIntro') }}</p>
          </div>
          <span class="badge" :class="{ 'badge-ok': coach?.enabled }">
            {{ coach?.enabled ? t('settings.coachOn') : t('settings.coachOff') }}
          </span>
        </div>

        <div class="status-chips">
          <span class="badge" :class="{ 'badge-ok': coach?.keyConfigured }">
            <KeyRound :size="13" />
            {{
              coach?.keyConfigured
                ? t('settings.keyConfigured')
                : t('settings.keyMissing')
            }}
          </span>
          <span class="badge">
            {{ coach?.endpointKind === 'local' ? 'local' : 'remote' }}
          </span>
          <span class="badge" :class="{ 'badge-ok': coach?.consentSatisfied }">
            {{
              coach?.consentSatisfied
                ? t('settings.consentRecorded')
                : t('settings.consentMissing')
            }}
          </span>
        </div>

        <form class="settings-form" @submit.prevent="saveCoach">
          <label class="checkbox-row checkbox-full">
            <input v-model="coachForm.enabled" type="checkbox" />
            <span>{{ t('settings.coachEnabled') }}</span>
          </label>

          <label>
            {{ t('settings.provider') }}
            <select v-model="coachForm.provider">
              <option value="anthropic">anthropic</option>
              <option value="openai_compatible">openai_compatible</option>
            </select>
          </label>
          <label>
            {{ t('settings.model') }}
            <input v-model="coachForm.model" maxlength="200" required />
          </label>
          <label v-if="coachForm.provider === 'openai_compatible'" class="span-2">
            {{ t('settings.baseUrl') }}
            <input
              v-model="coachForm.baseUrl"
              placeholder="https://api.example.com/v1 或 http://127.0.0.1:11434/v1"
              maxlength="500"
            />
          </label>
          <label class="span-2">
            {{ t('settings.apiKey') }}
            <input
              v-model="coachForm.apiKey"
              type="password"
              autocomplete="off"
              spellcheck="false"
              maxlength="4096"
              :placeholder="
                coach?.keyConfigured
                  ? t('settings.apiKeyKeep')
                  : t('settings.apiKeyPlaceholder')
              "
            />
          </label>
          <label class="checkbox-row checkbox-full">
            <input
              v-model="coachForm.clearApiKey"
              type="checkbox"
              :disabled="!coach?.keyConfigured"
            />
            <span>{{ t('settings.clearKey') }}</span>
          </label>

          <label>
            {{ t('settings.language') }}
            <select v-model="coachForm.language">
              <option value="zh-CN">中文</option>
              <option value="en">English</option>
            </select>
          </label>
          <label>
            {{ t('settings.profileWeeks') }}
            <input
              v-model.number="coachForm.profileWeeks"
              type="number"
              min="4"
              max="52"
            />
          </label>
          <label>
            {{ t('settings.planWeeks') }}
            <input
              v-model.number="coachForm.defaultPlanWeeks"
              type="number"
              min="4"
              max="24"
            />
          </label>
          <label class="checkbox-row checkbox-full">
            <input v-model="coachForm.allowDeterministicFallback" type="checkbox" />
            <span>{{ t('settings.fallback') }}</span>
          </label>

          <label
            v-if="coachForm.enabled && formEndpointKind === 'remote'"
            class="checkbox-row checkbox-full consent-row"
          >
            <input v-model="coachForm.consent" type="checkbox" />
            <span>{{ t('settings.consent') }}</span>
          </label>
          <p
            v-if="coachForm.enabled && formEndpointKind === 'remote'"
            class="local-note span-2"
          >
            {{ t('settings.consentHint') }}
          </p>
          <p
            v-else-if="coachForm.enabled && formEndpointKind === 'local'"
            class="local-note span-2"
          >
            {{ t('settings.localHint') }}
          </p>

          <p
            v-if="coachForm.provider === 'anthropic' && coach && !coach.anthropicExtraAvailable"
            class="local-note error-text span-2"
          >
            {{ t('settings.anthropicMissing') }}
          </p>

          <div class="form-actions span-2">
            <button
              class="primary-button"
              type="submit"
              :disabled="coachSubmitDisabled"
            >
              <Save :size="15" />
              {{ coachBusy ? t('settings.saving') : t('settings.save') }}
            </button>
            <span class="local-note">{{ t('settings.keyringNote') }}</span>
          </div>
        </form>

        <p v-if="coachMessage" class="local-note success-text">
          {{ coachMessage }}
        </p>
        <p v-if="coachError" class="local-note error-text">{{ coachError }}</p>
        <p v-if="coachErrorCode" class="local-note error-meta">
          <code>{{ coachErrorCode }}</code>
          <span v-if="coachRequestId">
            · requestId {{ coachRequestId }}
          </span>
        </p>
      </section>
    </template>
  </div>
</template>

<style scoped>
.page-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 22px;
}

.page-heading h1 {
  margin-top: 4px;
  font-size: 1.5rem;
  letter-spacing: -0.02em;
}

.page-heading p {
  margin-top: 6px;
  color: var(--text-muted);
  font-size: 0.88rem;
}

.eyebrow {
  color: var(--text-faint);
  font-size: 0.7rem;
  font-weight: 700;
  letter-spacing: 0.1em;
  text-transform: uppercase;
}

.demo-badge {
  border-color: transparent;
  background: var(--accent-soft);
  color: var(--accent-strong);
}

.settings-notice {
  margin-bottom: 18px;
  padding: 11px 13px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-2);
  color: var(--text-muted);
  font-size: 0.82rem;
}

.settings-card {
  margin-bottom: 22px;
  padding: 22px;
}

.settings-head {
  display: flex;
  align-items: flex-start;
  gap: 13px;
}

.settings-head h2 {
  font-size: 1.05rem;
  font-weight: 700;
}

.settings-head .badge {
  margin-left: auto;
  flex: 0 0 auto;
}

.settings-icon {
  display: inline-flex;
  width: 40px;
  height: 40px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border-radius: 12px;
  background: var(--accent-soft);
  color: var(--accent);
}

.muted {
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 0.82rem;
  line-height: 1.5;
}

.status-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 12px;
  margin: 18px 0;
  padding: 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-2);
}

.status-grid dt {
  color: var(--text-faint);
  font-size: 0.72rem;
  font-weight: 600;
}

.status-grid dd {
  margin-top: 3px;
  font-size: 0.84rem;
  font-weight: 600;
  word-break: break-all;
}

.status-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 18px 0;
}

.status-chips .badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.badge-ok {
  border-color: transparent;
  background: var(--accent-soft);
  color: var(--accent-strong);
}

.settings-form {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-top: 18px;
}

.settings-form label {
  display: flex;
  flex-direction: column;
  gap: 6px;
  color: var(--text-muted);
  font-size: 0.78rem;
  font-weight: 600;
}

.settings-form input,
.settings-form select,
.settings-form textarea {
  width: 100%;
  min-height: 38px;
  padding: 8px 10px;
  border: 1px solid var(--border, rgba(148, 163, 184, 0.35));
  border-radius: 8px;
  background: var(--surface-2);
  color: var(--text);
  font: inherit;
  font-weight: 400;
}

.settings-form textarea {
  min-height: 58px;
  resize: vertical;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.8rem;
}

.settings-form input:focus,
.settings-form select:focus,
.settings-form textarea:focus {
  outline: 2px solid color-mix(in srgb, var(--accent) 45%, transparent);
  outline-offset: 1px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cookie-parse-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.cookie-parse-actions .local-note {
  margin: 0;
  flex: 1 1 260px;
}

.qr-panel {
  margin-top: 18px;
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-2);
}

.qr-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.qr-head strong {
  font-size: 0.92rem;
}

.qr-image {
  display: block;
  width: min(100%, 240px);
  margin: 14px auto;
  padding: 10px;
  border-radius: 10px;
  background: #ffffff;
}

.qr-panel .local-note {
  margin-top: 8px;
}

.warning-text {
  color: var(--warning, #b45309);
}

.span-2 {
  grid-column: span 2;
}

.checkbox-row {
  flex-direction: row !important;
  align-items: center;
  gap: 8px !important;
}

.checkbox-row input {
  width: auto;
  min-height: 0;
  margin: 0;
}

.checkbox-full {
  grid-column: span 2;
}

.consent-row {
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface-2);
}

.form-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 4px;
}

.form-actions .local-note {
  margin: 0;
  flex: 1 1 240px;
}

.primary-button,
.ghost-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 38px;
  padding: 8px 14px;
  border-radius: 8px;
  font-size: 0.8rem;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
}

.primary-button {
  border: 1px solid transparent;
  background: var(--accent);
  color: #ffffff;
}

.primary-button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.ghost-button {
  border: 1px solid var(--border, rgba(148, 163, 184, 0.35));
  background: transparent;
  color: var(--text);
}

.local-note {
  margin-top: 12px;
  color: var(--text-faint);
  font-size: 0.78rem;
  line-height: 1.5;
}

.success-text {
  color: var(--accent-strong);
}

.error-text {
  color: var(--danger, #dc2626);
}

.error-meta code {
  padding: 2px 6px;
  border-radius: 5px;
  background: var(--surface-3);
  color: var(--text-muted);
  font-size: 0.74rem;
}

.error-hints {
  margin: 8px 0 0;
  padding-left: 18px;
  color: var(--text-muted);
  font-size: 0.78rem;
  line-height: 1.55;
}

.error-hints li + li {
  margin-top: 4px;
}

@media (max-width: 720px) {
  .settings-form {
    grid-template-columns: 1fr;
  }

  .span-2,
  .checkbox-full {
    grid-column: span 1;
  }
}
</style>
