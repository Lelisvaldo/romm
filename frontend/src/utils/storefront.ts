import type { StorefrontsDict } from "@/__generated__";

export type VrLevel = "only" | "optional";

const STOREFRONT_NAMES: Record<string, string> = { steam: "Steam" };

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

/** The link that opens a store-only game in its store's launcher. */
export function storefrontLaunchUrl(
  storefront: string | null | undefined,
  steamId: number | null | undefined,
): string | null {
  if (storefront === "steam" && steamId) return `steam://rungameid/${steamId}`;
  return null;
}

/** Store playtime as hours, or minutes under an hour; null when never played. */
export function formatPlaytime(minutes: number): string | null {
  if (minutes <= 0) return null;
  if (minutes < 60) return `${minutes} min`;
  return `${Math.round(minutes / 60)} h`;
}
