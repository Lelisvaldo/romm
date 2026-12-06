import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import userApi from "@/services/api/user";
import storeAuth from "@/stores/auth";
import { userFixture } from "@/utils/user.fixtures";
import EpicLibrarySection from "./EpicLibrarySection.vue";

const confirm = vi.fn();
const open = vi.fn();
const snackbar = { info: vi.fn(), error: vi.fn() };

vi.mock("vue-i18n");
vi.mock("@/services/api/user", () => ({
  default: {
    fetchEpicAccount: vi.fn(),
    startEpicLogin: vi.fn(),
    linkEpicAccount: vi.fn(),
    unlinkEpicAccount: vi.fn(),
    syncEpicLibrary: vi.fn(),
  },
}));
vi.mock("@/composables/useSnackbar", () => ({ useSnackbar: () => snackbar }));
vi.mock("@/composables/useConfirm", () => ({ useConfirm: () => confirm }));

const ACCOUNT = {
  storefront: "epic",
  username: "lelis",
  owned: 12,
  last_synced_at: "2026-12-06T10:00:00Z",
};

function mountSection() {
  return mount(EpicLibrarySection, {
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

describe("EpicLibrarySection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal("open", open);
    storeAuth().setCurrentUser(userFixture({ id: 1 }));
  });

  it("opens Epic's sign-in in a new tab", async () => {
    vi.mocked(userApi.fetchEpicAccount).mockResolvedValue({
      data: null,
    } as never);
    vi.mocked(userApi.startEpicLogin).mockResolvedValue({
      data: { url: "https://www.epicgames.com/id/login?x=1" },
    } as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[0]!.trigger("click");
    await flushPromises();

    expect(open).toHaveBeenCalledWith(
      "https://www.epicgames.com/id/login?x=1",
      "_blank",
      "noopener",
    );
  });

  it("links the account from the pasted text", async () => {
    vi.mocked(userApi.fetchEpicAccount).mockResolvedValue({
      data: null,
    } as never);
    vi.mocked(userApi.linkEpicAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.find("input").setValue('  {"authorizationCode":"abc"} ');
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(userApi.linkEpicAccount).toHaveBeenCalledWith({
      id: 1,
      code: '{"authorizationCode":"abc"}',
    });
    expect(wrapper.find("form").exists()).toBe(false);
    expect(snackbar.info).toHaveBeenCalled();
  });

  it("syncs a linked account", async () => {
    vi.mocked(userApi.fetchEpicAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    vi.mocked(userApi.syncEpicLibrary).mockResolvedValue({} as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[0]!.trigger("click");
    await flushPromises();

    expect(userApi.syncEpicLibrary).toHaveBeenCalledWith({ id: 1 });
    expect(snackbar.info).toHaveBeenCalledOnce();
  });

  it("keeps the account when the unlink isn't confirmed", async () => {
    vi.mocked(userApi.fetchEpicAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    confirm.mockResolvedValue(false);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[1]!.trigger("click");
    await flushPromises();

    expect(userApi.unlinkEpicAccount).not.toHaveBeenCalled();
  });
});
