import { type CharacterKind } from "./characterKind";

/**
 * 推薦項目（recommendation_item）。backend 契約（0001 §5.2）に厳密一致する5項目。
 * この lib が型の唯一の所有者で、api 層は `import type` で参照する（実行時の api→lib 依存を作らない）。
 * `similarity` は契約上存在するが UI では描画しない（R-6。締め出しは表示側 props で行う）。
 */
export type RecommendationItem = {
  character_id: string;
  display_name: string;
  rank: number;
  similarity: number;
  character_kind: CharacterKind;
};

/** 取得失敗の分類（日本語化はしない。文言化は errorMessage.describeFailure の責務）。 */
export type Failure =
  | { kind: "network" } // 到達失敗（R-16）
  | { kind: "http"; status: number } // backend がエラー status を返した（R-12〜R-15）
  | { kind: "malformed" }; // 200 だが本文破損・items 欠落（R-17）

/** UI の4状態。各状態は世代（generation）を持ち、stale 応答破棄の判定に使う。 */
export type State =
  | { status: "initial"; generation: number } // R-23 初期状態
  | { status: "loading"; generation: number } // R-19 送信中
  | { status: "success"; generation: number; items: readonly RecommendationItem[] }
  | { status: "error"; generation: number; failure: Failure };

/** 状態遷移を起こすアクション。RESOLVED/REJECTED は発行時の世代を積む。 */
export type Action =
  | { type: "SUBMIT"; generation: number }
  | { type: "RESOLVED"; generation: number; items: readonly RecommendationItem[] }
  | { type: "REJECTED"; generation: number; failure: Failure };

export const INITIAL_STATE: State = { status: "initial", generation: 0 };

/**
 * 純粋リデューサ（副作用なし）。
 * - SUBMIT: state を loading に丸ごと置換し前回の items/error を破棄する（R-19・R-25）。
 * - RESOLVED/REJECTED: `action.generation === state.generation` のときだけ反映（R-8・R-21・R-24）。
 *   世代不一致（古い応答）は現状態をそのまま返して破棄する（R-22）。
 */
export function reducer(state: State, action: Action): State {
  switch (action.type) {
    case "SUBMIT":
      return { status: "loading", generation: action.generation };
    case "RESOLVED":
      if (action.generation !== state.generation) return state;
      return { status: "success", generation: state.generation, items: action.items };
    case "REJECTED":
      if (action.generation !== state.generation) return state;
      return { status: "error", generation: state.generation, failure: action.failure };
    default: {
      const exhaustive: never = action;
      return exhaustive;
    }
  }
}
