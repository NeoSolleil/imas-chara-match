/** エラー案内の配置バリアント。422 は入力欄近く（input）、他は全体（global）。 */
export type ErrorNoticeVariant = "input" | "global";

/**
 * props は日本語 `message` のみ（＋配置 `variant`）。**`code`・英語 message を受け取らない**（R-18）。
 * backend の内部詳細は構造的に渡せない — 表示できるのは固定日本語文言だけ。
 */
type Props = {
  message: string;
  variant?: ErrorNoticeVariant;
};

const TEST_ID: Record<ErrorNoticeVariant, string> = {
  input: "recommendation-input-error-message",
  global: "recommendation-error-message",
};

/**
 * 日本語エラー文言の表示（Dumb・molecule）。配置は page が `variant` で選ぶ:
 * `input`（422）は入力欄近く、`global`（既定）は全体（503/504/500/通信断/破損）。
 */
export function ErrorNotice({ message, variant = "global" }: Props) {
  return (
    <p
      data-testid={TEST_ID[variant]}
      className="rounded-md bg-danger-surface px-3 py-2 text-sm text-danger"
      role="alert"
    >
      {message}
    </p>
  );
}
