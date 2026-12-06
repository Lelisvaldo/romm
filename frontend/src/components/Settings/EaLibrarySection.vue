<script setup lang="ts">
// EaLibrarySection: links a RomM account to EA and imports the PC games it
// owns. EA has no sign-in for other apps, so the user pastes the account
// site's login cookie, which RomM keeps and renews on each weekly sync.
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

const EA_ACCOUNT_URL = "https://www.ea.com/";
// A page on accounts.ea.com, so the browser's tools list that site's cookies.
const EA_COOKIE_PAGE_URL =
  "https://accounts.ea.com/connect/auth?client_id=ORIGIN_JS_SDK&response_type=token&redirect_uri=nucleus:rest&prompt=none";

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
    const { data } = await userApi.fetchEaAccount({ id: user.id });
    account.value = data;
  } catch (err) {
    snackbar.error(t("settings.ea-load-failed", { error: errorMessage(err) }), {
      icon: "mdi-close-circle",
    });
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
    const { data } = await userApi.linkEaAccount({
      id: user.id,
      pasted: pasted.value.trim(),
    });
    account.value = data;
    pasted.value = "";
    snackbar.info(t("settings.ea-sync-started"), { icon: "mdi-sync" });
  } catch (err) {
    snackbar.error(t("settings.ea-link-failed", { error: errorMessage(err) }), {
      icon: "mdi-close-circle",
    });
  } finally {
    linking.value = false;
  }
}

async function sync() {
  const user = auth.user;
  if (!user || syncing.value) return;
  syncing.value = true;
  try {
    await userApi.syncEaLibrary({ id: user.id });
    snackbar.info(t("settings.ea-sync-started"), { icon: "mdi-sync" });
  } catch (err) {
    snackbar.error(t("settings.ea-sync-failed", { error: errorMessage(err) }), {
      icon: "mdi-close-circle",
    });
  } finally {
    syncing.value = false;
  }
}

async function unlink() {
  const user = auth.user;
  if (!user) return;
  const ok = await confirm({
    title: t("settings.ea-unlink-title"),
    body: t("settings.ea-unlink-confirm"),
    confirmText: t("settings.steam-unlink"),
    tone: "danger",
  });
  if (!ok) return;
  unlinking.value = true;
  try {
    await userApi.unlinkEaAccount({ id: user.id });
    account.value = null;
  } catch (err) {
    snackbar.error(
      t("settings.ea-unlink-failed", { error: errorMessage(err) }),
      { icon: "mdi-close-circle" },
    );
  } finally {
    unlinking.value = false;
  }
}
</script>

<template>
  <SettingsSection :title="t('settings.ea')">
    <template #icon>
      <StorefrontLogo storefront="ea" />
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
      <p class="r-ea__summary">
        {{
          account.last_synced_at
            ? t("settings.steam-owned-count", account.owned, {
                named: { n: account.owned },
              })
            : t("settings.steam-library-hint")
        }}
      </p>
      <div class="r-ea__actions">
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
      <ol class="r-ea__steps">
        <li>{{ t("settings.ea-step-sign-in") }}</li>
        <li>{{ t("settings.ea-step-cookie") }}</li>
      </ol>
      <div class="r-ea__actions r-ea__actions--stack">
        <div class="r-ea__links">
          <RBtn
            variant="outlined"
            prepend-icon="mdi-open-in-new"
            @click="open(EA_ACCOUNT_URL)"
          >
            {{ t("settings.ea-open-site") }}
          </RBtn>
          <RBtn
            variant="text"
            prepend-icon="mdi-cookie-outline"
            @click="open(EA_COOKIE_PAGE_URL)"
          >
            {{ t("settings.ea-open-cookie-page") }}
          </RBtn>
        </div>
        <form class="r-ea__paste" @submit.prevent="link">
          <RTextField
            v-model="pasted"
            :placeholder="t('settings.ea-paste-placeholder')"
            :aria-label="t('settings.ea-paste-placeholder')"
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
            {{ t("settings.ea-link") }}
          </RBtn>
        </form>
      </div>
    </template>
  </SettingsSection>
</template>

<style scoped>
.r-ea__summary {
  margin: 0;
  padding: 14px 16px;
  color: var(--r-color-fg-muted);
}

.r-ea__steps {
  margin: 0;
  padding: 14px 16px 14px 36px;
  color: var(--r-color-fg-muted);
}

.r-ea__actions {
  display: flex;
  gap: 10px;
  padding: 14px 16px;
  border-top: 1px solid var(--r-color-border);
}

.r-ea__actions--stack {
  flex-direction: column;
  align-items: flex-start;
}

.r-ea__links {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.r-ea__paste {
  display: flex;
  gap: 10px;
  width: 100%;
}

.r-ea__paste > :first-child {
  flex: 1;
}
</style>
