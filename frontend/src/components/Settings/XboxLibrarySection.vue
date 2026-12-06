<script setup lang="ts">
// XboxLibrarySection: links a RomM account to an Xbox account and imports the
// PC games it played. Microsoft's sign-in ends on a blank page whose address
// carries the code, so the user pastes that address back here.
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
    const { data } = await userApi.fetchXboxAccount({ id: user.id });
    account.value = data;
  } catch (err) {
    snackbar.error(
      t("settings.xbox-load-failed", { error: errorMessage(err) }),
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
    const { data } = await userApi.startXboxLogin({ id: user.id });
    window.open(data.url, "_blank", "noopener");
  } catch (err) {
    snackbar.error(
      t("settings.xbox-link-failed", { error: errorMessage(err) }),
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
    const { data } = await userApi.linkXboxAccount({
      id: user.id,
      code: code.value.trim(),
    });
    account.value = data;
    code.value = "";
    snackbar.info(t("settings.xbox-sync-started"), { icon: "mdi-sync" });
  } catch (err) {
    snackbar.error(
      t("settings.xbox-link-failed", { error: errorMessage(err) }),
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
    await userApi.syncXboxLibrary({ id: user.id });
    snackbar.info(t("settings.xbox-sync-started"), { icon: "mdi-sync" });
  } catch (err) {
    snackbar.error(
      t("settings.xbox-sync-failed", { error: errorMessage(err) }),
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
    title: t("settings.xbox-unlink-title"),
    body: t("settings.xbox-unlink-confirm"),
    confirmText: t("settings.steam-unlink"),
    tone: "danger",
  });
  if (!ok) return;
  unlinking.value = true;
  try {
    await userApi.unlinkXboxAccount({ id: user.id });
    account.value = null;
  } catch (err) {
    snackbar.error(
      t("settings.xbox-unlink-failed", { error: errorMessage(err) }),
      { icon: "mdi-close-circle" },
    );
  } finally {
    unlinking.value = false;
  }
}
</script>

<template>
  <SettingsSection :title="t('settings.xbox')">
    <template #icon>
      <StorefrontLogo storefront="xbox" />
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
      <p class="r-xbox__summary">
        {{
          account.last_synced_at
            ? t("settings.steam-owned-count", account.owned, {
                named: { n: account.owned },
              })
            : t("settings.steam-library-hint")
        }}
      </p>
      <div class="r-xbox__actions">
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
      <ol class="r-xbox__steps">
        <li>{{ t("settings.xbox-step-sign-in") }}</li>
        <li>{{ t("settings.xbox-step-paste") }}</li>
      </ol>
      <div class="r-xbox__actions r-xbox__actions--stack">
        <RBtn
          variant="outlined"
          prepend-icon="mdi-open-in-new"
          :loading="opening"
          @click="openSignIn"
        >
          {{ t("settings.xbox-sign-in") }}
        </RBtn>
        <form class="r-xbox__paste" @submit.prevent="link">
          <RTextField
            v-model="code"
            :placeholder="t('settings.xbox-code-placeholder')"
            :aria-label="t('settings.xbox-code-placeholder')"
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
            {{ t("settings.xbox-link") }}
          </RBtn>
        </form>
      </div>
    </template>
  </SettingsSection>
</template>

<style scoped>
.r-xbox__summary {
  margin: 0;
  padding: 14px 16px;
  color: var(--r-color-fg-muted);
}

.r-xbox__steps {
  margin: 0;
  padding: 14px 16px 14px 36px;
  color: var(--r-color-fg-muted);
}

.r-xbox__actions {
  display: flex;
  gap: 10px;
  padding: 14px 16px;
  border-top: 1px solid var(--r-color-border);
}

.r-xbox__actions--stack {
  flex-direction: column;
  align-items: flex-start;
}

.r-xbox__paste {
  display: flex;
  gap: 10px;
  width: 100%;
}

.r-xbox__paste > :first-child {
  flex: 1;
}
</style>
