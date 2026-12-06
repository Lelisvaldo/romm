<script setup lang="ts">
// StorefrontCopies: "Where you have this game", one row per store copy the
// user owns, with its playtime and a link that opens it in the store's app.
import { useI18n } from "vue-i18n";
import StorefrontBadge from "@/components/shared/StorefrontBadge.vue";
import { RIcon } from "@/lib";
import type { DetailedRom } from "@/stores/roms";
import { formatPlaytime } from "@/utils/storefront";

defineProps<{ rom: DetailedRom }>();

const { t } = useI18n();

function lastPlayed(value: string | null): string {
  return value ? new Date(value).toLocaleDateString() : "—";
}
</script>

<template>
  <section v-if="rom.storefront_copies.length" class="r-store-copies">
    <h4 class="r-store-copies__heading">
      <RIcon icon="mdi-storefront-outline" size="14" />
      {{ t("rom.store-where-you-own") }}
    </h4>
    <table class="r-store-copies__table">
      <thead>
        <tr>
          <th>{{ t("rom.store-col-origin") }}</th>
          <th>{{ t("rom.store-col-status") }}</th>
          <th>{{ t("rom.store-col-time") }}</th>
          <th>{{ t("rom.store-col-last-played") }}</th>
          <th />
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="copy in rom.storefront_copies"
          :key="`${copy.storefront}-${copy.app_id}`"
        >
          <td><StorefrontBadge :storefront="copy.storefront" /></td>
          <td>
            {{
              rom.has_file_on_disk
                ? t("rom.store-status-on-server")
                : t("rom.store-status-store-only")
            }}
          </td>
          <td>{{ formatPlaytime(copy.playtime_minutes) ?? "—" }}</td>
          <td>{{ lastPlayed(copy.last_played_at) }}</td>
          <td class="r-store-copies__actions">
            <a :href="copy.launch_url" class="r-store-copies__link">
              {{ t("rom.store-open") }}
              <RIcon icon="mdi-open-in-app" size="13" />
            </a>
            <a
              :href="copy.store_url"
              target="_blank"
              rel="noopener noreferrer"
              class="r-store-copies__link r-store-copies__link--muted"
              :aria-label="t('rom.store-page')"
            >
              <RIcon icon="mdi-open-in-new" size="13" />
            </a>
          </td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<style scoped>
.r-store-copies {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px 16px;
  border: 1px solid var(--r-color-border);
  border-radius: var(--r-radius-card);
  background: var(--r-color-bg-elevated);
}

.r-store-copies__heading {
  margin: 0;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: var(--r-font-weight-bold);
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--r-color-fg-faint);
}

.r-store-copies__table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--r-font-size-md);
  color: var(--r-color-fg-secondary);
}

.r-store-copies__table th {
  padding: 6px 8px;
  text-align: left;
  font-size: 10.5px;
  font-weight: var(--r-font-weight-semibold);
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--r-color-fg-muted);
  border-bottom: 1px solid var(--r-color-border);
}

.r-store-copies__table td {
  padding: 8px;
}

.r-store-copies__actions {
  text-align: right;
  white-space: nowrap;
}

.r-store-copies__link {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-left: 10px;
  color: var(--r-color-brand-primary);
  text-decoration: none;
  font-weight: var(--r-font-weight-semibold);
}

.r-store-copies__link:hover,
.r-store-copies__link:focus-visible {
  text-decoration: underline;
}

.r-store-copies__link--muted {
  color: var(--r-color-fg-muted);
}
</style>
