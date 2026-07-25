import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { RecommendationResponse } from "../../api/recommendations";
import { postRecommendation } from "../../api/recommendations";
import { RecommendationPage } from "./RecommendationPage";

// R-20（応答が返る前の連打で送信が2本出ない）を、構造（disabled）ではなく実挙動で直接検証する。
// 実フック（useRecommendation）を使い、backend 呼び出し（postRecommendation）だけ差し替える。
vi.mock("../../api/recommendations", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/recommendations")>();
  return { ...actual, postRecommendation: vi.fn() };
});

const mockedPost = vi.mocked(postRecommendation);

/** 解決を保留して loading 状態に留めるための遅延プロミス。 */
function deferred<T>(): { promise: Promise<T>; resolve: (value: T) => void } {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

beforeEach(() => {
  mockedPost.mockReset();
});

test("応答が返る前に送信ボタンを連続2回押しても postRecommendation は1回だけ呼ばれる（@R-20）", async () => {
  const pending = deferred<RecommendationResponse>();
  mockedPost.mockReturnValue(pending.promise);
  const user = userEvent.setup();
  render(<RecommendationPage />);

  await user.type(screen.getByTestId("recommendation-preference-input"), "努力家で芯が強い子");
  const button = screen.getByTestId("recommendation-submit-button");

  // 1回目の送信で loading に入り、送信ボタンが無効になる（UI 関門）。
  await user.click(button);
  expect(button).toBeDisabled();

  // 2回目は無効ボタンなので発火しない。応答前の連打でも送信は1本のまま。
  await user.click(button);

  expect(mockedPost).toHaveBeenCalledTimes(1);
});
