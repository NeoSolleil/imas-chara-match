import { render, screen } from "@testing-library/react";

import { ErrorNotice } from "./ErrorNotice";

test("message（日本語）のみを表示する（@R-18）", () => {
  const message = "通信に失敗しました。接続をご確認のうえ再度お試しください。";
  render(<ErrorNotice message={message} />);

  expect(screen.getByText(message)).toBeInTheDocument();
});

test("variant 未指定（既定）は全体エラー testid で描画される", () => {
  render(<ErrorNotice message="想定外のエラーが発生しました。" />);

  expect(screen.getByTestId("recommendation-error-message")).toBeInTheDocument();
  expect(screen.queryByTestId("recommendation-input-error-message")).toBeNull();
});

test("variant='input'（422）は入力欄近くのエラー testid で描画される（@R-12）", () => {
  render(<ErrorNotice message="入力内容をご確認ください。" variant="input" />);

  expect(screen.getByTestId("recommendation-input-error-message")).toBeInTheDocument();
  expect(screen.queryByTestId("recommendation-error-message")).toBeNull();
});
