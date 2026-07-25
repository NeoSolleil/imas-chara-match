import { SubmitButton } from "../atoms/SubmitButton";

type Props = {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  canSubmit: boolean;
};

const PLACEHOLDER =
  "例）努力家で不器用だけど芯が強い子／明るくて場を和ませてくれる人 …好きなキャラクター像を自由に書いてください";

/**
 * 好み入力フォーム（Dumb・molecule）。値・活性・送信は親（Smart）から props で受ける。
 * textarea に自然文のプレースホルダを示し、選択肢一覧は提示しない（R-2）。
 * 送信はボタンのみ（textarea の Enter は改行）。活性判定 `canSubmit` を `SubmitButton.disabled` に渡す。
 */
export function PreferenceForm({ value, onChange, onSubmit, canSubmit }: Props) {
  return (
    <div className="flex flex-col gap-2">
      <textarea
        data-testid="recommendation-preference-input"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={PLACEHOLDER}
        rows={4}
        className="w-full resize-y rounded-md border border-muted bg-white p-3 text-text placeholder:text-muted focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
      />
      <SubmitButton disabled={!canSubmit} onClick={onSubmit}>
        推薦する
      </SubmitButton>
    </div>
  );
}
