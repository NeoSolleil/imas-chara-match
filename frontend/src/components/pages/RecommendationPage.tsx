import { useState } from "react";

import { useRecommendation } from "../../api/useRecommendation";
import { describeFailure } from "../../lib/errorMessage";
import { LoadingIndicator } from "../atoms/LoadingIndicator";
import { ErrorNotice } from "../molecules/ErrorNotice";
import { PreferenceForm } from "../molecules/PreferenceForm";
import { RecommendationList } from "../organisms/RecommendationList";

/**
 * 推薦画面の唯一の Smart（api を import できる唯一の層）。責務は繋ぎ込みのみ:
 * - 入力はローカル state（成功・エラー後もクリアしない＝§7 の入力保持）。
 * - 活性判定 `canSubmit` は trim して空を弾く（R-3）。送信ペイロードは trim しない生値（R-1・R-4）。
 * - 二重送信の主防御は送信ボタンの `disabled`（loading 中・UI 関門）＋フック側の世代カウンタによる
 *   stale 破棄（R-22）。送信ハンドラ先頭の `if (isLoading) return;` はそれに乗る補助で、後続レンダー
 *   以降の送信を弾くのみ（`isLoading` はレンダー捕捉値ゆえ同一フレームの二連打は防げず、そこは disabled
 *   ＋世代破棄が担う）。§2.3 の層分離（R-20＝UI 関門／R-22＝下層の網）に対応（R-20・§2.3）。
 * - 状態分岐で initial / loading / success / error を排他表示。エラーは `describeFailure` の
 *   `placement` で配置を決め、422（inline）は入力欄近く・一覧を出さない（R-12）。error 中は
 *   前回の一覧を出さない（R-25）。
 */
export function RecommendationPage() {
  const { state, submit } = useRecommendation();
  const [value, setValue] = useState("");

  const isLoading = state.status === "loading";
  const canSubmit = value.trim().length > 0 && !isLoading;

  const handleSubmit = () => {
    if (isLoading) return; // 後続レンダー以降の送信を弾く補助（主防御は disabled＋世代 stale 破棄）
    submit(value); // 生値のまま送信（R-1・R-4。trim は活性判定のみ）
  };

  const description = state.status === "error" ? describeFailure(state.failure) : null;

  return (
    <main className="mx-auto flex w-full max-w-2xl flex-col gap-4 p-4 sm:p-6">
      <h1 className="text-2xl font-bold tracking-tight text-text">iMAS Chara Match</h1>

      <PreferenceForm
        value={value}
        onChange={setValue}
        onSubmit={handleSubmit}
        canSubmit={canSubmit}
      />

      {description?.placement === "inline" && (
        <ErrorNotice message={description.message} variant="input" />
      )}

      {state.status === "initial" && (
        <p data-testid="recommendation-initial-display" className="text-muted">
          好きなキャラクター像を入力して推薦してみましょう。まだ推薦は行われていません。
        </p>
      )}

      {state.status === "loading" && <LoadingIndicator />}

      {state.status === "success" && <RecommendationList items={state.items} />}

      {description?.placement === "global" && (
        <ErrorNotice message={description.message} variant="global" />
      )}
    </main>
  );
}
