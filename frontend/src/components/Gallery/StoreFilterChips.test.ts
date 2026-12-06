import { mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import storeGalleryFilter from "@/stores/galleryFilter";
import StoreFilterChips from "./StoreFilterChips.vue";

vi.mock("vue-i18n");

function chip(wrapper: ReturnType<typeof mount>, label: string) {
  const found = wrapper
    .findAll("button")
    .find((button) => button.text() === label);
  if (!found) throw new Error(`no chip ${label}`);
  return found;
}

describe("StoreFilterChips", () => {
  beforeEach(() => setActivePinia(createPinia()));

  it("keeps one store chip on at a time", async () => {
    const filter = storeGalleryFilter();
    const wrapper = mount(StoreFilterChips, {
      props: { storefronts: ["steam", "xbox", "ea"] },
    });

    await chip(wrapper, "Steam").trigger("click");
    await chip(wrapper, "Xbox").trigger("click");

    expect(filter.filterOwnedOnSteam).toBeNull();
    expect(filter.filterOwnedOnXbox).toBe(true);
    expect(chip(wrapper, "Xbox").attributes("aria-pressed")).toBe("true");
    expect(chip(wrapper, "Steam").attributes("aria-pressed")).toBe("false");
  });

  it("leaves the other filters alone when a store is picked", async () => {
    const filter = storeGalleryFilter();
    filter.filterStorePlayed = true;
    const wrapper = mount(StoreFilterChips, {
      props: { storefronts: ["ubisoft"] },
    });

    await chip(wrapper, "Ubisoft").trigger("click");
    await chip(wrapper, "Ubisoft").trigger("click");

    expect(filter.filterOwnedOnUbisoft).toBeNull();
    expect(filter.filterStorePlayed).toBe(true);
  });

  it("shows each store's logo", () => {
    const wrapper = mount(StoreFilterChips, {
      props: { storefronts: ["epic"] },
    });

    expect(chip(wrapper, "Epic").find(".r-storefront-logo").exists()).toBe(
      true,
    );
  });
});
