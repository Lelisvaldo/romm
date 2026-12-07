import type { StorefrontCopySchema, StorefrontsDict } from "@/__generated__";
import { storefrontLogo } from "@/utils/storefrontLogos";

export type VrLevel = "only" | "optional";

const STOREFRONT_NAMES: Record<string, string> = {
  steam: "Steam",
  gog: "GOG",
  epic: "Epic",
  xbox: "Xbox",
  battlenet: "Battle.net",
  ea: "EA",
  ubisoft: "Ubisoft",
  vr: "Steam VR",
};

/** The icon for a store's launcher button: its MDI mark, or a generic store. */
export function storefrontIcon(storefront: string | null): string {
  const logo = storefront ? storefrontLogo(storefront) : null;
  return logo?.kind === "mdi" ? logo.icon : "mdi-storefront-outline";
}

/** The store's display name, its slug when it isn't a known one. */
export function storefrontName(storefront: string): string {
  return STOREFRONT_NAMES[storefront] ?? storefront;
}

/** The VR support a game's tags name, as the rules file labels it. */
export function romVrLevel(
  tags: readonly string[] | null | undefined,
  labels: Pick<StorefrontsDict, "VR_TAG" | "VR_ONLY_TAG">,
): VrLevel | null {
  if (!tags?.length) return null;
  if (tags.includes(labels.VR_ONLY_TAG)) return "only";
  if (tags.includes(labels.VR_TAG)) return "optional";
  return null;
}

// The "(<store>-<number>)" or "(epic-<appName>)" tag a store-only game's
// folder name carries.
const STORE_ID_TAG =
  /^(?:(?:steam|gog|xbox|battlenet|ea|ubisoft)-\d+|epic-[A-Za-z0-9]+)$/;

/** The tags worth showing as chips: not the store id, nor the VR labels the
 *  origin line already shows as a badge. */
export function displayTags(
  tags: readonly string[],
  labels: Pick<StorefrontsDict, "VR_TAG" | "VR_ONLY_TAG">,
): string[] {
  const vrLabels = new Set([labels.VR_TAG, labels.VR_ONLY_TAG]);
  return tags.filter((tag) => !STORE_ID_TAG.test(tag) && !vrLabels.has(tag));
}

/** The store a game opens in: the copy the user picked, else its own store. */
export function activeStorefront(
  rom: {
    storefront: string | null;
    storefront_copies?: StorefrontCopySchema[];
  },
  chosen: string | null = null,
): string | null {
  if (chosen && rom.storefront_copies?.some((c) => c.storefront === chosen)) {
    return chosen;
  }
  return rom.storefront ?? rom.storefront_copies?.[0]?.storefront ?? null;
}

/** The link that opens a store game in the launcher of the chosen copy's store. */
export function storefrontLaunchUrl(
  rom: {
    storefront: string | null;
    steam_id?: number | null;
    storefront_copies?: StorefrontCopySchema[];
  },
  chosen: string | null = null,
): string | null {
  const store = activeStorefront(rom, chosen);
  if (store !== rom.storefront) {
    const picked = rom.storefront_copies?.find((c) => c.storefront === store);
    return picked?.launch_url ?? null;
  }
  if (rom.storefront === "steam" && rom.steam_id) {
    return `steam://rungameid/${rom.steam_id}`;
  }
  const copy = rom.storefront_copies?.find(
    (candidate) => candidate.storefront === rom.storefront,
  );
  return copy?.launch_url ?? null;
}

/** Store playtime as hours, or minutes under an hour; null when never played. */
export function formatPlaytime(minutes: number): string | null {
  if (minutes <= 0) return null;
  if (minutes < 60) return `${minutes} min`;
  return `${Math.round(minutes / 60)} h`;
}

interface StoreOwnedRom {
  storefront: string | null;
  storefront_copies?: StorefrontCopySchema[];
}

export interface StoreSummary {
  storefronts: string[];
  playtimeMinutes: number;
  lastPlayedAt: string | null;
  /** Whether the user's library sent any copy, so playtime is known. */
  owned: boolean;
}

/** Every store a game comes from, with its playtime added across them. */
export function romStoreSummary(rom: StoreOwnedRom): StoreSummary {
  const copies = rom.storefront_copies ?? [];
  const storefronts = [
    ...new Set([
      ...(rom.storefront ? [rom.storefront] : []),
      ...copies.map((copy) => copy.storefront),
    ]),
  ];
  let lastPlayedAt: string | null = null;
  for (const copy of copies) {
    if (
      copy.last_played_at &&
      (!lastPlayedAt || copy.last_played_at > lastPlayedAt)
    ) {
      lastPlayedAt = copy.last_played_at;
    }
  }
  return {
    storefronts,
    playtimeMinutes: copies.reduce(
      (sum, copy) => sum + copy.playtime_minutes,
      0,
    ),
    lastPlayedAt,
    owned: copies.length > 0,
  };
}

// Size of the store, VR and PC marks on a game cover, in px.
export const COVER_MARK_SIZE = 15;

/** The showcase entry the API returns for the user's VR games. */
export const VR_SHOWCASE = "vr";

const OWNED_FILTER_PARAMS: Record<string, string> = {
  steam: "filterOwnedOnSteam",
  gog: "filterOwnedOnGog",
  epic: "filterOwnedOnEpic",
  xbox: "filterOwnedOnXbox",
  battlenet: "filterOwnedOnBattlenet",
  ea: "filterOwnedOnEa",
  ubisoft: "filterOwnedOnUbisoft",
};

/** The gallery query that lists a showcase's games: the store's owned filter,
 *  or the VR tag for the VR entry. */
export function showcaseGalleryQuery(
  showcase: string,
  vrTag: string,
): Record<string, string> {
  if (showcase === VR_SHOWCASE) return { tags: vrTag };
  const param = OWNED_FILTER_PARAMS[showcase];
  return param ? { [param]: "true" } : {};
}
