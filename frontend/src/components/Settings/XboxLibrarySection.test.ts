import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import userApi from "@/services/api/user";
import storeAuth from "@/stores/auth";
import { userFixture } from "@/utils/user.fixtures";
import XboxLibrarySection from "./XboxLibrarySection.vue";

const confirm = vi.fn();
const open = vi.fn();
const snackbar = { info: vi.fn(), error: vi.fn() };

vi.mock("vue-i18n");
vi.mock("@/services/api/user", () => ({
  default: {
    fetchXboxAccount: vi.fn(),
    startXboxLogin: vi.fn(),
    linkXboxAccount: vi.fn(),
    unlinkXboxAccount: vi.fn(),
    syncXboxLibrary: vi.fn(),
  },
}));
vi.mock("@/composables/useSnackbar", () => ({ useSnackbar: () => snackbar }));
vi.mock("@/composables/useConfirm", () => ({ useConfirm: () => confirm }));

const ACCOUNT = {
  storefront: "xbox",
  username: "lelis",
  owned: 12,
  last_synced_at: "2026-12-06T10:00:00Z",
};

function mountSection() {
  return mount(XboxLibrarySection, {
    global: {
      stubs: {
        RBtn: {
          props: {
            disabled: { type: Boolean, default: false },
            type: { type: String, default: "button" },
          },
          emits: ["click"],
          template: `<button :type="type" :disabled="disabled" @click="$emit('click')"><slot /></button>`,
        },
        RTag: { template: `<span class="tag"><slot /></span>` },
        RTextField: {
          props: { modelValue: { type: String, default: "" } },
          emits: ["update:modelValue"],
          template: `<input :value="modelValue" @input="$emit('update:modelValue', $event.target.value)" />`,
        },
      },
    },
  });
}

describe("XboxLibrarySection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal("open", open);
    storeAuth().setCurrentUser(userFixture({ id: 1 }));
  });

  it("opens Microsoft's sign-in in a new tab", async () => {
    vi.mocked(userApi.fetchXboxAccount).mockResolvedValue({
      data: null,
    } as never);
    vi.mocked(userApi.startXboxLogin).mockResolvedValue({
      data: { url: "https://login.live.com/oauth20_authorize.srf?x=1" },
    } as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[0]!.trigger("click");
    await flushPromises();

    expect(open).toHaveBeenCalledWith(
      "https://login.live.com/oauth20_authorize.srf?x=1",
      "_blank",
      "noopener",
    );
  });

  it("links the account from the pasted address", async () => {
    vi.mocked(userApi.fetchXboxAccount).mockResolvedValue({
      data: null,
    } as never);
    vi.mocked(userApi.linkXboxAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper
      .find("input")
      .setValue("  https://login.live.com/oauth20_desktop.srf?code=abc ");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(userApi.linkXboxAccount).toHaveBeenCalledWith({
      id: 1,
      code: "https://login.live.com/oauth20_desktop.srf?code=abc",
    });
    expect(wrapper.find("form").exists()).toBe(false);
    expect(snackbar.info).toHaveBeenCalled();
  });

  it("syncs a linked account", async () => {
    vi.mocked(userApi.fetchXboxAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    vi.mocked(userApi.syncXboxLibrary).mockResolvedValue({} as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[0]!.trigger("click");
    await flushPromises();

    expect(userApi.syncXboxLibrary).toHaveBeenCalledWith({ id: 1 });
    expect(snackbar.info).toHaveBeenCalledOnce();
  });

  it("keeps the account when the unlink isn't confirmed", async () => {
    vi.mocked(userApi.fetchXboxAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    confirm.mockResolvedValue(false);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[1]!.trigger("click");
    await flushPromises();

    expect(userApi.unlinkXboxAccount).not.toHaveBeenCalled();
  });
});
