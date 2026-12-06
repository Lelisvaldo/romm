<script setup lang="ts">
// GogLibrarySection: links a RomM account to a GOG account and imports the
// games it owns. GOG's sign-in ends on a blank GOG page whose address carries
// the code, so the user pastes that address back here.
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
const address = ref("");
const opening = ref(false);
const linking = ref(false);
const syncing = ref(false);
const unlinking = ref(false);

const isLinked = computed(() => account.value !== null);

async function load() {
  const user = auth.user;
  if (!user) return;
  try {
    const { data } = await userApi.fetchGogAccount({ id: user.id });
    account.value = data;
  } catch (err) {
    snackbar.error(
      t("settings.gog-load-failed", { error: errorMessage(err) }),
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
    const { data } = await userApi.startGogLogin({ id: user.id });
    window.open(data.url, "_blank", "noopener");
  } catch (err) {
    snackbar.error(
      t("settings.gog-link-failed", { error: errorMessage(err) }),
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
  if (!user || linking.value || !address.value.trim()) return;
  linking.value = true;
  try {
    const { data } = await userApi.linkGogAccount({
      id: user.id,
      address: address.value.trim(),
    });
    account.value = data;
    address.value = "";
    snackbar.info(t("settings.gog-sync-started"), { icon: "mdi-sync" });
  } catch (err) {
    snackbar.error(
      t("settings.gog-link-failed", { error: errorMessage(err) }),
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
    await userApi.syncGogLibrary({ id: user.id });
    snackbar.info(t("settings.gog-sync-started"), { icon: "mdi-sync" });
  } catch (err) {
    snackbar.error(
      t("settings.gog-sync-failed", { error: errorMessage(err) }),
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
    title: t("settings.gog-unlink-title"),
    body: t("settings.gog-unlink-confirm"),
    confirmText: t("settings.steam-unlink"),
    tone: "danger",
  });
  if (!ok) return;
  unlinking.value = true;
  try {
    await userApi.unlinkGogAccount({ id: user.id });
    account.value = null;
  } catch (err) {
    snackbar.error(
      t("settings.gog-unlink-failed", { error: errorMessage(err) }),
      { icon: "mdi-close-circle" },
    );
  } finally {
    unlinking.value = false;
  }
}
</script>

<template>
  <SettingsSection :title="t('settings.gog')">
    <template #icon>
      <StorefrontLogo storefront="gog" />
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
      <p class="r-gog__summary">
        {{
          account.last_synced_at
            ? t("settings.steam-owned-count", account.owned, {
                named: { n: account.owned },
              })
            : t("settings.steam-library-hint")
        }}
      </p>
      <div class="r-gog__actions">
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
      <ol class="r-gog__steps">
        <li>{{ t("settings.gog-step-sign-in") }}</li>
        <li>{{ t("settings.gog-step-paste") }}</li>
      </ol>
      <div class="r-gog__actions r-gog__actions--stack">
        <RBtn
          variant="outlined"
          prepend-icon="mdi-open-in-new"
          :loading="opening"
          @click="openSignIn"
        >
          {{ t("settings.gog-sign-in") }}
        </RBtn>
        <form class="r-gog__paste" @submit.prevent="link">
          <RTextField
            v-model="address"
            :placeholder="t('settings.gog-address-placeholder')"
            :aria-label="t('settings.gog-address-placeholder')"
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
            :disabled="!address.trim()"
          >
            {{ t("settings.gog-link") }}
          </RBtn>
        </form>
      </div>
    </template>
  </SettingsSection>
</template>

<style scoped>
.r-gog__summary {
  margin: 0;
  padding: 14px 16px;
  color: var(--r-color-fg-muted);
}

.r-gog__steps {
  margin: 0;
  padding: 14px 16px 14px 36px;
  color: var(--r-color-fg-muted);
}

.r-gog__actions {
  display: flex;
  gap: 10px;
  padding: 14px 16px;
  border-top: 1px solid var(--r-color-border);
}

.r-gog__actions--stack {
  flex-direction: column;
  align-items: flex-start;
}

.r-gog__paste {
  display: flex;
  gap: 10px;
  width: 100%;
}

.r-gog__paste > :first-child {
  flex: 1;
}
</style>
