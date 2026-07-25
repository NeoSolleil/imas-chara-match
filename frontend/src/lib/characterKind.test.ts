import { characterKindLabel } from "./characterKind";

test("idol は日本語ラベル『アイドル』に写像される（@R-7・@R-10）", () => {
  expect(characterKindLabel("idol")).toBe("アイドル");
});

test("producer は日本語ラベル『プロデューサー』に写像される（@R-7・@R-10）", () => {
  expect(characterKindLabel("producer")).toBe("プロデューサー");
});
