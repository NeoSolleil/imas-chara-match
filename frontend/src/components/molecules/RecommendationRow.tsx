import type { CharacterKind } from "../../lib/characterKind";
import { KindBadge } from "../atoms/KindBadge";

/**
 * props は rank・displayName・kind の3つだけ。**`similarity` を型として受け取らない**（K-UI-2・R-6）。
 * 存在しないものは描画されない — 類似度の数値は構造的に出せない。
 */
type Props = {
  rank: number;
  displayName: string;
  kind: CharacterKind;
};

/** 推薦1件（Dumb・molecule）。順位・表示名・種別を描画する。名前は折返しで全表示（R-11）。 */
export function RecommendationRow({ rank, displayName, kind }: Props) {
  return (
    <li data-testid="recommendation-list-item" className="flex items-center gap-3 px-3 py-2.5">
      <span
        data-testid="recommendation-item-rank-display"
        className="w-8 shrink-0 text-right font-semibold tabular-nums text-muted"
      >
        {rank}
      </span>
      <span
        data-testid="recommendation-item-name-display"
        className="min-w-0 flex-1 break-words text-text"
      >
        {displayName}
      </span>
      <KindBadge kind={kind} />
    </li>
  );
}
