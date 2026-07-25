import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { useRecommendation } from "../../api/useRecommendation";
import type { RecommendationItem } from "../../lib/recommendationMachine";
import type { State } from "../../lib/recommendationMachine";
import { RecommendationPage } from "./RecommendationPage";

// フックを差し替え、注入した state → 表示切替の繋ぎ込み責務のみを検証する（G-T4=(a): 素で render）。
vi.mock("../../api/useRecommendation");

const mockedUse = vi.mocked(useRecommendation);

/** 指定した state を返すようフックをスタブし、submit スパイを返す。 */
function stubHook(state: State): ReturnType<typeof vi.fn> {
  const submit = vi.fn();
  mockedUse.mockReturnValue({ state, submit });
  return submit;
}

function items(...names: readonly string[]): readonly RecommendationItem[] {
  return names.map((name, i) => ({
    character_id: name,
    display_name: name,
    rank: i + 1,
    similarity: 0.4,
    character_kind: "idol",
  }));
}

const INITIAL: State = { status: "initial", generation: 0 };

beforeEach(() => {
  mockedUse.mockReset();
});

test("初回表示は初期状態と分かる表示が出て、一覧もエラーも出ない（@R-23）", () => {
  stubHook(INITIAL);
  render(<RecommendationPage />);

  expect(screen.getByTestId("recommendation-initial-display")).toBeInTheDocument();
  expect(screen.queryByTestId("recommendation-list")).toBeNull();
  expect(screen.queryByTestId("recommendation-error-message")).toBeNull();
  expect(screen.queryByTestId("recommendation-input-error-message")).toBeNull();
});

test("送信中はローディングのみ表示し、一覧もエラーも出さない（@R-19）", () => {
  stubHook({ status: "loading", generation: 1 });
  render(<RecommendationPage />);

  expect(screen.getByTestId("recommendation-loading-display")).toBeInTheDocument();
  expect(screen.queryByTestId("recommendation-list")).toBeNull();
  expect(screen.queryByTestId("recommendation-error-message")).toBeNull();
  expect(screen.queryByTestId("recommendation-initial-display")).toBeNull();
});

test("成功状態では推薦一覧を表示する（@R-1 の繋ぎ込み）", () => {
  stubHook({ status: "success", generation: 1, items: items("天海春香", "如月千早") });
  render(<RecommendationPage />);

  expect(screen.getByTestId("recommendation-list")).toBeInTheDocument();
  expect(screen.getAllByTestId("recommendation-list-item")).toHaveLength(2);
  expect(screen.queryByTestId("recommendation-loading-display")).toBeNull();
  expect(screen.queryByTestId("recommendation-error-message")).toBeNull();
});

test("空入力では送信ボタンが無効で submit を呼ばない（@R-3）", async () => {
  const submit = stubHook(INITIAL);
  render(<RecommendationPage />);

  const button = screen.getByTestId("recommendation-submit-button");
  expect(button).toBeDisabled();
  await userEvent.click(button);
  expect(submit).not.toHaveBeenCalled();
});

test("前後空白を除くと0文字の入力では送信ボタンは無効のまま（@R-3）", async () => {
  stubHook(INITIAL);
  render(<RecommendationPage />);

  await userEvent.type(screen.getByTestId("recommendation-preference-input"), "   ");
  expect(screen.getByTestId("recommendation-submit-button")).toBeDisabled();
});

test("有効な入力を送信すると、trim しない生値で submit が呼ばれる（@R-1・@R-4）", async () => {
  const submit = stubHook(INITIAL);
  render(<RecommendationPage />);

  const raw = "  努力家で不器用だけど芯が強い子  ";
  await userEvent.type(screen.getByTestId("recommendation-preference-input"), raw);
  await userEvent.click(screen.getByTestId("recommendation-submit-button"));

  expect(submit).toHaveBeenCalledTimes(1);
  expect(submit).toHaveBeenCalledWith(raw);
});

test("送信中は送信ボタンが無効で、押しても submit を呼ばない（@R-20 の UI 関門）", async () => {
  const submit = stubHook({ status: "loading", generation: 1 });
  render(<RecommendationPage />);

  const button = screen.getByTestId("recommendation-submit-button");
  expect(button).toBeDisabled();
  await userEvent.click(button);
  expect(submit).not.toHaveBeenCalled();
});

test("422 は入力欄近くの案内を出し、推薦一覧は表示しない（@R-12）", () => {
  stubHook({ status: "error", generation: 1, failure: { kind: "http", status: 422 } });
  render(<RecommendationPage />);

  const notice = screen.getByTestId("recommendation-input-error-message");
  expect(notice).toBeInTheDocument();
  expect(notice.textContent ?? "").not.toBe("");
  // 422 は入力欄近く：全体エラーではなく入力エラー testid で、一覧は出さない。
  expect(screen.queryByTestId("recommendation-error-message")).toBeNull();
  expect(screen.queryByTestId("recommendation-list")).toBeNull();
});

test("503 など 422 以外のエラーは全体エラーとして表示する（@R-13〜16 の配置）", () => {
  stubHook({ status: "error", generation: 1, failure: { kind: "http", status: 503 } });
  render(<RecommendationPage />);

  expect(screen.getByTestId("recommendation-error-message")).toBeInTheDocument();
  expect(screen.queryByTestId("recommendation-input-error-message")).toBeNull();
  expect(screen.queryByTestId("recommendation-list")).toBeNull();
});

test("エラー→成功に切り替わるとエラーが消え一覧が出る（@R-24）", () => {
  stubHook({ status: "error", generation: 1, failure: { kind: "http", status: 500 } });
  const { rerender } = render(<RecommendationPage />);
  expect(screen.getByTestId("recommendation-error-message")).toBeInTheDocument();

  mockedUse.mockReturnValue({
    state: { status: "success", generation: 2, items: items("天海春香") },
    submit: vi.fn(),
  });
  rerender(<RecommendationPage />);

  expect(screen.queryByTestId("recommendation-error-message")).toBeNull();
  expect(screen.getByTestId("recommendation-list")).toBeInTheDocument();
});

test("成功→422 に戻ると前回の一覧が消え、入力欄近くの案内が出る（@R-25）", () => {
  stubHook({ status: "success", generation: 1, items: items("天海春香") });
  const { rerender } = render(<RecommendationPage />);
  expect(screen.getByTestId("recommendation-list")).toBeInTheDocument();

  mockedUse.mockReturnValue({
    state: { status: "error", generation: 2, failure: { kind: "http", status: 422 } },
    submit: vi.fn(),
  });
  rerender(<RecommendationPage />);

  expect(screen.queryByTestId("recommendation-list")).toBeNull();
  expect(screen.getByTestId("recommendation-input-error-message")).toBeInTheDocument();
});
