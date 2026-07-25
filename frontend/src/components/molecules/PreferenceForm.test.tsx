import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { PreferenceForm } from "./PreferenceForm";

test("入力欄は自由記述だと分かるプレースホルダを示し、選択肢一覧は出さない（@R-2）", () => {
  render(<PreferenceForm value="" onChange={vi.fn()} onSubmit={vi.fn()} canSubmit={false} />);

  const input = screen.getByTestId("recommendation-preference-input");
  // textarea であり、自然文のプレースホルダを持つ（空でない）
  expect(input.tagName).toBe("TEXTAREA");
  expect(input.getAttribute("placeholder")).toBeTruthy();
  // 選択肢（listbox / select / option）を提示しない
  expect(screen.queryByRole("listbox")).toBeNull();
  expect(screen.queryByRole("combobox")).toBeNull();
  expect(screen.queryByRole("option")).toBeNull();
});

test("入力すると onChange に入力値が渡る", async () => {
  const onChange = vi.fn();
  render(<PreferenceForm value="" onChange={onChange} onSubmit={vi.fn()} canSubmit={false} />);

  await userEvent.type(screen.getByTestId("recommendation-preference-input"), "芯");

  expect(onChange).toHaveBeenCalled();
  expect(typeof onChange.mock.calls[0][0]).toBe("string");
});

test("canSubmit=false のとき送信ボタンは無効（@R-3 の骨組み）", () => {
  render(<PreferenceForm value="" onChange={vi.fn()} onSubmit={vi.fn()} canSubmit={false} />);

  expect(screen.getByTestId("recommendation-submit-button")).toBeDisabled();
});

test("canSubmit=true のとき送信ボタンを押すと onSubmit が発火する", async () => {
  const onSubmit = vi.fn();
  render(
    <PreferenceForm
      value="努力家で不器用だけど芯が強い子"
      onChange={vi.fn()}
      onSubmit={onSubmit}
      canSubmit={true}
    />,
  );

  await userEvent.click(screen.getByTestId("recommendation-submit-button"));

  expect(onSubmit).toHaveBeenCalledTimes(1);
});
