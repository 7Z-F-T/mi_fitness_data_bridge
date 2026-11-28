<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import dayjs from 'dayjs'
import { useI18n } from 'vue-i18n'
import {
  CheckCircle2,
  CloudDownload,
  RefreshCw,
  TriangleAlert,
  X,
} from '@lucide/vue'
import { api, isMockApi } from '../api'
import { ApiRequestError } from '../api/http'
import type { SyncStatus, SyncStatusValue } from '../api/types'
import { formatDateTime } from '../utils/format'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ close: [] }>()

const { t, locale } = useI18n()
const status = ref<SyncStatus | null>(null)
const loading = ref(false)
const starting = ref(false)
const error = ref<string | null>(null)
const errorCode = ref<string | null>(null)
const full = ref(false)
type SyncMode = 'incremental' | 'range'
const MAX_SYNC_RANGE_DAYS = 31
const mode = ref<SyncMode>('incremental')
const todayIso = ref(dayjs().format('YYYY-MM-DD'))
const currentMonth = computed(() => todayIso.value.slice(0, 7))
const selectedMonth = ref(currentMonth.value)
const startDate = ref('')
const endDate = ref('')
const showRefresh = ref(false)
const closeButton = ref<HTMLButtonElement | null>(null)
let pollTimer: number | null = null

const active = computed(() => status.value?.active ?? false)

const rangeDays = computed<number | null>(() => {
  if (!startDate.value || !endDate.value) return null
  const start = dayjs(startDate.value)
  const end = dayjs(endDate.value)
  if (!start.isValid() || !end.isValid()) return null
  return end.diff(start, 'day') + 1
})

const rangeError = computed<string | null>(() => {
  if (mode.value !== 'range') return null
  if (!startDate.value || !endDate.value) return t('sync.rangeRequired')
  if (rangeDays.value === null || rangeDays.value < 1) return t('sync.rangeOrder')
  if (rangeDays.value > MAX_SYNC_RANGE_DAYS) return t('sync.rangeTooLong')
  return null
})

const rangeMessage = computed(() => {
  if (rangeError.value) return rangeError.value
  if (rangeDays.value === null) return t('sync.rangeRequired')
  return t('sync.rangeSummary', {
    start: startDate.value,
    end: endDate.value,
    days: rangeDays.value,
  })
})

const startDisabled = computed(
  () => isMockApi || active.value || starting.value || rangeError.value !== null,
)
const needsSettings = computed(() => {
  const codes = new Set([
    'CREDENTIALS_MISSING',
    'CREDENTIALS_INVALID',
    'ADAPTER_CONNECT_FAILED',
  ])
  return codes.has(status.value?.lastErrorCode ?? '') || codes.has(errorCode.value ?? '')
})

function statusLabel(value: SyncStatusValue): string {
  return t(`sync.status.${value}`)
}

function statusClass(value: SyncStatusValue): string {
  return `status-${value}`
}

function dataTypeLabel(value: string): string {
  return t(`sync.types.${value}`)
}

function sourceLabel(value: string): string {
  const key = `sync.sources.${value}`
  const translated = t(key)
  return translated === key ? value : translated
}

async function loadStatus(initial = false) {
  if (!props.open) return
  if (initial) loading.value = true
  try {
    status.value = await api.getSyncStatus()
    error.value = null
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : String(cause)
  } finally {
    if (initial) loading.value = false
  }
}

function startPolling() {
  stopPolling()
  pollTimer = window.setInterval(() => {
    void loadStatus()
  }, 2000)
}

function stopPolling() {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

function applyMonth(month: string) {
  const start = dayjs(`${month}-01`)
  if (!start.isValid()) return
  const today = dayjs(todayIso.value)
  const endOfMonth = start.endOf('month')
  const end = endOfMonth.isAfter(today, 'day') ? today : endOfMonth
  startDate.value = start.format('YYYY-MM-DD')
  endDate.value = end.format('YYYY-MM-DD')
}

function resetRange() {
  todayIso.value = dayjs().format('YYYY-MM-DD')
  selectedMonth.value = currentMonth.value
  applyMonth(selectedMonth.value)
}

function selectPreviousMonth() {
  const base = dayjs(`${selectedMonth.value}-01`)
  selectedMonth.value = (base.isValid() ? base : dayjs())
    .subtract(1, 'month')
    .format('YYYY-MM')
  applyMonth(selectedMonth.value)
}

function selectCurrentMonth() {
  selectedMonth.value = currentMonth.value
  applyMonth(selectedMonth.value)
}

async function startSync() {
  if (startDisabled.value) return
  starting.value = true
  error.value = null
  errorCode.value = null
  showRefresh.value = false
  try {
    const options: {
      full: boolean
      startDate?: string
      endDate?: string
    } = { full: mode.value === 'incremental' ? full.value : false }
    if (mode.value === 'range') {
      options.startDate = startDate.value
      options.endDate = endDate.value
    }
    await api.startSync(options)
    await loadStatus()
    startPolling()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : String(cause)
    errorCode.value = cause instanceof ApiRequestError ? (cause.code ?? null) : null
  } finally {
    starting.value = false
  }
}

function close() {
  emit('close')
}

function refreshPage() {
  window.location.reload()
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && props.open) close()
}

watch(
  () => status.value?.active,
  (isActive, wasActive) => {
    if (wasActive === true && isActive === false) {
      showRefresh.value = status.value?.state === 'completed'
    }
  },
)

watch(mode, (value) => {
  if (value === 'range' && (!startDate.value || !endDate.value)) {
    resetRange()
  }
})

watch(
  () => props.open,
  async (open) => {
    document.body.style.overflow = open ? 'hidden' : ''
    if (open) {
      showRefresh.value = false
      full.value = false
      mode.value = 'incremental'
      resetRange()
      await loadStatus(true)
      startPolling()
      await nextTick()
      closeButton.value?.focus()
    } else {
      stopPolling()
    }
  },
  { immediate: true },
)

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  stopPolling()
  document.body.style.overflow = ''
})
</script>

<template>
  <Teleport to="body">
    <Transition name="modal">
      <div v-if="open" class="sync-overlay" @click.self="close">
        <section
          class="sync-modal card"
          role="dialog"
          aria-modal="true"
          aria-labelledby="sync-title"
        >
          <header class="sync-header">
            <span class="sync-icon"><CloudDownload :size="22" /></span>
            <div>
              <h2 id="sync-title">{{ t('sync.title') }}</h2>
              <p>{{ t('sync.subtitle') }}</p>
            </div>
            <button
              ref="closeButton"
              type="button"
              class="icon-btn"
              :aria-label="t('common.close')"
              :title="t('common.close')"
              @click="close"
            >
              <X :size="18" />
            </button>
          </header>

          <div v-if="isMockApi" class="sync-notice">
            {{ t('sync.demoNotice') }}
          </div>

          <div v-if="status?.lastErrorCode" class="sync-error">
            <TriangleAlert :size="18" />
            <div>
              <strong>{{ t('sync.status.error') }}</strong>
              <p>{{ status.lastErrorMessage }}</p>
              <code>{{ status.lastErrorCode }}</code>
              <RouterLink
                v-if="needsSettings"
                to="/settings"
                class="sync-settings-link"
                @click="close"
              >
                {{ t('sync.openSettings') }}
              </RouterLink>
            </div>
          </div>

          <div v-if="showRefresh" class="sync-success">
            <CheckCircle2 :size="18" />
            <p>{{ t('sync.completed') }}</p>
            <button type="button" class="btn btn-primary" @click="refreshPage">
              {{ t('sync.refreshPage') }}
            </button>
          </div>

          <div class="sync-controls">
            <div class="sync-control-text">
              <p class="sync-control-heading">{{ t('sync.modeTitle') }}</p>
              <div
                class="sync-mode-list"
                role="radiogroup"
                :aria-label="t('sync.modeTitle')"
              >
                <label
                  class="sync-mode-option"
                  :class="{ 'is-active': mode === 'incremental' }"
                >
                  <input
                    v-model="mode"
                    type="radio"
                    name="sync-mode"
                    value="incremental"
                    :disabled="active || starting"
                  />
                  <span class="sync-mode-copy">
                    <strong>{{ t('sync.modeIncremental') }}</strong>
                    <small>{{ t('sync.incrementalHint') }}</small>
                  </span>
                </label>
                <label
                  class="sync-mode-option"
                  :class="{ 'is-active': mode === 'range' }"
                >
                  <input
                    v-model="mode"
                    type="radio"
                    name="sync-mode"
                    value="range"
                    :disabled="active || starting"
                  />
                  <span class="sync-mode-copy">
                    <strong>{{ t('sync.modeRange') }}</strong>
                    <small>{{ t('sync.rangeHint') }}</small>
                  </span>
                </label>
              </div>

              <label v-if="mode === 'incremental'" class="sync-checkbox sync-full">
                <input
                  v-model="full"
                  type="checkbox"
                  :disabled="active || starting"
                />
                <span>{{ t('sync.full') }}</span>
                <small>{{ t('sync.fullHint') }}</small>
              </label>

              <div v-else class="sync-range">
                <div class="sync-range-toolbar">
                  <label class="sync-field sync-field-month">
                    <span>{{ t('sync.quickMonth') }}</span>
                    <input
                      v-model="selectedMonth"
                      type="month"
                      :max="currentMonth"
                      :disabled="active || starting"
                      @change="applyMonth(selectedMonth)"
                    />
                  </label>
                  <button
                    type="button"
                    class="btn btn-ghost sync-range-btn"
                    :disabled="active || starting"
                    @click="selectPreviousMonth"
                  >
                    {{ t('sync.previousMonth') }}
                  </button>
                  <button
                    type="button"
                    class="btn btn-ghost sync-range-btn"
                    :disabled="active || starting"
                    @click="selectCurrentMonth"
                  >
                    {{ t('sync.currentMonth') }}
                  </button>
                </div>
                <div class="sync-range-dates">
                  <label class="sync-field">
                    <span>{{ t('sync.startDate') }}</span>
                    <input
                      v-model="startDate"
                      type="date"
                      :max="todayIso"
                      :disabled="active || starting"
                    />
                  </label>
                  <span class="sync-range-arrow" aria-hidden="true">→</span>
                  <label class="sync-field">
                    <span>{{ t('sync.endDate') }}</span>
                    <input
                      v-model="endDate"
                      type="date"
                      :max="todayIso"
                      :disabled="active || starting"
                    />
                  </label>
                </div>
                <p
                  class="sync-range-note"
                  :class="{ 'is-error': rangeError }"
                  role="status"
                >
                  {{ rangeMessage }}
                </p>
              </div>
            </div>
            <button
              type="button"
              class="btn btn-primary sync-start"
              :disabled="startDisabled"
              @click="startSync"
            >
              <RefreshCw
                :size="16"
                :class="{ spinning: active || starting }"
              />
              {{
                active
                  ? t('sync.running')
                  : starting
                    ? t('sync.starting')
                    : t('sync.start')
              }}
            </button>
          </div>

          <div v-if="error" class="sync-inline-error">
            {{ error }}
            <RouterLink
              v-if="needsSettings"
              to="/settings"
              class="sync-settings-link"
              @click="close"
            >
              {{ t('sync.openSettings') }}
            </RouterLink>
          </div>

          <div class="sync-list">
            <div v-if="loading && !status" class="sync-loading">
              <span class="spinner" />
              {{ t('common.loading') }}
            </div>
            <div v-else-if="status?.items.length" class="sync-items">
              <article
                v-for="item in status.items"
                :key="item.dataType"
                class="sync-item"
              >
                <div class="sync-item-main">
                  <div class="sync-item-title">
                    <strong>{{ dataTypeLabel(item.dataType) }}</strong>
                    <span
                      class="sync-badge"
                      :class="statusClass(item.lastStatus)"
                    >
                      {{ statusLabel(item.lastStatus) }}
                    </span>
                  </div>
                  <p class="sync-item-meta">
                    {{ t('sync.lastSync') }}:
                    {{
                      item.lastSyncedAt
                        ? formatDateTime(item.lastSyncedAt, locale)
                        : t('sync.never')
                    }}
                    <span v-if="item.source !== 'never'">
                      · {{ sourceLabel(item.source) }}
                    </span>
                    <span v-if="item.incremental">
                      · {{ t('sync.incremental') }}
                    </span>
                    <span
                      v-if="item.requestedStartDate && item.requestedEndDate"
                      class="num"
                    >
                      · {{ item.requestedStartDate }} → {{ item.requestedEndDate }}
                    </span>
                  </p>
                </div>

                <div
                  v-if="
                    item.recordsAdded ||
                    item.recordsUpdated ||
                    item.recordsSkipped
                  "
                  class="sync-counts num"
                >
                  <span>{{ t('sync.added') }} {{ item.recordsAdded }}</span>
                  <span>{{ t('sync.updated') }} {{ item.recordsUpdated }}</span>
                  <span>{{ t('sync.skipped') }} {{ item.recordsSkipped }}</span>
                </div>
                <code v-if="item.errorCode" class="sync-error-code">
                  {{ item.errorCode }}
                </code>
              </article>
            </div>
            <p v-else class="sync-empty">{{ t('sync.never') }}</p>
          </div>

          <footer class="sync-footer">
            <button type="button" class="btn" @click="close">
              {{ t('common.close') }}
            </button>
          </footer>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.sync-overlay {
  position: fixed;
  inset: 0;
  z-index: 1200;
  display: grid;
  place-items: center;
  padding: 20px;
  background: rgba(5, 10, 16, 0.48);
  backdrop-filter: blur(8px);
}

.sync-modal {
  display: flex;
  width: min(100%, 720px);
  max-height: min(88vh, 780px);
  flex-direction: column;
  overflow: hidden;
  box-shadow: var(--shadow-md);
}

.sync-header {
  display: flex;
  align-items: flex-start;
  gap: 13px;
  padding: 22px 22px 16px;
}

.sync-header h2 {
  font-size: 1.2rem;
  font-weight: 700;
}

.sync-header p {
  margin-top: 3px;
  color: var(--text-muted);
  font-size: 0.8rem;
}

.sync-header .icon-btn {
  margin-left: auto;
  flex: 0 0 auto;
}

.sync-icon {
  display: inline-flex;
  width: 42px;
  height: 42px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border-radius: 13px;
  background: var(--accent-soft);
  color: var(--accent);
}

.sync-notice,
.sync-inline-error {
  margin: 0 22px 12px;
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  font-size: 0.82rem;
}

.sync-notice {
  border: 1px solid var(--border);
  background: var(--surface-2);
  color: var(--text-muted);
}

.sync-inline-error {
  border: 1px solid rgba(220, 38, 38, 0.25);
  background: rgba(220, 38, 38, 0.08);
  color: var(--red);
}

.sync-error {
  display: flex;
  gap: 10px;
  margin: 0 22px 12px;
  padding: 11px 12px;
  border: 1px solid rgba(220, 38, 38, 0.25);
  border-radius: var(--radius-sm);
  background: rgba(220, 38, 38, 0.08);
  color: var(--red);
  font-size: 0.82rem;
}

.sync-error p {
  margin-top: 2px;
  color: var(--text-muted);
}

.sync-error code,
.sync-error-code {
  display: inline-block;
  margin-top: 3px;
  color: var(--text-faint);
  font-size: 0.72rem;
}

.sync-settings-link {
  display: inline-block;
  margin-top: 6px;
  margin-left: 6px;
  color: var(--accent-strong);
  font-size: 0.78rem;
  font-weight: 600;
  text-decoration: underline;
}

.sync-success {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0 22px 12px;
  padding: 11px 12px;
  border: 1px solid rgba(22, 163, 74, 0.25);
  border-radius: var(--radius-sm);
  background: rgba(22, 163, 74, 0.08);
  color: var(--green);
  font-size: 0.84rem;
}

.sync-success p {
  flex: 1;
  color: var(--text-muted);
}

.sync-success .btn {
  flex: 0 0 auto;
}

.sync-controls {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 18px;
  margin: 0 22px 14px;
  padding: 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-2);
}

.sync-control-text {
  flex: 1;
  min-width: 0;
}

.sync-control-heading {
  margin-bottom: 8px;
  color: var(--text);
  font-size: 0.8rem;
  font-weight: 650;
}

.sync-mode-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.sync-mode-option {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 8px 10px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  cursor: pointer;
}

.sync-mode-option.is-active {
  border-color: var(--border);
  background: var(--surface-1);
}

.sync-mode-option input {
  margin-top: 2px;
  flex: 0 0 auto;
}

.sync-mode-copy {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.sync-mode-copy strong {
  font-size: 0.82rem;
  font-weight: 650;
}

.sync-mode-copy small,
.sync-checkbox small {
  color: var(--text-faint);
  font-size: 0.72rem;
  line-height: 1.45;
}

.sync-checkbox {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  margin-top: 8px;
  color: var(--text);
  font-size: 0.8rem;
}

.sync-checkbox input {
  margin-top: 2px;
}

.sync-full {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 2px 7px;
  padding: 8px 10px;
}

.sync-full input {
  grid-row: 1 / span 2;
  margin-top: 2px;
}

.sync-full small {
  grid-column: 2;
}

.sync-range {
  margin-top: 10px;
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-1);
}

.sync-range-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 8px;
}

.sync-field {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 4px;
  color: var(--text-muted);
  font-size: 0.74rem;
}

.sync-field input {
  width: 100%;
  height: 34px;
  padding: 0 9px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-1);
  color: var(--text);
  font: inherit;
}

.sync-field-month input {
  min-width: 150px;
}

.sync-range-btn {
  height: 34px;
  padding: 0 10px;
  font-size: 0.75rem;
}

.sync-range-dates {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  margin-top: 10px;
}

.sync-range-dates .sync-field {
  flex: 1;
}

.sync-range-arrow {
  padding-bottom: 9px;
  color: var(--text-faint);
}

.sync-range-note {
  margin-top: 8px;
  color: var(--text-muted);
  font-size: 0.72rem;
  line-height: 1.45;
}

.sync-range-note.is-error {
  color: var(--red);
}

.sync-start {
  flex: 0 0 auto;
}

.spinning {
  animation: spin 0.9s linear infinite;
}

.sync-list {
  flex: 1;
  overflow-y: auto;
  padding: 0 22px;
}

.sync-items {
  display: flex;
  flex-direction: column;
}

.sync-item {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 8px 18px;
  padding: 13px 0;
  border-bottom: 1px solid var(--border);
}

.sync-item:first-child {
  border-top: 1px solid var(--border);
}

.sync-item-main {
  min-width: 0;
}

.sync-item-title {
  display: flex;
  align-items: center;
  gap: 9px;
}

.sync-item-title strong {
  font-size: 0.9rem;
  font-weight: 650;
}

.sync-badge {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.68rem;
  font-weight: 650;
}

.status-ok {
  background: rgba(22, 163, 74, 0.12);
  color: var(--green);
}

.status-partial {
  background: rgba(217, 119, 6, 0.14);
  color: #b45309;
}

:root[data-theme='dark'] .status-partial {
  color: #fbbf24;
}

.status-error {
  background: rgba(220, 38, 38, 0.12);
  color: var(--red);
}

.status-running {
  background: rgba(37, 99, 235, 0.12);
  color: var(--blue);
}

.status-cancelled,
.status-never,
.status-unknown {
  background: var(--surface-3);
  color: var(--text-muted);
}

.sync-item-meta {
  margin-top: 4px;
  color: var(--text-faint);
  font-size: 0.74rem;
}

.sync-counts {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 4px 12px;
  color: var(--text-muted);
  font-size: 0.72rem;
}

.sync-error-code {
  grid-column: 1 / -1;
  justify-self: end;
}

.sync-loading,
.sync-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 9px;
  padding: 30px 0;
  color: var(--text-muted);
  font-size: 0.84rem;
}

.sync-footer {
  display: flex;
  justify-content: flex-end;
  padding: 16px 22px 22px;
}

.modal-enter-active,
.modal-leave-active {
  transition: opacity 180ms ease;
}

.modal-enter-active .sync-modal,
.modal-leave-active .sync-modal {
  transition: transform 180ms ease;
}

.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}

.modal-enter-from .sync-modal,
.modal-leave-to .sync-modal {
  transform: translateY(10px) scale(0.98);
}

@media (max-width: 620px) {
  .sync-header {
    padding-inline: 16px;
  }

  .sync-notice,
  .sync-inline-error,
  .sync-error,
  .sync-success,
  .sync-controls {
    margin-inline: 16px;
  }

  .sync-list {
    padding-inline: 16px;
  }

  .sync-modal {
    max-height: 92vh;
  }

  .sync-controls {
    align-items: stretch;
    flex-direction: column;
  }

  .sync-range-dates {
    align-items: stretch;
    flex-direction: column;
  }

  .sync-range-arrow {
    display: none;
  }

  .sync-start {
    width: 100%;
  }

  .sync-item {
    grid-template-columns: 1fr;
  }

  .sync-counts {
    justify-content: flex-start;
  }

  .sync-footer {
    padding-inline: 16px;
  }
}
</style>
