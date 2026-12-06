// usePcCollections: the platform store games live on and the user's smart
// collections that slice exactly that platform (e.g. "Games" and "VR"), so
// the PC tab and the Home row can list them with their counts.
import { storeToRefs } from "pinia";
import { computed } from "vue";
import type { ComputedRef } from "vue";
import storeCollections, { type SmartCollection } from "@/stores/collections";
import storeHeartbeat from "@/stores/heartbeat";
import storePlatforms, { type Platform } from "@/stores/platforms";

/** Whether a smart collection's criteria pick only the platform `platformId`. */
export function isScopedToPlatform(
  criteria: Record<string, unknown> | null | undefined,
  platformId: number,
): boolean {
  if (!criteria) return false;
  const ids = criteria.platform_ids;
  if (Array.isArray(ids)) return ids.length === 1 && ids[0] === platformId;
  return criteria.platform_id === platformId;
}

export function usePcCollections(): {
  pcPlatform: ComputedRef<Platform | null>;
  pcCollections: ComputedRef<SmartCollection[]>;
} {
  const heartbeat = storeHeartbeat();
  const { allPlatforms } = storeToRefs(storePlatforms());
  const { smartCollections } = storeToRefs(storeCollections());

  const pcPlatform = computed(
    () =>
      allPlatforms.value.find(
        (p) => p.slug === heartbeat.value.STOREFRONTS.LIBRARY_PLATFORM_SLUG,
      ) ?? null,
  );
  const pcCollections = computed(() => {
    const platform = pcPlatform.value;
    if (!platform) return [];
    return smartCollections.value.filter((c) =>
      isScopedToPlatform(c.filter_criteria, platform.id),
    );
  });

  return { pcPlatform, pcCollections };
}
