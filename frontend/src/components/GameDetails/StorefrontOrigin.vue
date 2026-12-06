<script setup lang="ts">
// StorefrontOrigin: the header line saying where a store game comes from,
// how long the user played it there and when, plus its VR badge. A game the
// user owns in several stores gets a picker; the chosen copy drives this
// line and the "Open in" button.
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import StorefrontBadge from "@/components/shared/StorefrontBadge.vue";
import VrBadge from "@/components/shared/VrBadge.vue";
import { useStoreCopyChoice } from "@/composables/useStoreCopyChoice";
import { RIcon } from "@/lib";
import storeHeartbeat from "@/stores/heartbeat";
import type { DetailedRom } from "@/stores/roms";
import {
  activeStorefront,
  formatPlaytime,
  romVrLevel,
} from "@/utils/storefront";

const props = defineProps<{ rom: DetailedRom }>();

const { t } = useI18n();
const heartbeat = storeHeartbeat();
const { chosen, choose } = useStoreCopyChoice(() => props.rom.id);

const storefront = computed(() => activeStorefront(props.rom, chosen.value));
const copy = computed(
  () =>
    props.rom.storefront_copies.find(
      (c) => c.storefront === storefront.value,
    ) ??
    props.rom.storefront_copies[0] ??
    null,
);
const hasChoice = computed(() => props.rom.storefront_copies.length > 1);
const vrLevel = computed(() =>
  romVrLevel(props.rom.tags, heartbeat.value.STOREFRONTS),
);
const playtime = computed(() =>
  copy.value ? formatPlaytime(copy.value.playtime_minutes) : null,
);
const lastPlayed = computed(() =>
  copy.value?.last_played_at
    ? new Date(copy.value.last_played_at).toLocaleDateString()
    : null,
);
</script>

<template>
  <div v-if="storefront || vrLevel" class="r-store-origin">
    <template v-if="storefront">
      <span class="r-store-origin__label">{{ t("rom.store-origin") }}:</span>
      <div
        v-if="hasChoice"
        class="r-store-origin__picker"
        role="radiogroup"
        :aria-label="t('rom.store-choose-copy')"
      >
        <button
          v-for="c in rom.storefront_copies"
          :key="c.storefront"
          type="button"
          role="radio"
          class="r-store-origin__option"
          :class="{
            'r-store-origin__option--active': c.storefront === storefront,
          }"
          :aria-checked="c.storefront === storefront"
          @click="choose(c.storefront)"
        >
          <StorefrontBadge :storefront="c.storefront" />
        </button>
        <span class="r-store-origin__count">
          <RIcon icon="mdi-rhombus-outline" size="12" />
          {{
            t("rom.store-copies", rom.storefront_copies.length, {
              named: { n: rom.storefront_copies.length },
            })
          }}
        </span>
      </div>
      <StorefrontBadge v-else :storefront="storefront" />
    </template>
    <template v-if="copy">
      <span class="r-store-origin__sep">·</span>
      <span>
        {{
          playtime
            ? t("rom.store-played", { time: playtime })
            : t("rom.store-never-played")
        }}
      </span>
      <template v-if="lastPlayed">
        <span class="r-store-origin__sep">·</span>
        <span>{{ t("rom.store-last-played", { date: lastPlayed }) }}</span>
      </template>
    </template>
    <VrBadge v-if="vrLevel" :level="vrLevel" class="r-store-origin__vr" />
  </div>
</template>

<style scoped>
.r-store-origin {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: var(--r-font-size-sm);
  color: var(--r-color-fg-secondary);
}

.r-store-origin__label {
  color: var(--r-color-fg-muted);
}

.r-store-origin__sep {
  color: var(--r-color-fg-faint);
}

.r-store-origin__vr {
  margin-left: 4px;
}

.r-store-origin__picker {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.r-store-origin__option {
  display: inline-flex;
  padding: 2px;
  border: 1px solid transparent;
  border-radius: var(--r-radius-chip);
  background: none;
  cursor: pointer;
  opacity: 0.55;
  transition:
    opacity 0.12s ease,
    border-color 0.12s ease;
}

.r-store-origin__option:hover,
.r-store-origin__option--active {
  opacity: 1;
}

.r-store-origin__option--active {
  border-color: var(--r-color-border-strong);
}

.r-store-origin__option:focus-visible {
  outline: 2px solid var(--r-color-brand-primary);
  outline-offset: 1px;
}

.r-store-origin__count {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-left: 2px;
  color: var(--r-color-fg-muted);
}
</style>
