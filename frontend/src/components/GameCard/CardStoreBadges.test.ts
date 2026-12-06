import { mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it } from "vitest";
import { romFixture } from "@/utils/rom.fixtures";
import CardStoreBadges from "./CardStoreBadges.vue";

describe("CardStoreBadges", () => {
  beforeEach(() => setActivePinia(createPinia()));

  it("marks a VR-only game with the highlighted VR icon", () => {
    const wrapper = mount(CardStoreBadges, {
      props: { rom: romFixture({ id: 1, tags: ["VR Only"] }) },
    });

    const vr = wrapper.find(".mdi-virtual-reality");
    expect(vr.classes()).toContain("card-store-badges__vr--only");
    expect(vr.attributes("aria-label")).toBe("VR Only");
  });

  it("marks a game with optional VR with the plain VR icon", () => {
    const wrapper = mount(CardStoreBadges, {
      props: { rom: romFixture({ id: 1, tags: ["VR"] }) },
    });

    expect(wrapper.find(".mdi-virtual-reality").classes()).toContain(
      "card-store-badges__vr--optional",
    );
  });
});
