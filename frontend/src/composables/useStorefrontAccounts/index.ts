import { computed, ref, watch } from "vue";
import type { StorefrontAccountSchema } from "@/__generated__";
import userApi from "@/services/api/user";
import storeAuth from "@/stores/auth";

const DAILY_CRON_RE = /^(\d{1,2})\s+(\d{1,2})\s+\*\s+\*\s+\*$/;

/** "HH:MM" for a cron that fires once a day, or null for any other schedule. */
export function dailyCronTime(cron: string): string | null {
  const match = DAILY_CRON_RE.exec(cron.trim());
  if (!match) return null;
  const [minute, hour] = [Number(match[1]), Number(match[2])];
  if (minute > 59 || hour > 23) return null;
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

/** The most recent sync among `accounts`, or null when none has synced. */
export function latestSync(
  accounts: readonly StorefrontAccountSchema[],
): string | null {
  return accounts.reduce<string | null>((latest, account) => {
    const at = account.last_synced_at;
    if (!at) return latest;
    return latest === null || Date.parse(at) > Date.parse(latest) ? at : latest;
  }, null);
}

/** The signed-in user's linked store accounts, loaded once the user is known. */
export function useStorefrontAccounts() {
  const auth = storeAuth();
  const accounts = ref<StorefrontAccountSchema[]>([]);
  const loaded = ref(false);

  async function load() {
    const id = auth.user?.id;
    if (id === undefined) return;
    try {
      const { data } = await userApi.fetchStorefrontAccounts({ id });
      accounts.value = data;
    } catch {
      // The header and table are optional context; a failure shows them empty.
      accounts.value = [];
    } finally {
      loaded.value = true;
    }
  }

  // A page opened straight from its URL mounts before the user is fetched.
  watch(() => auth.user?.id, load, { immediate: true });

  const lastSyncedAt = computed(() => latestSync(accounts.value));
  return { accounts, loaded, lastSyncedAt, load };
}
