import type { RecommendationItem } from "../../lib/recommendationMachine";
import { RecommendationRow } from "../molecules/RecommendationRow";

type Props = {
  items: readonly RecommendationItem[];
};

/**
 * 推薦一覧（Dumb・organism）。`items` を**与えられた順のまま**縦に並べる。
 * UI で再ソート・絞り込みしない（R-5・R-8・R-9）。key は `character_id`。
 * `RecommendationRow` には rank・display_name・character_kind のみ渡す（similarity は渡さない＝R-6）。
 */
export function RecommendationList({ items }: Props) {
  return (
    <ul
      data-testid="recommendation-list"
      className="flex flex-col divide-y divide-muted/20 overflow-hidden rounded-md border border-muted/20 bg-white"
    >
      {items.map((it) => (
        <RecommendationRow
          key={it.character_id}
          rank={it.rank}
          displayName={it.display_name}
          kind={it.character_kind}
        />
      ))}
    </ul>
  );
}
