<script setup lang="ts">
// CardStoreBadges: the store a game comes from and its VR support, as logos
// over the cover. Purely informational: pointer events pass through to the
// card, and the badges fade under the hover overlay like CardFlags.
import { computed } from "vue";
import StorefrontBadge from "@/components/shared/StorefrontBadge.vue";
import { RIcon } from "@/lib";
import storeHeartbeat from "@/stores/heartbeat";
import type { SimpleRom } from "@/stores/roms";
import {
  COVER_MARK_SIZE,
  romStoreSummary,
  romVrLevel,
} from "@/utils/storefront";

const props = defineProps<{ rom: SimpleRom }>();

const heartbeat = storeHeartbeat();
const storefronts = computed(() => romStoreSummary(props.rom).storefronts);
const vrLevel = computed(() =>
  romVrLevel(props.rom.tags, heartbeat.value.STOREFRONTS),
);
const vrLabel = computed(() =>
  vrLevel.value === "only"
    ? heartbeat.value.STOREFRONTS.VR_ONLY_TAG
    : heartbeat.value.STOREFRONTS.VR_TAG,
);
</script>

<template>
  <div v-if="storefronts.length || vrLevel" class="card-store-badges">
    <StorefrontBadge
      v-for="store in storefronts"
      :key="store"
      :storefront="store"
      compact
      :logo-size="COVER_MARK_SIZE"
    />
    <RIcon
      v-if="vrLevel"
      icon="mdi-virtual-reality"
      :size="COVER_MARK_SIZE"
      class="card-store-badges__vr"
      :class="`card-store-badges__vr--${vrLevel}`"
      role="img"
      :aria-label="vrLabel"
    />
  </div>
</template>

<style scoped>
.card-store-badges {
  position: absolute;
  top: 7px;
  left: 7px;
  z-index: 2;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 3px;
  max-width: calc(100% - 44px);
  pointer-events: none;
  transition: opacity 0.12s ease;
}

.card-store-badges__vr {
  color: white;
  opacity: 0.8;
  filter: drop-shadow(0 1px 2px color-mix(in srgb, black 80%, transparent));
}

.card-store-badges__vr--only {
  color: var(--r-color-brand-primary);
  opacity: 1;
}
</style>
