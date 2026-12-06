import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import StorefrontBadge from "./StorefrontBadge.vue";

const stubs = {
  RIcon: { props: ["icon"], template: `<i :data-icon="icon" />` },
};

function badge(storefront: string, compact = false) {
  return mount(StorefrontBadge, {
    props: { storefront, compact },
    global: { stubs },
  });
}

describe("StorefrontBadge", () => {
  it("shows the store's logo and name", () => {
    const wrapper = badge("steam");

    expect(wrapper.find("[data-icon]").attributes("data-icon")).toBe(
      "mdi-steam",
    );
    expect(wrapper.text()).toBe("Steam");
  });

  it("keeps only the logo when compact, naming the store for assistive tech", () => {
    const wrapper = badge("gog", true);

    expect(wrapper.text()).toBe("");
    expect(wrapper.attributes("aria-label")).toBe("GOG");
    expect(wrapper.attributes("title")).toBe("GOG");
  });

  it("carries the Epic mark as an SVG", () => {
    expect(badge("epic", true).find("svg").exists()).toBe(true);
  });

  it("names a store without a logo even when compact", () => {
    expect(badge("itch", true).text()).toBe("itch");
  });
});
