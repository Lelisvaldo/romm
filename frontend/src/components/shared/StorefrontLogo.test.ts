import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import StorefrontLogo from "./StorefrontLogo.vue";

const stubs = {
  RIcon: { props: ["icon"], template: `<i :data-icon="icon" />` },
};

function iconOf(storefront: string) {
  return mount(StorefrontLogo, { props: { storefront }, global: { stubs } });
}

describe("StorefrontLogo", () => {
  it("shows the MDI mark of a store the font has", () => {
    expect(iconOf("gog").find("i").attributes("data-icon")).toBe("mdi-gog");
  });

  it("draws the path of a store MDI lacks", () => {
    const wrapper = iconOf("battlenet");
    expect(wrapper.find("svg path").attributes("d")).toMatch(/^M/);
  });

  it("falls back to a generic store icon", () => {
    expect(iconOf("itch").find("i").attributes("data-icon")).toBe(
      "mdi-storefront-outline",
    );
  });
});
