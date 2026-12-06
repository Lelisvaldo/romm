<script setup lang="ts">
// EpicLibrarySection: links a RomM account to an Epic Games account and
// imports the games it owns. Epic's sign-in ends on a page showing a short
// JSON text with the code, so the user pastes that text back here.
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

const { t } = useI18n();
const auth = storeAuth();
const snackbar = useSnackbar();
const confirm = useConfirm();

const account = ref<StorefrontAccountSchema | null>(null);
const code = ref("");
const opening = ref(false);
const linking = ref(false);
const syncing = ref(false);
const unlinking = ref(false);

const isLinked = computed(() => account.value !== null);

async function load() {
  const user = auth.user;
  if (!user) return;
  try {
    const { data } = await userApi.fetchEpicAccount({ id: user.id });
    account.value = data;
  } catch (err) {
    snackbar.error(
      t("settings.epic-load-failed", { error: errorMessage(err) }),
      {
        icon: "mdi-close-circle",
      },
    );
  }
}

onMounted(load);

async function openSignIn() {
  const user = auth.user;
  if (!user || opening.value) return;
  opening.value = true;
  try {
    const { data } = await userApi.startEpicLogin({ id: user.id });
    window.open(data.url, "_blank", "noopener");
  } catch (err) {
    snackbar.error(
      t("settings.epic-link-failed", { error: errorMessage(err) }),
      {
        icon: "mdi-close-circle",
      },
    );
  } finally {
    opening.value = false;
  }
}

async function link() {
  const user = auth.user;
  if (!user || linking.value || !code.value.trim()) return;
  linking.value = true;
  try {
    const { data } = await userApi.linkEpicAccount({
      id: user.id,
      code: code.value.trim(),
    });
    account.value = data;
    code.value = "";
    snackbar.info(t("settings.epic-sync-started"), { icon: "mdi-sync" });
  } catch (err) {
    snackbar.error(
      t("settings.epic-link-failed", { error: errorMessage(err) }),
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
    await userApi.syncEpicLibrary({ id: user.id });
    snackbar.info(t("settings.epic-sync-started"), { icon: "mdi-sync" });
  } catch (err) {
    snackbar.error(
      t("settings.epic-sync-failed", { error: errorMessage(err) }),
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
    title: t("settings.epic-unlink-title"),
    body: t("settings.epic-unlink-confirm"),
    confirmText: t("settings.steam-unlink"),
    tone: "danger",
  });
  if (!ok) return;
  unlinking.value = true;
  try {
    await userApi.unlinkEpicAccount({ id: user.id });
    account.value = null;
  } catch (err) {
    snackbar.error(
      t("settings.epic-unlink-failed", { error: errorMessage(err) }),
      { icon: "mdi-close-circle" },
    );
  } finally {
    unlinking.value = false;
  }
}
</script>

<template>
  <SettingsSection :title="t('settings.epic')">
    <template #icon>
      <StorefrontLogo storefront="epic" />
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
      <p class="r-epic__summary">
        {{
          account.last_synced_at
            ? t("settings.steam-owned-count", account.owned, {
                named: { n: account.owned },
              })
            : t("settings.steam-library-hint")
        }}
      </p>
      <div class="r-epic__actions">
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
      <ol class="r-epic__steps">
        <li>{{ t("settings.epic-step-sign-in") }}</li>
        <li>{{ t("settings.epic-step-paste") }}</li>
      </ol>
      <div class="r-epic__actions r-epic__actions--stack">
        <RBtn
          variant="outlined"
          prepend-icon="mdi-open-in-new"
          :loading="opening"
          @click="openSignIn"
        >
          {{ t("settings.epic-sign-in") }}
        </RBtn>
        <form class="r-epic__paste" @submit.prevent="link">
          <RTextField
            v-model="code"
            :placeholder="t('settings.epic-code-placeholder')"
            :aria-label="t('settings.epic-code-placeholder')"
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
            :disabled="!code.trim()"
          >
            {{ t("settings.epic-link") }}
          </RBtn>
        </form>
      </div>
    </template>
  </SettingsSection>
</template>

<style scoped>
.r-epic__summary {
  margin: 0;
  padding: 14px 16px;
  color: var(--r-color-fg-muted);
}

.r-epic__steps {
  margin: 0;
  padding: 14px 16px 14px 36px;
  color: var(--r-color-fg-muted);
}

.r-epic__actions {
  display: flex;
  gap: 10px;
  padding: 14px 16px;
  border-top: 1px solid var(--r-color-border);
}

.r-epic__actions--stack {
  flex-direction: column;
  align-items: flex-start;
}

.r-epic__paste {
  display: flex;
  gap: 10px;
  width: 100%;
}

.r-epic__paste > :first-child {
  flex: 1;
}
</style>
