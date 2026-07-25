import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { SubmitButton } from "./SubmitButton";

test("有効なとき、クリックすると onClick が1回発火する", async () => {
  const onClick = vi.fn();
  render(
    <SubmitButton disabled={false} onClick={onClick}>
      推薦する
    </SubmitButton>,
  );

  await userEvent.click(screen.getByTestId("recommendation-submit-button"));

  expect(onClick).toHaveBeenCalledTimes(1);
});

test("disabled のとき、クリックしても onClick は発火しない（@R-20）", async () => {
  const onClick = vi.fn();
  render(
    <SubmitButton disabled={true} onClick={onClick}>
      推薦する
    </SubmitButton>,
  );

  await userEvent.click(screen.getByTestId("recommendation-submit-button"));

  expect(onClick).not.toHaveBeenCalled();
  expect(screen.getByTestId("recommendation-submit-button")).toBeDisabled();
});

test("children をラベルとして描画する", () => {
  render(
    <SubmitButton disabled={false} onClick={vi.fn()}>
      推薦する
    </SubmitButton>,
  );

  expect(screen.getByTestId("recommendation-submit-button")).toHaveTextContent("推薦する");
});
