import { render, screen } from "@testing-library/react";

import type { RecommendationItem } from "../../lib/recommendationMachine";
import { RecommendationList } from "./RecommendationList";

function item(
  overrides: Partial<RecommendationItem> & { character_id: string },
): RecommendationItem {
  return {
    display_name: "名前",
    rank: 1,
    similarity: 0.5,
    character_kind: "idol",
    ...overrides,
  };
}

test("与えられた順のまま縦に並べ、rank 1 が最上部に表示される（@R-5）", () => {
  const items: RecommendationItem[] = [
    item({ character_id: "c1", display_name: "一番", rank: 1 }),
    item({ character_id: "c2", display_name: "二番", rank: 2 }),
    item({ character_id: "c3", display_name: "三番", rank: 3 }),
  ];
  render(<RecommendationList items={items} />);

  const rows = screen.getAllByTestId("recommendation-list-item");
  expect(rows).toHaveLength(3);
  expect(rows[0]).toHaveTextContent("一番");
  expect(
    screen.getAllByTestId("recommendation-item-rank-display").map((el) => el.textContent),
  ).toEqual(["1", "2", "3"]);
});

test("UI で再ソートせず、与えられた配列順のまま描画する（@R-9）", () => {
  // 配列順を rank 昇順にしない（3→1→2）。UI が再ソートしないなら表示も 3→1→2 になる。
  const items: RecommendationItem[] = [
    item({ character_id: "c3", display_name: "三番", rank: 3 }),
    item({ character_id: "c1", display_name: "一番", rank: 1 }),
    item({ character_id: "c2", display_name: "二番", rank: 2 }),
  ];
  render(<RecommendationList items={items} />);

  expect(
    screen.getAllByTestId("recommendation-item-rank-display").map((el) => el.textContent),
  ).toEqual(["3", "1", "2"]);
  expect(
    screen.getAllByTestId("recommendation-item-name-display").map((el) => el.textContent),
  ).toEqual(["三番", "一番", "二番"]);
});

test("返った全14件を欠落も重複もなく描画する（@R-8）", () => {
  const items: RecommendationItem[] = Array.from({ length: 14 }, (_, i) =>
    item({ character_id: `c${i}`, display_name: `キャラ${i}`, rank: i + 1 }),
  );
  render(<RecommendationList items={items} />);

  const rows = screen.getAllByTestId("recommendation-list-item");
  expect(rows).toHaveLength(14);
  const names = screen
    .getAllByTestId("recommendation-item-name-display")
    .map((el) => el.textContent);
  expect(new Set(names).size).toBe(14);
});

test("similarity の数値（僅差・負値）は一覧のどこにも現れない（@R-6）", () => {
  const items: RecommendationItem[] = [
    item({ character_id: "c1", display_name: "僅差A", rank: 1, similarity: 0.21 }),
    item({ character_id: "c2", display_name: "僅差B", rank: 2, similarity: 0.19 }),
    item({ character_id: "c3", display_name: "負値C", rank: 3, similarity: -0.12 }),
  ];
  render(<RecommendationList items={items} />);

  expect(screen.queryByText(/0\.21/)).toBeNull();
  expect(screen.queryByText(/0\.19/)).toBeNull();
  expect(screen.queryByText(/-0\.12/)).toBeNull();
  expect(screen.queryByText(/\d+\.\d+/)).toBeNull();
  // 一方で全件は描画されている（負値の項目も崩れず表示・@R-6）
  expect(screen.getAllByTestId("recommendation-list-item")).toHaveLength(3);
});

test("items が空でも一覧コンテナは描画され例外を投げない", () => {
  render(<RecommendationList items={[]} />);

  expect(screen.getByTestId("recommendation-list")).toBeInTheDocument();
  expect(screen.queryAllByTestId("recommendation-list-item")).toHaveLength(0);
});
