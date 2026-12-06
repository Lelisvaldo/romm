<script setup lang="ts">
// StoreFilterChips: one-tap store filters for a library that holds store
// games. One store at a time, since two would only show games owned on both.
// "Store only" and "On the server" are the two sides of the same filter.
import { storeToRefs } from "pinia";
import { computed, type Ref } from "vue";
import { useI18n } from "vue-i18n";
import StorefrontLogo from "@/components/shared/StorefrontLogo.vue";
import { RIcon } from "@/lib";
import storeGalleryFilter from "@/stores/galleryFilter";
import { storefrontName } from "@/utils/storefront";

const props = defineProps<{ storefronts: readonly string[] }>();

const { t } = useI18n();
const {
  filterOwnedOnSteam,
  filterOwnedOnGog,
  filterOwnedOnEpic,
  filterOwnedOnXbox,
  filterOwnedOnBattlenet,
  filterOwnedOnEa,
  filterOwnedOnUbisoft,
  filterStoreOnly,
  filterStorePlayed,
} = storeToRefs(storeGalleryFilter());

interface Chip {
  id: string;
  label: string;
  filter: Ref<boolean | null>;
  on: boolean;
  store?: string;
  icon?: string;
}

const OWNED_FILTERS: Record<string, Ref<boolean | null>> = {
  steam: filterOwnedOnSteam,
  gog: filterOwnedOnGog,
  epic: filterOwnedOnEpic,
  xbox: filterOwnedOnXbox,
  battlenet: filterOwnedOnBattlenet,
  ea: filterOwnedOnEa,
  ubisoft: filterOwnedOnUbisoft,
};

const chips = computed<Chip[]>(() => [
  ...Object.entries(OWNED_FILTERS)
    .filter(
      ([store, filter]) =>
        props.storefronts.includes(store) || filter.value !== null,
    )
    .map(([store, filter]) => ({
      id: store,
      label: storefrontName(store),
      filter,
      on: true,
      store,
    })),
  {
    id: "store-only",
    label: t("gallery.store-filter-store-only"),
    filter: filterStoreOnly,
    on: true,
    icon: "mdi-cart-outline",
  },
  {
    id: "on-server",
    label: t("gallery.store-filter-on-server"),
    filter: filterStoreOnly,
    on: false,
    icon: "mdi-server",
  },
  {
    id: "played",
    label: t("gallery.store-filter-played"),
    filter: filterStorePlayed,
    on: true,
    icon: "mdi-gamepad-variant-outline",
  },
]);

function toggle(chip: Chip) {
  const turningOn = chip.filter.value !== chip.on;
  if (chip.store && turningOn) {
    for (const filter of Object.values(OWNED_FILTERS)) filter.value = null;
  }
  chip.filter.value = turningOn ? chip.on : null;
}
</script>

<template>
  <div
    class="r-store-chips"
    role="group"
    :aria-label="t('gallery.store-filters')"
  >
    <button
      v-for="chip in chips"
      :key="chip.id"
      type="button"
      class="r-store-chips__chip"
      :class="{ 'r-store-chips__chip--on': chip.filter.value === chip.on }"
      :aria-pressed="chip.filter.value === chip.on"
      @click="toggle(chip)"
    >
      <StorefrontLogo v-if="chip.store" :storefront="chip.store" :size="14" />
      <RIcon
        v-else-if="chip.icon"
        :icon="chip.icon"
        size="14"
        aria-hidden="true"
      />
      {{ chip.label }}
    </button>
  </div>
</template>

<style scoped>
.r-store-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.r-store-chips__chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border: 1px solid var(--r-color-border);
  border-radius: var(--r-radius-pill);
  background: transparent;
  color: var(--r-color-fg-secondary);
  font: inherit;
  font-size: var(--r-font-size-sm);
  white-space: nowrap;
  cursor: pointer;
  transition:
    background-color 0.12s ease,
    border-color 0.12s ease,
    color 0.12s ease;
}

.r-store-chips__chip:hover {
  border-color: var(--r-color-border-strong);
  color: var(--r-color-fg);
}

.r-store-chips__chip--on {
  border-color: var(--r-color-brand-primary);
  background: color-mix(in srgb, var(--r-color-brand-primary) 18%, transparent);
  color: var(--r-color-fg);
}

.r-store-chips__chip:focus-visible {
  outline: 2px solid var(--r-color-brand-primary);
  outline-offset: 2px;
}
</style>
