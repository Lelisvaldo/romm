import { describe, expect, it } from "vitest";
import { ref } from "vue";
import { useStoreCopyChoice } from "./index";

describe("useStoreCopyChoice", () => {
  it("shares a game's choice between callers", () => {
    const header = useStoreCopyChoice(1);
    const button = useStoreCopyChoice(1);

    header.choose("gog");

    expect(button.chosen.value).toBe("gog");
  });

  it("keeps each game's choice apart", () => {
    const romId = ref(2);
    const { chosen, choose } = useStoreCopyChoice(romId);
    choose("steam");

    romId.value = 3;

    expect(chosen.value).toBeNull();
  });
});
