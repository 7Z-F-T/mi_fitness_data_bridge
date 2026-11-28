<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowDown, ArrowUp, ArrowUpRight, Layers, Trophy } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import type { Workout } from '../api/types'
import {
  activityMeta,
  normalizeActivityType,
  type ActivityKey,
  type ActivityMeta,
} from '../utils/activity'
import {
  formatDateTime,
  formatDistance,
  formatDurationClock,
  formatNumber,
  formatPace,
  workoutDurationSeconds,
} from '../utils/format'

type LeaderboardMetric = 'pace' | 'duration' | 'calories' | 'distance'

interface RankedWorkout {
  workout: Workout
  value: number
  meta: ActivityMeta
}

interface TypeOption {
  key: 'all' | ActivityKey
  label: string
  count: number
  icon: ActivityMeta['icon'] | typeof Layers
  color: string
  soft: string
}

const props = withDefaults(
  defineProps<{
    workouts: Workout[]
    rangeLabel: string
    limit?: number
  }>(),
  { limit: 10 },
)

const emit = defineEmits<{ open: [workoutId: string] }>()

const { t, locale } = useI18n()

const metrics: LeaderboardMetric[] = ['pace', 'duration', 'calories', 'distance']
const typeOrder: ActivityKey[] = [
  'cycling',
  'running',
  'walking',
  'swimming',
  'strength',
  'other',
]
const metric = ref<LeaderboardMetric>('pace')
const typeFilter = ref<'all' | ActivityKey>('all')
const expanded = ref(false)

const metricLabelKeys: Record<LeaderboardMetric, string> = {
  pace: 'workout.pace',
  duration: 'summary.metric.duration',
  calories: 'summary.metric.calories',
  distance: 'summary.metric.distance',
}

const metricLabel = computed(() => t(metricLabelKeys[metric.value]))

const typeOptions = computed<TypeOption[]>(() => {
  const counts = new Map<ActivityKey, number>()
  for (const workout of props.workouts) {
    const key = normalizeActivityType(workout.activityType)
    counts.set(key, (counts.get(key) ?? 0) + 1)
  }

  return [
    {
      key: 'all',
      label: t('leaderboard.allTypes'),
      count: props.workouts.length,
      icon: Layers,
      color: 'var(--accent)',
      soft: 'var(--accent-soft)',
    },
    ...typeOrder.flatMap((key) => {
      const count = counts.get(key) ?? 0
      if (!count) return []
      const meta = activityMeta(key)
      return [
        {
          key,
          label: t(meta.labelKey),
          count,
          icon: meta.icon,
          color: meta.color,
          soft: meta.soft,
        },
      ]
    }),
  ]
})

const typeLabel = computed(() => {
  if (typeFilter.value === 'all') return null
  return t(activityMeta(typeFilter.value).labelKey)
})

const scopeLabel = computed(() =>
  typeLabel.value ? `${props.rangeLabel} · ${typeLabel.value}` : props.rangeLabel,
)

const scopedWorkouts = computed(() => {
  if (typeFilter.value === 'all') return props.workouts
  return props.workouts.filter(
    (workout) => normalizeActivityType(workout.activityType) === typeFilter.value,
  )
})

/** Return the comparable value for a metric, or null when unavailable. */
function sortValue(workout: Workout, key: LeaderboardMetric): number | null {
  if (key === 'pace') {
    const pace = workout.avgPaceSecPerKm
    return pace != null && pace > 0 ? pace : null
  }
  if (key === 'duration') {
    const seconds = workoutDurationSeconds(workout)
    return seconds > 0 ? seconds : null
  }
  if (key === 'calories') {
    const calories = workout.caloriesKcal
    return calories != null && calories > 0 ? calories : null
  }
  const distance = workout.distanceM
  return distance != null && distance > 0 ? distance : null
}

const entries = computed<RankedWorkout[]>(() => {
  const key = metric.value
  // Pace is the only metric where lower is better.
  const direction = key === 'pace' ? 1 : -1
  return scopedWorkouts.value
    .flatMap((workout) => {
      const value = sortValue(workout, key)
      if (value == null) return []
      return [{ workout, value, meta: activityMeta(workout.activityType) }]
    })
    .sort((left, right) => {
      const delta = (left.value - right.value) * direction
      if (delta !== 0) return delta
      return Date.parse(right.workout.startAt) - Date.parse(left.workout.startAt)
    })
})

const visibleEntries = computed(() =>
  expanded.value ? entries.value : entries.value.slice(0, props.limit),
)
const hasMore = computed(() => entries.value.length > props.limit)

watch([metric, typeFilter], () => {
  expanded.value = false
})

watch(typeOptions, (options) => {
  if (
    typeFilter.value !== 'all' &&
    !options.some((option) => option.key === typeFilter.value)
  ) {
    typeFilter.value = 'all'
  }
})

function displayValue(workout: Workout, key: LeaderboardMetric): string {
  if (key === 'pace') {
    return formatPace(workout.avgPaceSecPerKm, locale.value)
  }
  if (key === 'duration') {
    return formatDurationClock(workoutDurationSeconds(workout))
  }
  if (key === 'calories') {
    return workout.caloriesKcal == null
      ? '—'
      : `${formatNumber(workout.caloriesKcal, locale.value)} ${t('units.kcal')}`
  }
  return formatDistance(workout.distanceM, locale.value)
}

function open(workout: Workout) {
  emit('open', workout.workoutId)
}
</script>

<template>
  <section class="card leaderboard">
    <div class="card-header">
      <div>
        <h2 class="leaderboard-title">
          <Trophy :size="18" aria-hidden="true" />
          {{ t('leaderboard.title') }}
        </h2>
        <p>{{ scopeLabel }} · {{ t('leaderboard.subtitle', { metric: metricLabel }) }}</p>
      </div>
      <div class="segmented metric-switch" role="tablist" :aria-label="t('leaderboard.title')">
        <button
          v-for="item in metrics"
          :key="item"
          type="button"
          class="segment"
          :class="{ 'is-active': metric === item }"
          role="tab"
          :aria-selected="metric === item"
          @click="metric = item"
        >
          {{ t(metricLabelKeys[item]) }}
        </button>
      </div>
    </div>

    <div class="type-filter" role="group" :aria-label="t('leaderboard.typeFilter')">
      <button
        v-for="option in typeOptions"
        :key="option.key"
        type="button"
        class="type-chip"
        :class="{ 'is-active': typeFilter === option.key }"
        :aria-pressed="typeFilter === option.key"
        @click="typeFilter = option.key"
      >
        <span
          class="type-chip-icon"
          :style="{ color: option.color, background: option.soft }"
          aria-hidden="true"
        >
          <component :is="option.icon" :size="13" />
        </span>
        <span>{{ option.label }}</span>
        <span class="type-chip-count num">{{ option.count }}</span>
      </button>
    </div>

    <div v-if="entries.length" class="leaderboard-scroll">
      <table class="leaderboard-table">
        <caption class="sr-only">
          {{ t('leaderboard.title') }} · {{ scopeLabel }} ·
          {{ t('leaderboard.subtitle', { metric: metricLabel }) }}
        </caption>
        <thead>
          <tr>
            <th scope="col" class="rank-col">{{ t('leaderboard.rank') }}</th>
            <th scope="col">{{ t('leaderboard.workout') }}</th>
            <th
              v-for="item in metrics"
              :key="item"
              scope="col"
              class="metric-col"
              :class="{
                'is-sorted': metric === item,
                'is-mobile-hidden': metric !== item,
              }"
              :aria-sort="metric === item ? (item === 'pace' ? 'ascending' : 'descending') : 'none'"
            >
              <span class="metric-head">
                {{ t(metricLabelKeys[item]) }}
                <component
                  :is="item === 'pace' ? ArrowUp : ArrowDown"
                  v-if="metric === item"
                  :size="12"
                  aria-hidden="true"
                />
              </span>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(entry, index) in visibleEntries" :key="entry.workout.workoutId">
            <td class="rank-col">
              <span class="rank-badge" :class="`rank-${index + 1}`">{{ index + 1 }}</span>
            </td>
            <td>
              <button
                type="button"
                class="workout-cell"
                :aria-label="`${t('common.details')} · ${t(entry.meta.labelKey)}`"
                @click="open(entry.workout)"
              >
                <span
                  class="type-icon"
                  :style="{ color: entry.meta.color, background: entry.meta.soft }"
                  aria-hidden="true"
                >
                  <component :is="entry.meta.icon" :size="17" />
                </span>
                <span class="workout-text">
                  <strong>{{ t(entry.meta.labelKey) }}</strong>
                  <small>{{ formatDateTime(entry.workout.startAt, locale) }}</small>
                </span>
                <ArrowUpRight :size="14" class="open-icon" aria-hidden="true" />
              </button>
            </td>
            <td
              v-for="item in metrics"
              :key="item"
              class="metric-col num"
              :class="{
                'is-sorted': metric === item,
                'is-mobile-hidden': metric !== item,
              }"
            >
              {{ displayValue(entry.workout, item) }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-else class="leaderboard-empty">
      <span class="empty-icon" aria-hidden="true"><Trophy :size="24" /></span>
      <p>{{ t('leaderboard.emptyTitle', { metric: metricLabel }) }}</p>
      <span>{{ t('leaderboard.emptyHint') }}</span>
    </div>

    <p
      v-if="metric === 'pace' && entries.length < scopedWorkouts.length"
      class="leaderboard-note"
    >
      {{ t('leaderboard.paceNote') }}
    </p>

    <div v-if="hasMore" class="leaderboard-footer">
      <button type="button" class="btn btn-ghost" @click="expanded = !expanded">
        {{
          expanded
            ? t('leaderboard.showLess')
            : t('leaderboard.showAll', { count: entries.length })
        }}
      </button>
    </div>
  </section>
</template>

<style scoped>
.leaderboard {
  margin-top: 24px;
  padding: 20px;
}

.leaderboard-title {
  display: flex;
  align-items: center;
  gap: 8px;
}

.leaderboard-title svg {
  color: var(--accent);
}

.metric-switch {
  flex: 0 0 auto;
}

.type-filter {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0 0 16px;
}

.type-chip {
  display: inline-flex;
  min-height: 30px;
  align-items: center;
  gap: 6px;
  padding: 3px 10px 3px 5px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--surface-2);
  color: var(--text-muted);
  font-size: 0.78rem;
  font-weight: 600;
  transition:
    background 160ms ease,
    border-color 160ms ease,
    color 160ms ease;
}

.type-chip:hover {
  border-color: var(--border-strong);
  color: var(--text);
}

.type-chip.is-active {
  border-color: transparent;
  background: var(--accent-soft);
  color: var(--accent-strong);
}

:root[data-theme='dark'] .type-chip.is-active {
  color: var(--accent);
}

.type-chip-icon {
  display: inline-flex;
  width: 22px;
  height: 22px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
}

.type-chip-count {
  color: var(--text-faint);
  font-size: 0.68rem;
  font-weight: 600;
}

.type-chip.is-active .type-chip-count {
  color: inherit;
  opacity: 0.72;
}

.leaderboard-scroll {
  overflow-x: auto;
  margin: 0 -4px;
  padding: 0 4px;
}

.leaderboard-table {
  width: 100%;
  min-width: 640px;
  border-collapse: collapse;
}

.leaderboard-table th,
.leaderboard-table td {
  padding: 9px 10px;
  text-align: left;
  vertical-align: middle;
  white-space: nowrap;
}

.leaderboard-table thead th {
  border-bottom: 1px solid var(--border);
  color: var(--text-faint);
  font-size: 0.72rem;
  font-weight: 600;
  letter-spacing: 0.02em;
}

.leaderboard-table tbody td {
  border-bottom: 1px solid var(--border);
  font-size: 0.82rem;
}

.leaderboard-table tbody tr:last-child td {
  border-bottom: 0;
}

.leaderboard-table tbody tr:hover {
  background: var(--surface-2);
}

.leaderboard-table .rank-col {
  width: 46px;
  text-align: center;
}

.leaderboard-table .metric-col {
  text-align: right;
}

.leaderboard-table th.is-sorted {
  color: var(--accent);
}

.leaderboard-table td.is-sorted {
  color: var(--text);
  font-weight: 700;
}

.metric-head {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 3px;
}

.rank-badge {
  display: inline-flex;
  width: 26px;
  height: 26px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--surface-3);
  color: var(--text-muted);
  font-size: 0.75rem;
  font-weight: 700;
}

.rank-badge.rank-1 {
  background: rgba(245, 158, 11, 0.18);
  color: #b45309;
}

.rank-badge.rank-2 {
  background: rgba(100, 116, 139, 0.16);
  color: #475569;
}

.rank-badge.rank-3 {
  background: rgba(180, 83, 9, 0.16);
  color: #9a3412;
}

:root[data-theme='dark'] .rank-badge.rank-1 {
  color: #fbbf24;
}

:root[data-theme='dark'] .rank-badge.rank-2 {
  color: #cbd5e1;
}

:root[data-theme='dark'] .rank-badge.rank-3 {
  color: #fb923c;
}

.workout-cell {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 10px;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  text-align: left;
}

.workout-cell:hover .workout-text strong {
  color: var(--accent);
}

.type-icon {
  display: inline-flex;
  width: 32px;
  height: 32px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border-radius: 10px;
}

.workout-text {
  display: flex;
  min-width: 0;
  flex-direction: column;
  line-height: 1.3;
}

.workout-text strong {
  font-size: 0.85rem;
  font-weight: 650;
  transition: color 160ms ease;
}

.workout-text small {
  color: var(--text-muted);
  font-size: 0.72rem;
}

.open-icon {
  margin-left: 2px;
  color: var(--text-faint);
  opacity: 0.45;
  transition: opacity 160ms ease;
}

.workout-cell:hover .open-icon,
.workout-cell:focus-visible .open-icon {
  opacity: 1;
}

.leaderboard-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 34px 16px;
  text-align: center;
}

.leaderboard-empty .empty-icon {
  display: inline-flex;
  width: 48px;
  height: 48px;
  align-items: center;
  justify-content: center;
  margin-bottom: 6px;
  border-radius: 15px;
  background: var(--accent-soft);
  color: var(--accent);
}

.leaderboard-empty p {
  font-size: 0.94rem;
  font-weight: 650;
}

.leaderboard-empty span {
  color: var(--text-muted);
  font-size: 0.8rem;
}

.leaderboard-note {
  margin-top: 10px;
  color: var(--text-faint);
  font-size: 0.72rem;
}

.leaderboard-footer {
  display: flex;
  justify-content: center;
  margin-top: 10px;
  padding-top: 6px;
  border-top: 1px solid var(--border);
}

@media (max-width: 680px) {
  .card-header {
    flex-direction: column;
    align-items: flex-start;
  }

  .metric-switch {
    width: 100%;
  }

  .metric-switch .segment {
    flex: 1;
  }

  /* Keep the sorted column visible without horizontal scrolling. */
  .leaderboard-table {
    min-width: 0;
  }

  .leaderboard-table .is-mobile-hidden {
    display: none;
  }
}
</style>
