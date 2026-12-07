<script setup lang="ts">
// StoreShowcaseStack: two showcase cards filed like folder dividers, the back
// one raised behind the front. Each has a small tab cut from its own art; the
// back tab brings that card forward.
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import type { RouteLocationRaw } from "vue-router";
import StoreShowcaseCard from "@/components/PcStores/StoreShowcaseCard.vue";

export interface StackCard {
  key: string;
  name: string;
  romCount: number;
  covers: string[];
  to: RouteLocationRaw;
  color: string;
  delayMs: number;
}

const props = defineProps<{ cards: [StackCard, StackCard] }>();

defineSlots<{
  logo(props: { card: StackCard }): unknown;
  "tab-icon"(props: { card: StackCard }): unknown;
}>();

const { t } = useI18n();

const frontKey = ref(props.cards[0].key);
const tabArt = ref<Record<string, string | null>>({});
</script>

<template>
  <div class="r-store-stack">
    <div
      v-for="(card, i) in cards"
      :key="card.key"
      class="r-store-stack__item"
      :class="[
        i === 0 ? 'r-store-stack__item--left' : 'r-store-stack__item--right',
        { 'r-store-stack__item--front': frontKey === card.key },
      ]"
    >
      <button
        type="button"
        class="r-store-stack__tab"
        :aria-pressed="frontKey === card.key"
        :aria-label="t('common.pc-show-store', { store: card.name })"
        :style="
          tabArt[card.key]
            ? { '--r-store-stack-art': `url('${tabArt[card.key]}')` }
            : {}
        "
        @click="frontKey = card.key"
      >
        <span class="r-store-stack__tab-label">
          <slot name="tab-icon" :card="card" />
          <span class="r-store-stack__tab-name">{{ card.name }}</span>
        </span>
      </button>
      <StoreShowcaseCard
        :name="card.name"
        :rom-count="card.romCount"
        :covers="card.covers"
        :to="card.to"
        :color="card.color"
        :delay-ms="card.delayMs"
        :inert="frontKey !== card.key"
        class="r-store-stack__card"
        @cover="tabArt[card.key] = $event"
      >
        <template #logo><slot name="logo" :card="card" /></template>
      </StoreShowcaseCard>
    </div>
  </div>
</template>

<style scoped>
.r-store-stack {
  --r-store-stack-r: 7px;
  --r-store-stack-th: 16px;
  --r-store-stack-tw: 24px;
  position: relative;
  aspect-ratio: 2 / 3;
}

.r-store-stack__item {
  position: absolute;
  inset: 0;
  z-index: 1;
  filter: brightness(0.55);
  transform: translateY(-10px);
  transition:
    transform 0.5s var(--r-motion-ease-out),
    filter 0.5s ease;
}

.r-store-stack__item--front {
  z-index: 2;
  filter: none;
  transform: none;
}

.r-store-stack__card {
  --r-store-card-radius: var(--r-radius-card);
}

.r-store-stack__item--left .r-store-stack__card {
  border-top-left-radius: 0;
}

.r-store-stack__item--right .r-store-stack__card {
  border-top-right-radius: 0;
}

/* A folder tab: rounded top, concave curve where it meets the card. */
.r-store-stack__tab {
  --r: var(--r-store-stack-r);
  position: absolute;
  top: calc(-1 * var(--r-store-stack-th));
  width: calc(var(--r-store-stack-tw) + var(--r));
  height: calc(var(--r-store-stack-th) + 1px);
  padding: 0;
  overflow: hidden;
  border: 0;
  background: var(--r-color-cover-placeholder);
  color: var(--r-color-fg);
  cursor: pointer;
  transition: width var(--r-motion-med) ease;
}

.r-store-stack__tab::before {
  content: "";
  position: absolute;
  inset: -12px;
  background: var(--r-store-stack-art, none) center / cover;
  filter: blur(8px) saturate(1.3);
}

.r-store-stack__item--left .r-store-stack__tab {
  left: 0;
  mask:
    radial-gradient(
        circle at 100% 0,
        transparent calc(var(--r) - 0.5px),
        black var(--r)
      )
      100% 100% / var(--r) var(--r) no-repeat,
    radial-gradient(
        circle at 0 100%,
        black calc(var(--r) - 0.5px),
        transparent var(--r)
      )
      calc(100% - var(--r)) 0 / var(--r) var(--r) no-repeat,
    radial-gradient(
        circle at 100% 100%,
        black calc(var(--r) - 0.5px),
        transparent var(--r)
      )
      0 0 / var(--r) var(--r) no-repeat,
    linear-gradient(black, black) var(--r) 0 / calc(100% - 3 * var(--r))
      var(--r) no-repeat,
    linear-gradient(black, black) 0 var(--r) / calc(100% - var(--r)) 100%
      no-repeat;
}

.r-store-stack__item--right .r-store-stack__tab {
  right: 0;
  mask:
    radial-gradient(
        circle at 0 0,
        transparent calc(var(--r) - 0.5px),
        black var(--r)
      )
      0 100% / var(--r) var(--r) no-repeat,
    radial-gradient(
        circle at 100% 100%,
        black calc(var(--r) - 0.5px),
        transparent var(--r)
      )
      var(--r) 0 / var(--r) var(--r) no-repeat,
    radial-gradient(
        circle at 0 100%,
        black calc(var(--r) - 0.5px),
        transparent var(--r)
      )
      100% 0 / var(--r) var(--r) no-repeat,
    linear-gradient(black, black) calc(2 * var(--r)) 0 /
      calc(100% - 3 * var(--r)) var(--r) no-repeat,
    linear-gradient(black, black) var(--r) var(--r) / calc(100% - var(--r)) 100%
      no-repeat;
}

.r-store-stack__tab:hover,
.r-store-stack__tab:focus-visible {
  width: calc(var(--r-store-stack-tw) + var(--r) + 74px);
}

.r-store-stack__tab-label {
  position: relative;
  display: flex;
  align-items: center;
  gap: 5px;
  height: 100%;
  font-size: 10px;
  font-weight: var(--r-font-weight-bold);
  line-height: 1;
  text-shadow: 0 1px 3px black;
  white-space: nowrap;
}

.r-store-stack__item--left .r-store-stack__tab-label {
  padding-left: 6px;
}

.r-store-stack__item--right .r-store-stack__tab-label {
  justify-content: flex-end;
  padding-right: 6px;
}

.r-store-stack__tab-label :deep(svg),
.r-store-stack__tab-label :deep(.r-icon) {
  flex-shrink: 0;
  fill: var(--r-color-provider-steam);
  color: var(--r-color-provider-steam);
  filter: drop-shadow(0 1px 2px black);
}

.r-store-stack__tab-name {
  max-width: 0;
  overflow: hidden;
  opacity: 0;
  transition:
    max-width var(--r-motion-med) ease,
    opacity var(--r-motion-fast) ease;
}

.r-store-stack__tab:hover .r-store-stack__tab-name,
.r-store-stack__tab:focus-visible .r-store-stack__tab-name {
  max-width: 80px;
  opacity: 1;
}
</style>
