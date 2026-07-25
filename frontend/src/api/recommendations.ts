/**
 * 推薦エンドポイント（`POST /api/recommendations`）の呼び出し・DTO・翻訳（§5.2）。
 * DTO 型は backend 契約（0001 §5.2/§5.3）に厳密一致する。`fetch` は持たず `apiClient` に委譲。
 * lib の型（`RecommendationItem` / `Failure`）は `import type` で参照し、実行時の api→lib 依存を作らない
 * （`verbatimModuleSyntax`・depcruise 対象外）。
 */
import { ApiError, MALFORMED_STATUS, apiClient } from "./client";
import type { Failure, RecommendationItem } from "../lib/recommendationMachine";

/** 推薦レスポンス本文（200・backend 契約 §5.3）。 */
export type RecommendationResponse = { items: RecommendationItem[] };

/** 5項目そろい各型が正しい推薦項目かを厳密に判定する（K-UI-5・甘くしない）。 */
function isRecommendationItem(raw: unknown): raw is RecommendationItem {
  if (typeof raw !== "object" || raw === null) return false;
  const o = raw as Record<string, unknown>;
  return (
    typeof o.character_id === "string" &&
    typeof o.display_name === "string" &&
    typeof o.rank === "number" &&
    typeof o.similarity === "number" &&
    (o.character_kind === "idol" || o.character_kind === "producer")
  );
}

/**
 * 応答本文が推薦レスポンスの形かを判定する型ガード（R-17）。
 * `items` が配列で各要素が5項目を満たすことを検査する。`any` は使わず `unknown`＋絞り込み。
 */
export function isRecommendationResponse(raw: unknown): raw is RecommendationResponse {
  if (typeof raw !== "object" || raw === null) return false;
  const items = (raw as Record<string, unknown>).items;
  if (!Array.isArray(items)) return false;
  return items.every(isRecommendationItem);
}

/**
 * 好み入力を推薦 API へ送る。入力は **生値のまま** `{ preference }` に載せる
 * （trim も正規化もしない＝R-1・R-4。長さ・空白判定は backend の責務）。
 * 応答が壊れていれば `ApiError(MALFORMED_STATUS)` に落とす（R-17・握りつぶさない）。
 */
export async function postRecommendation(preference: string): Promise<RecommendationResponse> {
  const raw = await apiClient<unknown>("/api/recommendations", {
    method: "POST",
    body: JSON.stringify({ preference }),
  });
  if (!isRecommendationResponse(raw)) {
    throw new ApiError(MALFORMED_STATUS);
  }
  return raw;
}

/**
 * 例外を UI 非依存の `Failure` に翻訳する（日本語化はしない＝lib の `describeFailure` の責務）。
 * - `ApiError.status === 0` → `network`（到達失敗・R-16）
 * - `ApiError.status === MALFORMED_STATUS` → `malformed`（本文破損・R-17）
 * - その他の `ApiError` → `{ http, status }`（R-12〜15）
 * - `ApiError` 以外の未知例外 → 安全側 `malformed`（想定外として汎用文言に落とす・握りつぶさない）
 */
export function toFailure(err: unknown): Failure {
  if (err instanceof ApiError) {
    if (err.status === 0) return { kind: "network" };
    if (err.status === MALFORMED_STATUS) return { kind: "malformed" };
    return { kind: "http", status: err.status };
  }
  return { kind: "malformed" };
}
