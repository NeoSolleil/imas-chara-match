"""好み入力からキャラクターを推薦するユースケース（design.md §7.4）。

入出力は**素の `dataclass`**（Pydantic を使わない。検証は domain と adapters/schemas の役目）。

**処理順序そのものが要件の保証である**。並べ替えてはならない:

1. `Preference.from_raw` — 正規化と長さ判定。失敗なら**推論前**に `DomainError`（R-8〜R-10）。
   「200文字を超える好み入力は推論の前に拒否する」（R-9）は、この呼び出しが先にあることで満たす。
2. `candidates_provider.get()` — 起動時の組み立てで保持された `DomainError` があればここで送出。
   候補データ不備を**推論前**に判明させることで、R-17 の「類似度の計算は1件も行われていない」が
   自明になり、無駄な推論も避けられる。
3. `embedder.embed_preference(preference.value)` — 推論は**ここ1回だけ**（R-18）。
   渡すのは正規化後の値のみで、生の入力は渡さない（R-11）。
4. `candidates.recommend(embedding)` — 整列済みの `Recommendation`（R-1〜R-7・R-13）。

このユースケースは状態を持たない。同じ入力・同じ候補集合からは常に同じ結果が出る（R-25）。
"""

from dataclasses import dataclass

from app.application.candidates_provider import CandidatesProvider
from app.application.embedder import Embedder
from app.domain.preference import Preference
from app.domain.recommendation import Recommendation


@dataclass(frozen=True, slots=True)
class RecommendCharactersInput:
    """ユースケースの入力。**未正規化の生の好み入力**を受け取る。"""

    raw_preference: str


@dataclass(frozen=True, slots=True)
class RecommendCharactersUseCase:
    """好み入力に意味的に近いキャラクターを推薦する。"""

    embedder: Embedder
    candidates_provider: CandidatesProvider

    def execute(self, request: RecommendCharactersInput) -> Recommendation:
        preference = Preference.from_raw(request.raw_preference)
        candidates = self.candidates_provider.get()
        preference_embedding = self.embedder.embed_preference(preference.value)
        return candidates.recommend(preference_embedding)
