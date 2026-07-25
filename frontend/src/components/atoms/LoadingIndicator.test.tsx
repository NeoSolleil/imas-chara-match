import { render, screen } from "@testing-library/react";

import { LoadingIndicator } from "./LoadingIndicator";

test("ローディング表示が testid 付きで描画される（@R-19）", () => {
  render(<LoadingIndicator />);

  expect(screen.getByTestId("recommendation-loading-display")).toBeInTheDocument();
});
