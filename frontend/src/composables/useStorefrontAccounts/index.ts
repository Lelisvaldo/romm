import { computed, ref, watch } from "vue";
import type { StorefrontAccountSchema } from "@/__generated__";
import userApi from "@/services/api/user";
import storeAuth from "@/stores/auth";

const DAILY_CRON_RE = /^(\d{1,2})\s+(\d{1,2})\s+\*\s+\*\s+\*$/;

/** The local "HH:MM" of a once-a-day cron, which the scheduler reads as UTC;
 *  null for any other schedule. */
export function dailyCronTime(
  cron: string,
  day: Date = new Date(),
): string | null {
  const match = DAILY_CRON_RE.exec(cron.trim());
  if (!match) return null;
  const [minute, hour] = [Number(match[1]), Number(match[2])];
  if (minute > 59 || hour > 23) return null;
  const at = new Date(
    Date.UTC(
      day.getUTCFullYear(),
      day.getUTCMonth(),
      day.getUTCDate(),
      hour,
      minute,
    ),
  );
  return `${String(at.getHours()).padStart(2, "0")}:${String(at.getMinutes()).padStart(2, "0")}`;
}

const WEEKLY_CRON_RE = /^(\d{1,2})\s+(\d{1,2})\s+\*\s+\*\s+([0-6])$/;

/** The local weekday and "HH:MM" of a once-a-week cron, which the scheduler
 *  reads as UTC; null for any other schedule. */
export function weeklyCronTime(
  cron: string,
): { weekday: string; time: string } | null {
  const match = WEEKLY_CRON_RE.exec(cron.trim());
  if (!match) return null;
  const [minute, hour, weekday] = match.slice(1).map(Number) as [
    number,
    number,
    number,
  ];
  if (minute > 59 || hour > 23) return null;
  // 7 January 2024 was a Sunday, cron's day 0.
  const at = new Date(Date.UTC(2024, 0, 7 + weekday, hour, minute));
  return {
    weekday: at.toLocaleDateString(undefined, { weekday: "long" }),
    time: `${String(at.getHours()).padStart(2, "0")}:${String(at.getMinutes()).padStart(2, "0")}`,
  };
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
