import type { ReactNode } from "react";

type Props = {
  disabled: boolean;
  onClick: () => void;
  children: ReactNode;
};

/**
 * 送信ボタン（Dumb・atom）。活性/非活性は親が `disabled` で制御する。
 * `disabled` 時はネイティブの `<button disabled>` 挙動でクリックが発火しない（R-20 の UI 関門の一部）。
 */
export function SubmitButton({ disabled, onClick, children }: Props) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      data-testid="recommendation-submit-button"
      className="self-start rounded-md bg-primary px-4 py-2 font-medium text-white transition-colors hover:bg-primary/90 disabled:cursor-not-allowed disabled:opacity-50"
    >
      {children}
    </button>
  );
}
