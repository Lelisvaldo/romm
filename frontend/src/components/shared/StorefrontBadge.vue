<script setup lang="ts">
// StorefrontBadge: the store a game comes from, as its logo and name in a
// small pill tinted with the store's brand colour. Compact badges, for tight
// spots like the cover, keep only the logo and name the store on hover.
import { computed } from "vue";
import StorefrontLogo from "@/components/shared/StorefrontLogo.vue";
import { storefrontName } from "@/utils/storefront";
import { storefrontLogo } from "@/utils/storefrontLogos";

defineOptions({ inheritAttrs: true });

const props = withDefaults(
  defineProps<{ storefront: string; compact?: boolean; logoSize?: number }>(),
  { compact: false, logoSize: 18 },
);

const name = computed(() => storefrontName(props.storefront));
const logo = computed(() => storefrontLogo(props.storefront));
const logoOnly = computed(() => props.compact && logo.value !== null);
</script>

<template>
  <span
    class="r-store-badge"
    :class="[
      `r-store-badge--${storefront}`,
      { 'r-store-badge--logo-only': logoOnly },
    ]"
    :title="logoOnly ? name : undefined"
    :role="logoOnly ? 'img' : undefined"
    :aria-label="logoOnly ? name : undefined"
  >
    <StorefrontLogo
      v-if="logo"
      :storefront="storefront"
      :size="logoOnly ? logoSize : 14"
    />
    <span v-if="!logoOnly">{{ name }}</span>
  </span>
</template>

<style scoped>
.r-store-badge {
  display: inline-flex;
  gap: 4px;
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

/* On the cover the logo stands alone; the shadow keeps it readable on light art. */
.r-store-badge--logo-only {
  padding: 0;
  border: none;
  background: none;
  backdrop-filter: none;
  filter: drop-shadow(0 1px 2px color-mix(in srgb, black 80%, transparent));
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

.r-store-badge--battlenet {
  border-color: var(--r-color-provider-battlenet);
}

.r-store-badge--ea {
  border-color: var(--r-color-provider-ea);
}

.r-store-badge--ubisoft {
  border-color: var(--r-color-provider-ubisoft);
}
</style>
