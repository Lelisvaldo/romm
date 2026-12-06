// useNavDestinations: single source of truth for the primary
// content destinations (Home / Platforms / PC / Collections / Search) and the
// route-path → active-tab derivation. Shared by `AppNav` (desktop top
// pill) and `BottomNav` (mobile bottom bar) so the two never drift in
// labels, icons, ordering, or active-state logic.
//
// Highlighting is derived from `route.path` (not route names) so gallery
// subroutes (e.g. `/rom/:id` reached from a platform) still light up
// their parent destination.
import { computed } from "vue";
import type { ComputedRef } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import { usePcCollections } from "@/composables/usePcCollections";
import storeHeartbeat from "@/stores/heartbeat";

export type NavDestinationId =
  "home" | "platforms" | "pc" | "collections" | "search";

export interface NavDestination {
  id: NavDestinationId;
  label: string;
  // Mirrors `label` so the icon-only variants (xs top pill, bottom bar)
  // still name each link to screen readers / focus rings.
  ariaLabel: string;
  icon: string;
  to: string;
}

// Tab order and targets. useGamepad's LB/RB cycles through the same list.
export const NAV_TARGETS: readonly { id: NavDestinationId; to: string }[] = [
  { id: "home", to: "/" },
  { id: "platforms", to: "/platforms" },
  { id: "pc", to: "/pc" },
  { id: "collections", to: "/collections" },
  { id: "search", to: "/search" },
];

const NAV_META: Record<NavDestinationId, { labelKey: string; icon: string }> = {
  home: { labelKey: "common.home", icon: "mdi-home-outline" },
  platforms: { labelKey: "common.platforms", icon: "mdi-controller" },
  pc: { labelKey: "common.pc", icon: "mdi-monitor" },
  // Same glyph GameCard uses for its "add to collection" action:
  // keeps the icon stable across every generic "Collections" surface.
  collections: { labelKey: "common.collections", icon: "mdi-bookmark-outline" },
  search: { labelKey: "common.search", icon: "mdi-magnify" },
};

// `path` is `base` itself or a page under it, so "/platform-x" isn't.
function isUnder(path: string, base: string): boolean {
  return path === base || path.startsWith(`${base}/`);
}

const SMART_COLLECTION_PATH = /^\/collection\/smart\/(\d+)(?:\/|$)/;

/**
 * The destination `path` belongs to; gallery sub-routes count as their parent,
 * and the smart collections in `pcCollectionIds` count as the PC tab's.
 */
export function navDestinationAt(
  path: string,
  pcCollectionIds: ReadonlySet<number> = new Set(),
): NavDestinationId | null {
  if (path === "/") return "home";
  const smartId = SMART_COLLECTION_PATH.exec(path)?.[1];
  if (smartId && pcCollectionIds.has(Number(smartId))) return "pc";
  if (isUnder(path, "/platforms") || isUnder(path, "/platform")) {
    return "platforms";
  }
  if (isUnder(path, "/pc")) return "pc";
  if (isUnder(path, "/collections") || isUnder(path, "/collection")) {
    return "collections";
  }
  if (isUnder(path, "/search")) return "search";
  return null;
}

/** The tabs to show: the PC tab only leads somewhere once a store library can be imported. */
export function visibleNavTargets(): { id: NavDestinationId; to: string }[] {
  const heartbeat = storeHeartbeat();
  return NAV_TARGETS.filter(
    ({ id }) =>
      id !== "pc" || heartbeat.value.METADATA_SOURCES.STEAM_LIBRARY_ENABLED,
  );
}

export function useNavDestinations(): {
  destinations: ComputedRef<NavDestination[]>;
  activeId: ComputedRef<NavDestinationId | null>;
} {
  const { t } = useI18n();
  const route = useRoute();

  const destinations = computed<NavDestination[]>(() =>
    visibleNavTargets().map(({ id, to }) => {
      const { labelKey, icon } = NAV_META[id];
      const label = t(labelKey);
      return { id, label, ariaLabel: label, icon, to };
    }),
  );

  const { pcCollections } = usePcCollections();
  const pcCollectionIds = computed(
    () => new Set(pcCollections.value.map(({ id }) => id)),
  );
  const activeId = computed(() =>
    navDestinationAt(route.path, pcCollectionIds.value),
  );

  return { destinations, activeId };
}
