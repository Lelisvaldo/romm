<script setup lang="ts">
// StorefrontBadge: the store a game comes from, as its logo and name in a
// small pill tinted with the store's brand colour. Compact badges, for tight
// spots like the cover, keep only the logo and name the store on hover.
import { computed } from "vue";
import { RIcon } from "@/lib";
import { storefrontName } from "@/utils/storefront";
import { storefrontLogo } from "@/utils/storefrontLogos";

defineOptions({ inheritAttrs: true });

const props = withDefaults(
  defineProps<{ storefront: string; compact?: boolean }>(),
  { compact: false },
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
    <svg
      v-if="logo?.kind === 'svg'"
      class="r-store-badge__logo"
      viewBox="0 0 24 24"
      aria-hidden="true"
    >
      <path :d="logo.path" />
    </svg>
    <RIcon
      v-else-if="logo"
      :icon="logo.icon"
      size="14"
      class="r-store-badge__logo"
      aria-hidden="true"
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

.r-store-badge--logo-only {
  padding: 2px 5px;
}

.r-store-badge__logo {
  flex-shrink: 0;
}

svg.r-store-badge__logo {
  width: 13px;
  height: 13px;
  fill: currentColor;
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
</style>
