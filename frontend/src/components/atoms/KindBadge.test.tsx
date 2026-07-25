import { render, screen } from "@testing-library/react";

import { KindBadge } from "./KindBadge";

test("idol は日本語ラベル『アイドル』で表示される（@R-7・@R-10）", () => {
  render(<KindBadge kind="idol" />);

  expect(screen.getByTestId("recommendation-item-kind-display")).toHaveTextContent("アイドル");
});

test("producer は日本語ラベル『プロデューサー』で表示される（@R-7・@R-10）", () => {
  render(<KindBadge kind="producer" />);

  expect(screen.getByTestId("recommendation-item-kind-display")).toHaveTextContent(
    "プロデューサー",
  );
});

test("idol と producer は区別できる class を持つ（@R-10・色の作り込みは T15）", () => {
  const { getByTestId, unmount } = render(<KindBadge kind="idol" />);
  const idolClass = getByTestId("recommendation-item-kind-display").className;
  unmount();

  render(<KindBadge kind="producer" />);
  const producerClass = screen.getByTestId("recommendation-item-kind-display").className;

  expect(idolClass).not.toBe(producerClass);
});
