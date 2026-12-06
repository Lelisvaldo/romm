<script setup lang="ts">
// StorefrontOrigin: the header line saying where a store game comes from,
// how long the user played it there and when, plus its VR badge.
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import StorefrontBadge from "@/components/shared/StorefrontBadge.vue";
import VrBadge from "@/components/shared/VrBadge.vue";
import storeHeartbeat from "@/stores/heartbeat";
import type { DetailedRom } from "@/stores/roms";
import { formatPlaytime, romVrLevel } from "@/utils/storefront";

const props = defineProps<{ rom: DetailedRom }>();

const { t } = useI18n();
const heartbeat = storeHeartbeat();

const copy = computed(() => props.rom.storefront_copies[0] ?? null);
const storefront = computed(
  () => copy.value?.storefront ?? props.rom.storefront ?? null,
);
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
      <StorefrontBadge :storefront="storefront" />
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
</style>
