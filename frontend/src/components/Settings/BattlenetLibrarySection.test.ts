import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import userApi from "@/services/api/user";
import storeAuth from "@/stores/auth";
import { userFixture } from "@/utils/user.fixtures";
import BattlenetLibrarySection from "./BattlenetLibrarySection.vue";

const confirm = vi.fn();
const open = vi.fn();
const snackbar = { info: vi.fn(), error: vi.fn() };

vi.mock("vue-i18n");
vi.mock("@/services/api/user", () => ({
  default: {
    fetchBattlenetAccount: vi.fn(),
    linkBattlenetAccount: vi.fn(),
    unlinkBattlenetAccount: vi.fn(),
    syncBattlenetLibrary: vi.fn(),
  },
}));
vi.mock("@/composables/useSnackbar", () => ({ useSnackbar: () => snackbar }));
vi.mock("@/composables/useConfirm", () => ({ useConfirm: () => confirm }));

const ACCOUNT = {
  storefront: "battlenet",
  username: "lelis",
  owned: 12,
  last_synced_at: "2026-12-06T10:00:00Z",
};

function mountSection() {
  return mount(BattlenetLibrarySection, {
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

describe("BattlenetLibrarySection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal("open", open);
    storeAuth().setCurrentUser(userFixture({ id: 1 }));
  });

  it("opens the account site and the game list in new tabs", async () => {
    vi.mocked(userApi.fetchBattlenetAccount).mockResolvedValue({
      data: null,
    } as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[0]!.trigger("click");
    await wrapper.findAll("button")[1]!.trigger("click");

    expect(open).toHaveBeenNthCalledWith(
      1,
      "https://account.battle.net/",
      "_blank",
      "noopener",
    );
    expect(open).toHaveBeenNthCalledWith(
      2,
      "https://account.battle.net/api/games-and-subs",
      "_blank",
      "noopener",
    );
  });

  it("links the account from the pasted cookie", async () => {
    vi.mocked(userApi.fetchBattlenetAccount).mockResolvedValue({
      data: null,
    } as never);
    vi.mocked(userApi.linkBattlenetAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.find("input").setValue("  EU-0123456789abcdef-123456 ");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(userApi.linkBattlenetAccount).toHaveBeenCalledWith({
      id: 1,
      pasted: "EU-0123456789abcdef-123456",
    });
    expect(wrapper.find("form").exists()).toBe(false);
    expect(snackbar.info).toHaveBeenCalled();
  });

  it("syncs a linked account", async () => {
    vi.mocked(userApi.fetchBattlenetAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    vi.mocked(userApi.syncBattlenetLibrary).mockResolvedValue({} as never);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[0]!.trigger("click");
    await flushPromises();

    expect(userApi.syncBattlenetLibrary).toHaveBeenCalledWith({ id: 1 });
    expect(snackbar.info).toHaveBeenCalledOnce();
  });

  it("keeps the account when the unlink isn't confirmed", async () => {
    vi.mocked(userApi.fetchBattlenetAccount).mockResolvedValue({
      data: ACCOUNT,
    } as never);
    confirm.mockResolvedValue(false);
    const wrapper = mountSection();
    await flushPromises();

    await wrapper.findAll("button")[1]!.trigger("click");
    await flushPromises();

    expect(userApi.unlinkBattlenetAccount).not.toHaveBeenCalled();
  });
});
