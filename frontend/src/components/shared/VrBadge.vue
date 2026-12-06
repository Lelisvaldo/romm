<script setup lang="ts">
// VrBadge: marks a game playable in VR. A VR-only game gets the solid
// variant with its own label, so it reads apart from one where VR is optional.
import { computed } from "vue";
import storeHeartbeat from "@/stores/heartbeat";
import type { VrLevel } from "@/utils/storefront";

defineOptions({ inheritAttrs: true });

const props = defineProps<{ level: VrLevel }>();

const heartbeat = storeHeartbeat();
const label = computed(() =>
  props.level === "only"
    ? heartbeat.value.STOREFRONTS.VR_ONLY_TAG
    : heartbeat.value.STOREFRONTS.VR_TAG,
);
</script>

<template>
  <span class="r-vr-badge" :class="`r-vr-badge--${level}`">
    {{ label }}
  </span>
</template>

<style scoped>
.r-vr-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 7px;
  border: 1px solid var(--r-color-brand-primary-solid);
  border-radius: var(--r-radius-chip);
  background: var(--r-color-overlay-scrim-strong);
  color: var(--r-color-overlay-fg);
  font-size: 10px;
  font-weight: var(--r-font-weight-bold);
  letter-spacing: 0.02em;
  line-height: 1.3;
  white-space: nowrap;
  backdrop-filter: blur(6px);
}

.r-vr-badge--only {
  background: var(--r-color-brand-primary-solid);
  color: var(--r-color-brand-on-primary);
}
</style>
