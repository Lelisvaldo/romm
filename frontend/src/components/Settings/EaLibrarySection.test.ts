import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import userApi from "@/services/api/user";
import storeAuth from "@/stores/auth";
import { userFixture } from "@/utils/user.fixtures";
import EaLibrarySection from "./EaLibrarySection.vue";

const confirm = vi.fn();
const open = vi.fn();
const snackbar = { info: vi.fn(), error: vi.fn() };

vi.mock("vue-i18n");
vi.mock("@/services/api/user", () => ({
  default: {
    fetchEaAccount: vi.fn(),
    linkEaAccount: vi.fn(),
    unlinkEaAccount: vi.fn(),
    syncEaLibrary: vi.fn(),
  },
}));
vi.mock("@/composables/useSnackbar", () => ({ useSnackbar: () => snackbar }));
vi.mock("@/composables/useConfirm", () => ({ useConfirm: () => confirm }));

const ACCOUNT = {
  storefront: "ea",
  username: "lelis",
  owned: 12,
  last_synced_at: "2026-12-06T10:00:00Z",
};

function mountSection() {
  return mount(EaLibrarySection, {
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

describe("EaLibrarySection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal("open", open);
    storeAuth().setCurrentUser(userFixture({ id: 1 }));
  });

  it("opens the sign-in and the cookie page in new tabs", async () => {
    vi.mocked(userApi.fetchEaAccount).mockResolvedValue({
      data: null,
    } as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[0]!.trigger("click");
    await wrapper.findAll("button")[1]!.trigger("click");

    expect(open).toHaveBeenNthCalledWith(
      1,
      "https://www.ea.com/",
      "_blank",
      "noopener",
    );
    expect(open.mock.calls[1]![0]).toMatch(
      /^https:\/\/accounts\.ea\.com\/connect\/auth\?/,
    );
  });

  it("links the account from the pasted cookie", async () => {
    vi.mocked(userApi.fetchEaAccount).mockResolvedValue({
      data: null,
    } as never);
    vi.mocked(userApi.linkEaAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.find("input").setValue("  EU-0123456789abcdef-123456 ");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(userApi.linkEaAccount).toHaveBeenCalledWith({
      id: 1,
      pasted: "EU-0123456789abcdef-123456",
    });
    expect(wrapper.find("form").exists()).toBe(false);
    expect(snackbar.info).toHaveBeenCalled();
  });

  it("syncs a linked account", async () => {
    vi.mocked(userApi.fetchEaAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    vi.mocked(userApi.syncEaLibrary).mockResolvedValue({} as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[0]!.trigger("click");
    await flushPromises();

    expect(userApi.syncEaLibrary).toHaveBeenCalledWith({ id: 1 });
    expect(snackbar.info).toHaveBeenCalledOnce();
  });

  it("keeps the account when the unlink isn't confirmed", async () => {
    vi.mocked(userApi.fetchEaAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    confirm.mockResolvedValue(false);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[1]!.trigger("click");
    await flushPromises();

    expect(userApi.unlinkEaAccount).not.toHaveBeenCalled();
  });
});
