<script setup lang="ts">
// UbisoftLibrarySection: links a RomM account to Ubisoft and imports the PC
// games it owns. Ubisoft has no sign-in for other apps, so the user pastes the
// ubisoft.com remember-me login, which RomM keeps and renews on each weekly sync.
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

const UBISOFT_ACCOUNT_URL = "https://www.ubisoft.com/ubisoft-connect";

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
    const { data } = await userApi.fetchUbisoftAccount({ id: user.id });
    account.value = data;
  } catch (err) {
    snackbar.error(
      t("settings.ubisoft-load-failed", { error: errorMessage(err) }),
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
    const { data } = await userApi.linkUbisoftAccount({
      id: user.id,
      pasted: pasted.value.trim(),
    });
    account.value = data;
    pasted.value = "";
    snackbar.info(t("settings.ubisoft-sync-started"), { icon: "mdi-sync" });
  } catch (err) {
    snackbar.error(
      t("settings.ubisoft-link-failed", { error: errorMessage(err) }),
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
    await userApi.syncUbisoftLibrary({ id: user.id });
    snackbar.info(t("settings.ubisoft-sync-started"), { icon: "mdi-sync" });
  } catch (err) {
    snackbar.error(
      t("settings.ubisoft-sync-failed", { error: errorMessage(err) }),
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
    title: t("settings.ubisoft-unlink-title"),
    body: t("settings.ubisoft-unlink-confirm"),
    confirmText: t("settings.steam-unlink"),
    tone: "danger",
  });
  if (!ok) return;
  unlinking.value = true;
  try {
    await userApi.unlinkUbisoftAccount({ id: user.id });
    account.value = null;
  } catch (err) {
    snackbar.error(
      t("settings.ubisoft-unlink-failed", { error: errorMessage(err) }),
      { icon: "mdi-close-circle" },
    );
  } finally {
    unlinking.value = false;
  }
}
</script>

<template>
  <SettingsSection :title="t('settings.ubisoft')">
    <template #icon>
      <StorefrontLogo storefront="ubisoft" />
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
      <p class="r-ubisoft__summary">
        {{
          account.last_synced_at
            ? t("settings.steam-owned-count", account.owned, {
                named: { n: account.owned },
              })
            : t("settings.steam-library-hint")
        }}
      </p>
      <div class="r-ubisoft__actions">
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
      <ol class="r-ubisoft__steps">
        <li>{{ t("settings.ubisoft-step-sign-in") }}</li>
        <li>{{ t("settings.ubisoft-step-cookie") }}</li>
      </ol>
      <div class="r-ubisoft__actions r-ubisoft__actions--stack">
        <div class="r-ubisoft__links">
          <RBtn
            variant="outlined"
            prepend-icon="mdi-open-in-new"
            @click="open(UBISOFT_ACCOUNT_URL)"
          >
            {{ t("settings.ubisoft-open-site") }}
          </RBtn>
        </div>
        <form class="r-ubisoft__paste" @submit.prevent="link">
          <RTextField
            v-model="pasted"
            :placeholder="t('settings.ubisoft-paste-placeholder')"
            :aria-label="t('settings.ubisoft-paste-placeholder')"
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
            {{ t("settings.ubisoft-link") }}
          </RBtn>
        </form>
      </div>
    </template>
  </SettingsSection>
</template>

<style scoped>
.r-ubisoft__summary {
  margin: 0;
  padding: 14px 16px;
  color: var(--r-color-fg-muted);
}

.r-ubisoft__steps {
  margin: 0;
  padding: 14px 16px 14px 36px;
  color: var(--r-color-fg-muted);
}

.r-ubisoft__actions {
  display: flex;
  gap: 10px;
  padding: 14px 16px;
  border-top: 1px solid var(--r-color-border);
}

.r-ubisoft__actions--stack {
  flex-direction: column;
  align-items: flex-start;
}

.r-ubisoft__links {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.r-ubisoft__paste {
  display: flex;
  gap: 10px;
  width: 100%;
}

.r-ubisoft__paste > :first-child {
  flex: 1;
}
</style>
