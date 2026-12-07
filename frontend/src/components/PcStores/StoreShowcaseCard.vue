<script setup lang="ts">
// StoreShowcaseCard: one store on the PC page. Its covers take turns in the
// middle, over a blur of themselves; hover lights the logo and an underglow in
// the store's colour and paints the page backdrop with the current cover.
import { useIntervalFn, useTimeoutFn } from "@vueuse/core";
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import type { RouteLocationRaw } from "vue-router";
import { useBackgroundArt } from "@/composables/useBackgroundArt";
import { useReducedMotion } from "@/composables/useReducedMotion";

const ROTATE_MS = 4200;

const props = withDefaults(
  defineProps<{
    name: string;
    romCount: number;
    covers: string[];
    to: RouteLocationRaw;
    /** The store's colour, a CSS colour value. */
    color: string;
    /** Staggers this card's first cover change against its neighbours. */
    delayMs?: number;
    /** Back cards of a stack stay out of the tab order. */
    inert?: boolean;
  }>(),
  { delayMs: 0, inert: false },
);

const emit = defineEmits<{ cover: [url: string | null] }>();

const { t } = useI18n();
const setBgArt = useBackgroundArt();
const { enabled: reducedMotion } = useReducedMotion();

// Two layers per image so a change cross-fades instead of flashing.
const layers = ref<[string | null, string | null]>([
  props.covers[0] ?? null,
  null,
]);
const front = ref<0 | 1>(0);
const index = ref(0);
const hovered = ref(false);
const current = computed(() => layers.value[front.value]);

function advance() {
  if (props.covers.length < 2) return;
  index.value = (index.value + 1) % props.covers.length;
  const back = front.value === 0 ? 1 : 0;
  layers.value[back] = props.covers[index.value] ?? null;
  front.value = back;
}

const rotation = useIntervalFn(advance, ROTATE_MS, { immediate: false });
const start = useTimeoutFn(
  () => rotation.resume(),
  () => props.delayMs,
  {
    immediate: false,
  },
);

watch(
  [reducedMotion, () => props.covers.length],
  ([reduced, count]) => {
    rotation.pause();
    start.stop();
    if (!reduced && count > 1) start.start();
  },
  { immediate: true },
);

watch(
  () => props.covers,
  (covers) => {
    index.value = 0;
    layers.value = [covers[0] ?? null, null];
    front.value = 0;
  },
);

watch(
  current,
  (url) => {
    emit("cover", url);
    if (hovered.value) setBgArt(url);
  },
  { immediate: true },
);

function onEnter() {
  hovered.value = true;
  setBgArt(current.value);
}

function onLeave() {
  hovered.value = false;
  setBgArt(null);
}
</script>

<template>
  <RouterLink
    :to="to"
    class="r-store-card"
    :style="{ '--r-store-card-color': color }"
    :tabindex="inert ? -1 : undefined"
    :aria-hidden="inert ? 'true' : undefined"
    @mouseenter="onEnter"
    @mouseleave="onLeave"
    @focus="onEnter"
    @blur="onLeave"
  >
    <span class="r-store-card__blur" aria-hidden="true">
      <span
        v-for="(url, i) in layers"
        :key="i"
        class="r-store-card__layer"
        :class="{ 'r-store-card__layer--on': front === i }"
        :style="url ? { backgroundImage: `url('${url}')` } : {}"
      />
    </span>
    <span class="r-store-card__shade" aria-hidden="true" />
    <span class="r-store-card__cover" aria-hidden="true">
      <span
        v-for="(url, i) in layers"
        :key="i"
        class="r-store-card__layer"
        :class="{ 'r-store-card__layer--on': front === i }"
        :style="url ? { backgroundImage: `url('${url}')` } : {}"
      />
    </span>
    <span class="r-store-card__info">
      <span class="r-store-card__logos"><slot name="logo" /></span>
      <span class="r-store-card__name">{{ name }}</span>
      <span class="r-store-card__count">
        {{ t("collection.games-count", romCount, { named: { n: romCount } }) }}
      </span>
    </span>
  </RouterLink>
</template>

<style scoped>
.r-store-card {
  position: relative;
  display: block;
  aspect-ratio: 2 / 3;
  overflow: hidden;
  border-radius: var(--r-store-card-radius, var(--r-radius-card));
  background: var(--r-color-cover-placeholder);
  color: var(--r-color-fg);
  text-decoration: none;
  box-shadow: 0 4px 14px color-mix(in srgb, black 50%, transparent);
  transition: box-shadow var(--r-motion-med) ease;
}

.r-store-card:hover,
.r-store-card:focus-visible {
  box-shadow: 0 22px 34px -12px var(--r-store-card-color);
}

.r-store-card__blur,
.r-store-card__shade {
  position: absolute;
  inset: 0;
}

.r-store-card__blur .r-store-card__layer {
  filter: blur(14px) saturate(1.3);
  transform: scale(1.25);
}

.r-store-card__shade {
  background: linear-gradient(
    180deg,
    transparent 0,
    color-mix(in srgb, var(--r-color-bg) 80%, transparent) 55%,
    var(--r-color-bg) 100%
  );
}

.r-store-card__cover {
  position: absolute;
  top: 9%;
  left: 50%;
  width: 56%;
  aspect-ratio: 2 / 3;
  overflow: hidden;
  border-radius: var(--r-radius-art);
  transform: translateX(-50%);
  box-shadow: 0 10px 24px color-mix(in srgb, black 70%, transparent);
}

.r-store-card__layer {
  position: absolute;
  inset: 0;
  background-position: center;
  background-size: cover;
  opacity: 0;
  transition: opacity 1.2s ease;
}

.r-store-card__layer--on {
  opacity: 1;
}

.r-store-card__info {
  position: absolute;
  right: 0;
  bottom: 10px;
  left: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  padding: 0 var(--r-space-2);
  text-align: center;
}

.r-store-card__logos {
  display: flex;
  gap: 6px;
  align-items: center;
  color: var(--r-color-fg);
  filter: drop-shadow(0 1px 4px color-mix(in srgb, black 80%, transparent));
  transition: color var(--r-motion-med) ease;
}

.r-store-card:hover .r-store-card__logos,
.r-store-card:focus-visible .r-store-card__logos {
  color: var(--r-store-card-color);
}

.r-store-card__logos :deep(svg) {
  fill: currentColor;
}

.r-store-card__name {
  margin-top: 4px;
  font-weight: var(--r-font-weight-bold);
}

.r-store-card__count {
  color: var(--r-color-fg-secondary);
  font-size: var(--r-font-size-xs);
}
</style>
