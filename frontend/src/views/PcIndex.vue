<script setup lang="ts">
// PcIndex: the PC library by store. One animated card per store that owns
// some of the user's games, Steam with its VR games filed behind it, then the
// user's smart collections that slice the PC platform.
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import type { StorefrontShowcaseSchema } from "@/__generated__";
import CollectionTile from "@/components/Collections/CollectionTile.vue";
import StoreShowcaseCard from "@/components/PcStores/StoreShowcaseCard.vue";
import StoreShowcaseStack, {
  type StackCard,
} from "@/components/PcStores/StoreShowcaseStack.vue";
import StorefrontLogo from "@/components/shared/StorefrontLogo.vue";
import IndexShell from "@/components/shared/IndexShell.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import { usePcCollections } from "@/composables/usePcCollections";
import {
  dailyCronTime,
  useStorefrontAccounts,
} from "@/composables/useStorefrontAccounts";
import { useWebpSupport } from "@/composables/useWebpSupport";
import { RDivider, REmptyState, RIcon } from "@/lib";
import { ROUTES } from "@/plugins/router";
import userApi from "@/services/api/user";
import storeAuth from "@/stores/auth";
import storeCollections from "@/stores/collections";
import storeHeartbeat from "@/stores/heartbeat";
import storePlatforms from "@/stores/platforms";
import { collectionCoverList } from "@/utils/collectionCovers";
import {
  VR_SHOWCASE,
  showcaseGalleryQuery,
  storefrontName,
} from "@/utils/storefront";

const { t } = useI18n();
const { toWebp } = useWebpSupport();
const collectionsStore = storeCollections();
const platformsStore = storePlatforms();
const { pcPlatform, pcCollections } = usePcCollections();
const heartbeat = storeHeartbeat();
const { accounts, lastSyncedAt } = useStorefrontAccounts();
const auth = storeAuth();

const showcases = ref<StorefrontShowcaseSchema[]>([]);

async function loadShowcases() {
  const id = auth.user?.id;
  if (id === undefined) return;
  try {
    showcases.value = (await userApi.fetchStorefrontShowcases({ id })).data;
  } catch {
    showcases.value = [];
  }
}

// A page opened straight from its URL mounts before the user is fetched.
watch(() => auth.user?.id, loadShowcases, { immediate: true });

const STAGGER_MS = 600;

function toCard(showcase: StorefrontShowcaseSchema, i: number): StackCard {
  const platform = pcPlatform.value;
  return {
    key: showcase.storefront,
    name: storefrontName(showcase.storefront),
    romCount: showcase.rom_count,
    covers: showcase.covers,
    to: platform
      ? {
          name: ROUTES.PLATFORM,
          params: { platform: platform.id },
          query: showcaseGalleryQuery(
            showcase.storefront,
            heartbeat.value.STOREFRONTS.VR_TAG,
          ),
        }
      : "",
    // VR games are Steam's, so they wear Steam's colour.
    color: `var(--r-color-provider-${showcase.storefront === VR_SHOWCASE ? "steam" : showcase.storefront})`,
    delayMs: i * STAGGER_MS,
  };
}

// Steam's VR games file behind the Steam card when both exist.
const storeCells = computed(() => {
  const cards = showcases.value.map(toCard);
  const vr = cards.find((c) => c.key === VR_SHOWCASE);
  const steam = cards.find((c) => c.key === "steam");
  return cards
    .filter((c) => !(vr && steam && c === vr))
    .map((card) =>
      vr && steam && card === steam
        ? {
            kind: "stack" as const,
            cards: [steam, vr] as [StackCard, StackCard],
          }
        : { kind: "card" as const, card },
    );
});

const lastSyncText = computed(() =>
  lastSyncedAt.value
    ? t("common.pc-last-sync", {
        date: new Date(lastSyncedAt.value).toLocaleString(undefined, {
          dateStyle: "short",
          timeStyle: "short",
        }),
      })
    : null,
);
const scheduleText = computed(() => {
  const stores = heartbeat.value.STOREFRONTS;
  if (!stores.SCHEDULED_SYNC_ENABLED) return null;
  const time = dailyCronTime(stores.SCHEDULED_SYNC_CRON);
  return time
    ? t("common.pc-sync-daily", { time })
    : t("common.pc-sync-cron", { cron: stores.SCHEDULED_SYNC_CRON });
});

onMounted(() => {
  if (platformsStore.allPlatforms.length === 0)
    void platformsStore.fetchPlatforms();
  if (collectionsStore.smartCollections.length === 0)
    void collectionsStore.fetchSmartCollections();
});
</script>

<template>
  <IndexShell>
    <template #header>
      <PageHeader
        :title="t('common.pc')"
        :count="pcPlatform?.rom_count ?? null"
      >
        <span
          v-if="accounts.length && (lastSyncText || scheduleText)"
          class="r-pc-idx__sync"
        >
          <RIcon icon="mdi-sync" size="14" />
          <span v-if="lastSyncText">{{ lastSyncText }}</span>
          <span v-if="lastSyncText && scheduleText" aria-hidden="true">·</span>
          <span v-if="scheduleText">{{ scheduleText }}</span>
        </span>
      </PageHeader>
      <RDivider class="r-pc-idx__divider" />
    </template>

    <REmptyState
      v-if="!pcPlatform"
      icon="mdi-monitor"
      :title="t('common.pc-empty')"
    />
    <div v-else class="r-pc-idx__grid">
      <template
        v-for="cell in storeCells"
        :key="cell.kind === 'stack' ? 'stack' : cell.card.key"
      >
        <StoreShowcaseStack v-if="cell.kind === 'stack'" :cards="cell.cards">
          <template #logo="{ card }">
            <StorefrontLogo storefront="steam" :size="26" />
            <RIcon
              v-if="card.key === VR_SHOWCASE"
              icon="mdi-virtual-reality"
              size="28"
            />
          </template>
          <template #tab-icon="{ card }">
            <RIcon
              v-if="card.key === VR_SHOWCASE"
              icon="mdi-virtual-reality"
              size="12"
            />
            <StorefrontLogo v-else storefront="steam" :size="11" />
          </template>
        </StoreShowcaseStack>
        <StoreShowcaseCard
          v-else
          :name="cell.card.name"
          :rom-count="cell.card.romCount"
          :covers="cell.card.covers"
          :to="cell.card.to"
          :color="cell.card.color"
          :delay-ms="cell.card.delayMs"
        >
          <template #logo>
            <StorefrontLogo :storefront="cell.card.key" :size="26" />
          </template>
        </StoreShowcaseCard>
      </template>
      <CollectionTile
        v-for="(c, i) in pcCollections"
        :id="c.id"
        :key="`pc-${c.id}`"
        class="r-card-fade"
        :style="{ '--card-fade-i': i }"
        :to="`/collection/smart/${c.id}`"
        :name="c.name"
        :rom-count="c.rom_count"
        :covers="collectionCoverList(c, toWebp)"
        kind="smart"
        :is-public="c.is_public ?? false"
        variant="grid"
      />
    </div>
  </IndexShell>
</template>

<style scoped>
.r-pc-idx__sync {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: var(--r-font-size-sm);
  color: var(--r-color-fg-muted);
}

.r-pc-idx__divider {
  margin: 12px 0 20px;
}

.r-pc-idx__grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 22px 18px;
  /* Room for the folder tabs and the raised back card of a stack. */
  padding-top: var(--r-space-6);
}
</style>
