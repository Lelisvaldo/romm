import { mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import StoreShowcaseStack, { type StackCard } from "./StoreShowcaseStack.vue";

vi.mock("vue-i18n");

const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: "/:any(.*)*", component: { template: "<div />" } }],
});

function card(key: string, name: string): StackCard {
  return {
    key,
    name,
    romCount: 3,
    covers: [`/${key}.png`],
    to: `/${key}`,
    color: "var(--r-color-provider-steam)",
    delayMs: 0,
  };
}

function mountStack() {
  return mount(StoreShowcaseStack, {
    props: { cards: [card("steam", "Steam"), card("vr", "Steam VR")] },
    global: { plugins: [router] },
  });
}

describe("StoreShowcaseStack", () => {
  it("starts with the first card in front", () => {
    const tabs = mountStack().findAll("button");

    expect(tabs[0]!.attributes("aria-pressed")).toBe("true");
    expect(tabs[1]!.attributes("aria-pressed")).toBe("false");
  });

  it("brings a card forward from its tab", async () => {
    const wrapper = mountStack();

    await wrapper.findAll("button")[1]!.trigger("click");

    const items = wrapper.findAll(".r-store-stack__item");
    expect(items[1]!.classes()).toContain("r-store-stack__item--front");
    expect(items[0]!.find("a").attributes("tabindex")).toBe("-1");
  });
});
