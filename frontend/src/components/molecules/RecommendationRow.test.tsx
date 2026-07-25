import { render, screen } from "@testing-library/react";

import { RecommendationRow } from "./RecommendationRow";

test("rank・display_name・種別ラベルを描画する（@R-7）", () => {
  render(<RecommendationRow rank={1} displayName="天海春香" kind="idol" />);

  expect(screen.getByTestId("recommendation-list-item")).toBeInTheDocument();
  expect(screen.getByTestId("recommendation-item-rank-display")).toHaveTextContent("1");
  expect(screen.getByTestId("recommendation-item-name-display")).toHaveTextContent("天海春香");
  expect(screen.getByTestId("recommendation-item-kind-display")).toHaveTextContent("アイドル");
});

test("similarity は props に存在せず、数値が DOM に一切現れない（@R-6・K-UI-2）", () => {
  // props 型に similarity が無いため、そもそも数値類似度を渡せない（型で締め出し）。
  // 万一の混入を検知するため、僅差・負値の代表的な類似度文字列が DOM に無いことを assert する。
  render(<RecommendationRow rank={2} displayName="如月千早" kind="idol" />);

  expect(screen.queryByText(/0\.21/)).toBeNull();
  expect(screen.queryByText(/0\.19/)).toBeNull();
  expect(screen.queryByText(/-0\.12/)).toBeNull();
  // 順位の「2」は表示されるが、小数点を含む類似度らしき数値は現れない。
  expect(screen.queryByText(/\d+\.\d+/)).toBeNull();
});

test("非常に長い display_name・特殊文字でも折返しで全て描画される（@R-11）", () => {
  const longName = "＠春香".repeat(40) + "★☆♪＜＞&";
  render(<RecommendationRow rank={3} displayName={longName} kind="producer" />);

  const nameEl = screen.getByTestId("recommendation-item-name-display");
  expect(nameEl).toHaveTextContent(longName);
  // 折返しユーティリティ（break-words 等）が付与されている
  expect(nameEl.className).toMatch(/break/);
});
