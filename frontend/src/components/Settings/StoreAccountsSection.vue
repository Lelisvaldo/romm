<script setup lang="ts">
// StoreAccountsSection: every store linked to this account in one table,
// with its game count and last sync, plus when libraries sync on their own.
// Linking and syncing stay in each store's own section below.
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import SettingsSection from "@/components/Settings/SettingsSection.vue";
import StorefrontBadge from "@/components/shared/StorefrontBadge.vue";
import {
  dailyCronTime,
  useStorefrontAccounts,
  weeklyCronTime,
} from "@/composables/useStorefrontAccounts";
import storeHeartbeat from "@/stores/heartbeat";

defineOptions({ inheritAttrs: false });

const { t } = useI18n();
const heartbeat = storeHeartbeat();
const { accounts, loaded } = useStorefrontAccounts();

function syncedAt(value: string | null): string {
  return value
    ? new Date(value).toLocaleString(undefined, {
        dateStyle: "short",
        timeStyle: "short",
      })
    : t("settings.stores-never-synced");
}

const schedule = computed(() => {
  const stores = heartbeat.value.STOREFRONTS;
  if (!stores.SCHEDULED_SYNC_ENABLED) return t("settings.stores-sync-manual");
  const time = dailyCronTime(stores.SCHEDULED_SYNC_CRON);
  const steam = time
    ? t("settings.stores-sync-steam-daily", { time })
    : t("settings.stores-sync-steam-cron", {
        cron: stores.SCHEDULED_SYNC_CRON,
      });
  const weekly = weeklyCronTime(stores.SCHEDULED_STORE_SYNC_CRON);
  const others = weekly
    ? t("settings.stores-sync-others-weekly", weekly)
    : t("settings.stores-sync-others-cron", {
        cron: stores.SCHEDULED_STORE_SYNC_CRON,
      });
  return `${steam} ${others}`;
});
</script>

<template>
  <SettingsSection :title="t('settings.stores')" icon="mdi-storefront-outline">
    <p v-if="loaded && !accounts.length" class="r-stores__empty">
      {{ t("settings.stores-empty") }}
    </p>
    <table v-else-if="accounts.length" class="r-stores__table">
      <thead>
        <tr>
          <th>{{ t("settings.stores-col-store") }}</th>
          <th>{{ t("settings.stores-col-account") }}</th>
          <th class="r-stores__num">{{ t("settings.stores-col-games") }}</th>
          <th class="r-stores__num">
            {{ t("settings.stores-col-last-sync") }}
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="account in accounts" :key="account.storefront">
          <td><StorefrontBadge :storefront="account.storefront" /></td>
          <td>{{ account.username || "—" }}</td>
          <td class="r-stores__num">{{ account.owned }}</td>
          <td class="r-stores__num">{{ syncedAt(account.last_synced_at) }}</td>
        </tr>
      </tbody>
    </table>
    <p class="r-stores__schedule">{{ schedule }}</p>
  </SettingsSection>
</template>

<style scoped>
.r-stores__empty,
.r-stores__schedule {
  margin: 0;
  padding: 14px 16px;
  color: var(--r-color-fg-muted);
}

.r-stores__schedule {
  border-top: 1px solid var(--r-color-border);
  font-size: var(--r-font-size-sm);
}

.r-stores__table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--r-font-size-md);
  color: var(--r-color-fg-secondary);
}

.r-stores__table th {
  padding: 10px 16px 6px;
  text-align: left;
  font-size: 10.5px;
  font-weight: var(--r-font-weight-semibold);
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--r-color-fg-muted);
  border-bottom: 1px solid var(--r-color-border);
}

.r-stores__table td {
  padding: 10px 16px;
}

.r-stores__table .r-stores__num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}
</style>
