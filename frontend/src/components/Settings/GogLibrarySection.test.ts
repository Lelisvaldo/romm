import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import userApi from "@/services/api/user";
import storeAuth from "@/stores/auth";
import { userFixture } from "@/utils/user.fixtures";
import GogLibrarySection from "./GogLibrarySection.vue";

const confirm = vi.fn();
const open = vi.fn();
const snackbar = { info: vi.fn(), error: vi.fn() };

vi.mock("vue-i18n");
vi.mock("@/services/api/user", () => ({
  default: {
    fetchGogAccount: vi.fn(),
    startGogLogin: vi.fn(),
    linkGogAccount: vi.fn(),
    unlinkGogAccount: vi.fn(),
    syncGogLibrary: vi.fn(),
  },
}));
vi.mock("@/composables/useSnackbar", () => ({ useSnackbar: () => snackbar }));
vi.mock("@/composables/useConfirm", () => ({ useConfirm: () => confirm }));

const ACCOUNT = {
  storefront: "gog",
  username: "lelis",
  owned: 12,
  last_synced_at: "2026-12-06T10:00:00Z",
};

function mountSection() {
  return mount(GogLibrarySection, {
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

describe("GogLibrarySection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal("open", open);
    storeAuth().setCurrentUser(userFixture({ id: 1 }));
  });

  it("opens GOG's sign-in in a new tab", async () => {
    vi.mocked(userApi.fetchGogAccount).mockResolvedValue({
      data: null,
    } as never);
    vi.mocked(userApi.startGogLogin).mockResolvedValue({
      data: { url: "https://auth.gog.com/auth?x=1" },
    } as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[0]!.trigger("click");
    await flushPromises();

    expect(open).toHaveBeenCalledWith(
      "https://auth.gog.com/auth?x=1",
      "_blank",
      "noopener",
    );
  });

  it("links the account from the pasted address", async () => {
    vi.mocked(userApi.fetchGogAccount).mockResolvedValue({
      data: null,
    } as never);
    vi.mocked(userApi.linkGogAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.find("input").setValue("  https://embed.gog.com/x?code=abc ");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(userApi.linkGogAccount).toHaveBeenCalledWith({
      id: 1,
      address: "https://embed.gog.com/x?code=abc",
    });
    expect(wrapper.find("form").exists()).toBe(false);
    expect(snackbar.info).toHaveBeenCalled();
  });

  it("syncs a linked account", async () => {
    vi.mocked(userApi.fetchGogAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    vi.mocked(userApi.syncGogLibrary).mockResolvedValue({} as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[0]!.trigger("click");
    await flushPromises();

    expect(userApi.syncGogLibrary).toHaveBeenCalledWith({ id: 1 });
    expect(snackbar.info).toHaveBeenCalledOnce();
  });

  it("keeps the account when the unlink isn't confirmed", async () => {
    vi.mocked(userApi.fetchGogAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    confirm.mockResolvedValue(false);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[1]!.trigger("click");
    await flushPromises();

    expect(userApi.unlinkGogAccount).not.toHaveBeenCalled();
  });
});
