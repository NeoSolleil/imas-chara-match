import { useCallback, useReducer, useRef } from "react";

import { INITIAL_STATE, reducer, type State } from "../lib/recommendationMachine";
import { postRecommendation, toFailure } from "./recommendations";

/** 取得フックの公開インターフェース（状態と送信トリガーのみ）。 */
export type UseRecommendation = {
  state: State;
  submit: (preference: string) => void;
};

/**
 * 推薦の取得フック（§4.2）。**薄く保つ**：判定は全て純粋リデューサ側に閉じ、ここは
 * 副作用（POST）の起動と world→Action の翻訳だけを行う。
 *
 * stale 破棄（R-22）は `useRef` の単調増加カウンタ `genRef` で担保する。`submit` のたびに
 * `++generation` を捕捉して `SUBMIT` に積み、応答（成功/失敗）も同じ `generation` を積んで
 * ディスパッチする。リデューサが世代一致のときだけ反映し、古い応答は破棄する。
 * 二重送信の抑止（R-20）はここでは行わない（UI 関門＝page の同期ガード＋ボタン無効の責務）。
 */
export function useRecommendation(): UseRecommendation {
  const [state, dispatch] = useReducer(reducer, INITIAL_STATE);
  const genRef = useRef(0);

  const submit = useCallback((preference: string) => {
    const generation = ++genRef.current;
    dispatch({ type: "SUBMIT", generation });
    postRecommendation(preference)
      .then((res) => dispatch({ type: "RESOLVED", generation, items: res.items }))
      .catch((err: unknown) => dispatch({ type: "REJECTED", generation, failure: toFailure(err) }));
  }, []);

  return { state, submit };
}
