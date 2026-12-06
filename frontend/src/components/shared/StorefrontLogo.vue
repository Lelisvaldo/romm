<script setup lang="ts">
// StorefrontLogo: a store's logo, its MDI mark or the one-colour path drawn
// for stores MDI lacks, falling back to a generic store icon.
import { computed } from "vue";
import { RIcon } from "@/lib";
import { storefrontLogo } from "@/utils/storefrontLogos";

const props = withDefaults(
  defineProps<{ storefront: string; size?: number }>(),
  { size: 14 },
);

const logo = computed(() => storefrontLogo(props.storefront));
</script>

<template>
  <svg
    v-if="logo?.kind === 'svg'"
    class="r-storefront-logo"
    viewBox="0 0 24 24"
    :width="size - 1"
    :height="size - 1"
    aria-hidden="true"
  >
    <path :d="logo.path" />
  </svg>
  <RIcon
    v-else
    :icon="logo?.icon ?? 'mdi-storefront-outline'"
    :size="String(size)"
    class="r-storefront-logo"
    aria-hidden="true"
  />
</template>

<style scoped>
.r-storefront-logo {
  flex-shrink: 0;
}

svg.r-storefront-logo {
  fill: currentColor;
}
</style>
