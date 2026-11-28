<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import {
  AlertTriangle,
  Database,
  RefreshCw,
  Settings,
  UserRound,
} from '@lucide/vue'
import { useDatabaseStore } from '../stores/database'

const { t } = useI18n()
const route = useRoute()
const store = useDatabaseStore()

const icons = {
  setup: Database,
  invalid: AlertTriangle,
  account: UserRound,
  empty: RefreshCw,
}

const bannerIcon = computed(() => icons[store.onboardingMode ?? 'setup'])

const title = computed(() => {
  switch (store.onboardingMode) {
    case 'setup':
      return t('onboarding.setupTitle')
    case 'invalid':
      return t('onboarding.invalidTitle')
    case 'account':
      return t('onboarding.accountTitle')
    case 'empty':
      return t('onboarding.emptyTitle')
    default:
      return ''
  }
})

const description = computed(() => {
  switch (store.onboardingMode) {
    case 'setup':
      return t('onboarding.setupDescription')
    case 'invalid':
      return t('onboarding.invalidDescription')
    case 'account':
      return t('onboarding.accountDescription')
    case 'empty':
      return t('onboarding.emptyDescription')
    default:
      return ''
  }
})

onMounted(() => {
  void store.refresh()
})

async function initialize() {
  const ok = await store.initialize()
  if (ok) {
    // Let every view refetch now that the cache exists.
    window.location.reload()
  }
}
</script>

<template>
  <div
    v-if="store.onboardingMode || (store.error && !store.database)"
    class="container onboarding-wrap"
  >
    <section
      class="onboarding-banner"
      :class="`mode-${store.onboardingMode ?? 'invalid'}`"
      role="status"
    >
      <div class="onboarding-copy">
        <span class="onboarding-icon">
          <AlertTriangle v-if="store.onboardingMode === null" :size="20" />
          <component :is="bannerIcon" v-else :size="20" />
        </span>
        <div>
          <strong>
            {{
              store.onboardingMode
                ? title
                : t('onboarding.statusErrorTitle')
            }}
          </strong>
          <p>
            {{
              store.onboardingMode
                ? description
                : store.error
            }}
          </p>
          <p v-if="store.database?.path" class="onboarding-path">
            <code>{{ store.database.path }}</code>
          </p>
        </div>
      </div>

      <div class="onboarding-actions">
        <button
          v-if="store.onboardingMode === 'setup'"
          type="button"
          class="primary-button"
          :disabled="store.busy"
          @click="initialize"
        >
          <Database :size="15" />
          {{
            store.busy
              ? t('onboarding.initializing')
              : t('onboarding.initialize')
          }}
        </button>
        <RouterLink
          v-if="
            store.onboardingMode &&
            store.onboardingMode !== 'empty' &&
            route.name !== 'settings'
          "
          to="/settings"
          class="btn"
        >
          <Settings :size="15" />
          {{ t('onboarding.openSettings') }}
        </RouterLink>
        <span v-else-if="store.onboardingMode === 'empty'" class="onboarding-hint">
          {{ t('onboarding.syncHint') }}
        </span>
        <button
          v-if="store.onboardingMode === null"
          type="button"
          class="btn"
          @click="store.refresh()"
        >
          <RefreshCw :size="15" />
          {{ t('common.retry') }}
        </button>
      </div>
    </section>
    <p
      v-if="store.error && store.database"
      class="onboarding-error"
    >
      {{ store.error }}
    </p>
  </div>
</template>

<style scoped>
.onboarding-wrap {
  margin-top: 18px;
}

.onboarding-banner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 16px 18px;
  border: 1px solid color-mix(in srgb, var(--accent) 38%, var(--border));
  border-radius: 14px;
  background:
    linear-gradient(
      120deg,
      color-mix(in srgb, var(--accent) 10%, var(--surface)),
      var(--surface)
    );
  box-shadow: 0 8px 22px rgba(15, 23, 42, 0.08);
}

.onboarding-banner.mode-invalid {
  border-color: color-mix(in srgb, #e11d48 45%, var(--border));
  background:
    linear-gradient(
      120deg,
      color-mix(in srgb, #e11d48 8%, var(--surface)),
      var(--surface)
    );
}

.onboarding-copy {
  display: flex;
  min-width: min(100%, 320px);
  flex: 1 1 420px;
  align-items: flex-start;
  gap: 12px;
}

.onboarding-icon {
  display: inline-flex;
  width: 40px;
  height: 40px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border-radius: 12px;
  background: color-mix(in srgb, var(--accent) 18%, var(--surface));
  color: var(--accent);
}

.mode-invalid .onboarding-icon {
  background: color-mix(in srgb, #e11d48 16%, var(--surface));
  color: #e11d48;
}

.onboarding-copy strong {
  display: block;
  margin-bottom: 2px;
  font-size: 0.95rem;
}

.onboarding-copy p {
  margin: 0;
  color: var(--text-muted);
  font-size: 0.84rem;
  line-height: 1.55;
}

.onboarding-path {
  margin-top: 4px !important;
  overflow-wrap: anywhere;
}

.onboarding-path code {
  color: var(--text-faint);
  font-size: 0.75rem;
}

.onboarding-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.onboarding-hint {
  max-width: 280px;
  color: var(--text-faint);
  font-size: 0.78rem;
}

.onboarding-error {
  margin: 8px 2px 0;
  color: #e11d48;
  font-size: 0.8rem;
}
</style>
