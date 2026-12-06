import { computed, ref, toValue, type MaybeRefOrGetter } from "vue";

// Shared across the header line and the action button, kept per rom so
// stepping between games doesn't carry a choice over.
const choices = ref<Record<number, string>>({});

/** Which of a game's store copies the user picked to open and read from. */
export function useStoreCopyChoice(romId: MaybeRefOrGetter<number | null>) {
  const chosen = computed(() => {
    const id = toValue(romId);
    return id === null ? null : (choices.value[id] ?? null);
  });

  function choose(storefront: string) {
    const id = toValue(romId);
    if (id !== null) choices.value = { ...choices.value, [id]: storefront };
  }

  return { chosen, choose };
}
