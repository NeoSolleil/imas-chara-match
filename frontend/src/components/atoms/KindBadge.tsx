import { characterKindLabel, type CharacterKind } from "../../lib/characterKind";

type Props = {
  kind: CharacterKind;
};

/**
 * キャラクター種別バッジ（Dumb・atom）。`characterKindLabel` で日本語ラベルを表示する（R-7・R-10）。
 * idol/producer で異なる class を付けて視覚区別の骨組みを用意する（色の作り込みは T15）。
 */
export function KindBadge({ kind }: Props) {
  const kindClass = kind === "idol" ? "bg-idol" : "bg-producer";
  return (
    <span
      data-testid="recommendation-item-kind-display"
      className={`inline-block shrink-0 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium text-white ${kindClass}`}
    >
      {characterKindLabel(kind)}
    </span>
  );
}
