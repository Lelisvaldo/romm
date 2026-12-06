<script setup lang="ts">
// CardStorePlaytime: how long the user played a store game, over the cover's
// bottom-left corner, where store games never carry region flags.
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { SimpleRom } from "@/stores/roms";
import { formatPlaytime, romStoreSummary } from "@/utils/storefront";

const props = defineProps<{ rom: SimpleRom }>();

const { t } = useI18n();
const label = computed(() => {
  const summary = romStoreSummary(props.rom);
  if (!summary.owned) return null;
  const time = formatPlaytime(summary.playtimeMinutes);
  return time ? t("rom.store-played", { time }) : t("rom.store-never-played");
});
</script>

<template>
  <div v-if="label" class="card-store-playtime">{{ label }}</div>
</template>

<style scoped>
.card-store-playtime {
  position: absolute;
  bottom: 7px;
  left: 7px;
  z-index: 2;
  max-width: calc(100% - 14px);
  padding: 2px 7px;
  overflow: hidden;
  font-size: 10.5px;
  font-weight: var(--r-font-weight-semibold);
  line-height: 1.4;
  color: var(--r-color-fg);
  white-space: nowrap;
  text-overflow: ellipsis;
  background: var(--r-color-overlay-scrim-soft);
  border: 1px solid var(--r-color-overlay-border);
  border-radius: var(--r-radius-pill);
  backdrop-filter: blur(6px);
  pointer-events: none;
  transition: opacity 0.12s ease;
}
</style>
