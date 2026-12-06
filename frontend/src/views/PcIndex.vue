<script setup lang="ts">
// PcIndex: the PC library in one place. Every PC game (store copies and
// files alike), followed by the user's smart collections that slice it,
// such as "Games" and "VR", each with its count.
import { computed, onMounted } from "vue";
import { useI18n } from "vue-i18n";
import CollectionTile from "@/components/Collections/CollectionTile.vue";
import PlatformTile from "@/components/Platforms/PlatformTile.vue";
import IndexShell from "@/components/shared/IndexShell.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import { usePcCollections } from "@/composables/usePcCollections";
import {
  dailyCronTime,
  useStorefrontAccounts,
} from "@/composables/useStorefrontAccounts";
import { useWebpSupport } from "@/composables/useWebpSupport";
import { RDivider, REmptyState, RIcon } from "@/lib";
import storeCollections from "@/stores/collections";
import storeHeartbeat from "@/stores/heartbeat";
import storePlatforms from "@/stores/platforms";
import { collectionCoverList } from "@/utils/collectionCovers";

const { t } = useI18n();
const { toWebp } = useWebpSupport();
const collectionsStore = storeCollections();
const platformsStore = storePlatforms();
const { pcPlatform, pcCollections } = usePcCollections();
const heartbeat = storeHeartbeat();
const { accounts, lastSyncedAt } = useStorefrontAccounts();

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
      <PlatformTile
        :id="pcPlatform.id"
        :slug="pcPlatform.slug"
        :fs-slug="pcPlatform.fs_slug"
        :display-name="t('common.pc-all-games')"
        :rom-count="pcPlatform.rom_count"
        variant="grid"
      />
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
  gap: 20px 16px;
}
</style>
