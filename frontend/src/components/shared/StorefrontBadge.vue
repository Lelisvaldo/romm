<script setup lang="ts">
// StorefrontBadge: the store a game comes from, as a small pill tinted with
// the store's brand colour. Shared by the gallery card and the game page.
import { computed } from "vue";
import { storefrontName } from "@/utils/storefront";

defineOptions({ inheritAttrs: true });

const props = defineProps<{ storefront: string }>();

const name = computed(() => storefrontName(props.storefront));
</script>

<template>
  <span class="r-store-badge" :class="`r-store-badge--${storefront}`">
    {{ name }}
  </span>
</template>

<style scoped>
.r-store-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 7px;
  border: 1px solid var(--r-color-overlay-border);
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

.r-store-badge--steam {
  border-color: var(--r-color-provider-steam);
}

.r-store-badge--gog {
  border-color: var(--r-color-provider-gog);
}

.r-store-badge--epic {
  border-color: var(--r-color-provider-epic);
}

.r-store-badge--xbox {
  border-color: var(--r-color-provider-xbox);
}
</style>
