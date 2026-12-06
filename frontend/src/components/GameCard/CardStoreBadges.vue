<script setup lang="ts">
// CardStoreBadges: the store a game comes from and its VR support, over the
// cover's top-left corner. Purely informational: pointer events pass through
// to the card, and the badges fade under the hover overlay like CardFlags.
import { computed } from "vue";
import StorefrontBadge from "@/components/shared/StorefrontBadge.vue";
import VrBadge from "@/components/shared/VrBadge.vue";
import storeHeartbeat from "@/stores/heartbeat";
import type { SimpleRom } from "@/stores/roms";
import { romStoreSummary, romVrLevel } from "@/utils/storefront";

const props = defineProps<{ rom: SimpleRom }>();

const heartbeat = storeHeartbeat();
const storefronts = computed(() => romStoreSummary(props.rom).storefronts);
const vrLevel = computed(() =>
  romVrLevel(props.rom.tags, heartbeat.value.STOREFRONTS),
);
</script>

<template>
  <div v-if="storefronts.length || vrLevel" class="card-store-badges">
    <StorefrontBadge
      v-for="store in storefronts"
      :key="store"
      :storefront="store"
      compact
    />
    <VrBadge v-if="vrLevel" :level="vrLevel" />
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
  gap: 4px;
  max-width: calc(100% - 44px);
  pointer-events: none;
  transition: opacity 0.12s ease;
}
</style>
