<script setup lang="ts">
// BattlenetLibrarySection: links a RomM account to Battle.net and imports the
// games it owns. Blizzard has no sign-in for other apps, so the user pastes the
// site's login cookie (kept for weekly syncs) or its game list (imported once).
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import type { StorefrontAccountSchema } from "@/__generated__";
import SettingsSection from "@/components/Settings/SettingsSection.vue";
import StorefrontLogo from "@/components/shared/StorefrontLogo.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useSnackbar } from "@/composables/useSnackbar";
import { RBtn, RTag, RTextField } from "@/lib";
import userApi from "@/services/api/user";
import storeAuth from "@/stores/auth";
import { errorMessage } from "@/utils/errorMessage";

defineOptions({ inheritAttrs: false });

const BATTLENET_ACCOUNT_URL = "https://account.battle.net/";
const BATTLENET_GAMES_URL = "https://account.battle.net/api/games-and-subs";

const { t } = useI18n();
const auth = storeAuth();
const snackbar = useSnackbar();
const confirm = useConfirm();

const account = ref<StorefrontAccountSchema | null>(null);
const pasted = ref("");
const linking = ref(false);
const syncing = ref(false);
const unlinking = ref(false);

const isLinked = computed(() => account.value !== null);

async function load() {
  const user = auth.user;
  if (!user) return;
  try {
    const { data } = await userApi.fetchBattlenetAccount({ id: user.id });
    account.value = data;
  } catch (err) {
    snackbar.error(
      t("settings.battlenet-load-failed", { error: errorMessage(err) }),
      {
        icon: "mdi-close-circle",
      },
    );
  }
}

onMounted(load);

function open(url: string) {
  window.open(url, "_blank", "noopener");
}

async function link() {
  const user = auth.user;
  if (!user || linking.value || !pasted.value.trim()) return;
  linking.value = true;
  try {
    const { data } = await userApi.linkBattlenetAccount({
      id: user.id,
      pasted: pasted.value.trim(),
    });
    account.value = data;
    pasted.value = "";
    snackbar.info(t("settings.battlenet-sync-started"), { icon: "mdi-sync" });
  } catch (err) {
    snackbar.error(
      t("settings.battlenet-link-failed", { error: errorMessage(err) }),
      {
        icon: "mdi-close-circle",
      },
    );
  } finally {
    linking.value = false;
  }
}

async function sync() {
  const user = auth.user;
  if (!user || syncing.value) return;
  syncing.value = true;
  try {
    await userApi.syncBattlenetLibrary({ id: user.id });
    snackbar.info(t("settings.battlenet-sync-started"), { icon: "mdi-sync" });
  } catch (err) {
    snackbar.error(
      t("settings.battlenet-sync-failed", { error: errorMessage(err) }),
      {
        icon: "mdi-close-circle",
      },
    );
  } finally {
    syncing.value = false;
  }
}

async function unlink() {
  const user = auth.user;
  if (!user) return;
  const ok = await confirm({
    title: t("settings.battlenet-unlink-title"),
    body: t("settings.battlenet-unlink-confirm"),
    confirmText: t("settings.steam-unlink"),
    tone: "danger",
  });
  if (!ok) return;
  unlinking.value = true;
  try {
    await userApi.unlinkBattlenetAccount({ id: user.id });
    account.value = null;
  } catch (err) {
    snackbar.error(
      t("settings.battlenet-unlink-failed", { error: errorMessage(err) }),
      { icon: "mdi-close-circle" },
    );
  } finally {
    unlinking.value = false;
  }
}
</script>

<template>
  <SettingsSection :title="t('settings.battlenet')">
    <template #icon>
      <StorefrontLogo storefront="battlenet" />
    </template>
    <template #header-actions>
      <RTag
        :icon="isLinked ? 'mdi-link-variant' : 'mdi-link-variant-off'"
        :tone="isLinked ? 'success' : 'neutral'"
        size="small"
      >
        {{
          isLinked
            ? t("settings.steam-connected", { name: account?.username ?? "" })
            : t("settings.steam-not-linked")
        }}
      </RTag>
    </template>

    <template v-if="account">
      <p class="r-battlenet__summary">
        {{
          account.last_synced_at
            ? t("settings.steam-owned-count", account.owned, {
                named: { n: account.owned },
              })
            : t("settings.steam-library-hint")
        }}
      </p>
      <div class="r-battlenet__actions">
        <RBtn
          variant="flat"
          color="primary"
          prepend-icon="mdi-sync"
          :loading="syncing"
          :disabled="unlinking"
          @click="sync"
        >
          {{ t("common.sync") }}
        </RBtn>
        <RBtn
          variant="text"
          color="danger"
          prepend-icon="mdi-link-variant-off"
          :loading="unlinking"
          :disabled="syncing"
          @click="unlink"
        >
          {{ t("settings.steam-unlink") }}
        </RBtn>
      </div>
    </template>

    <template v-else>
      <ol class="r-battlenet__steps">
        <li>{{ t("settings.battlenet-step-sign-in") }}</li>
        <li>{{ t("settings.battlenet-step-cookie") }}</li>
        <li>{{ t("settings.battlenet-step-list") }}</li>
      </ol>
      <div class="r-battlenet__actions r-battlenet__actions--stack">
        <div class="r-battlenet__links">
          <RBtn
            variant="outlined"
            prepend-icon="mdi-open-in-new"
            @click="open(BATTLENET_ACCOUNT_URL)"
          >
            {{ t("settings.battlenet-open-site") }}
          </RBtn>
          <RBtn
            variant="text"
            prepend-icon="mdi-format-list-bulleted"
            @click="open(BATTLENET_GAMES_URL)"
          >
            {{ t("settings.battlenet-open-list") }}
          </RBtn>
        </div>
        <form class="r-battlenet__paste" @submit.prevent="link">
          <RTextField
            v-model="pasted"
            :placeholder="t('settings.battlenet-paste-placeholder')"
            :aria-label="t('settings.battlenet-paste-placeholder')"
            density="comfortable"
            hide-details
            autocomplete="off"
          />
          <RBtn
            type="submit"
            variant="flat"
            color="primary"
            prepend-icon="mdi-link-variant"
            :loading="linking"
            :disabled="!pasted.trim()"
          >
            {{ t("settings.battlenet-link") }}
          </RBtn>
        </form>
      </div>
    </template>
  </SettingsSection>
</template>

<style scoped>
.r-battlenet__summary {
  margin: 0;
  padding: 14px 16px;
  color: var(--r-color-fg-muted);
}

.r-battlenet__steps {
  margin: 0;
  padding: 14px 16px 14px 36px;
  color: var(--r-color-fg-muted);
}

.r-battlenet__actions {
  display: flex;
  gap: 10px;
  padding: 14px 16px;
  border-top: 1px solid var(--r-color-border);
}

.r-battlenet__actions--stack {
  flex-direction: column;
  align-items: flex-start;
}

.r-battlenet__links {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.r-battlenet__paste {
  display: flex;
  gap: 10px;
  width: 100%;
}

.r-battlenet__paste > :first-child {
  flex: 1;
}
</style>
