"""束ね: 意味的に無関係な入力の受理（Rule R-13・T26）。

Gherkin 原本は `specs/0001-preference-recommendation/acceptance.feature` を**相対参照**する。

**この Rule の本質は「閾値による除外・フィルタが存在しないこと」である。**
類似度が軒並み低くても（0.05 以下）、負値であっても（-0.10 以下）、
14人全員が順位付きで返る（design.md §3.6:「負値もそのまま保持し、除外も閾値判定もしない」）。

そのため、ここでの見張りは2段構えにしてある。

1. Given は上限を宣言し、`descending_similarities` で候補側の類似度を作る。
2. **シナリオ終了時に、実際の応答の類似度が本当に上限以下だったかを検証する**
   （`_CeilingGuard`）。これが無いと、Given が候補へ届いていなくても
   「14件返る」「順位が連番」は既定の候補のまま緑になり、シナリオが空回りする。
   つまり「低い／負の類似度でも除外されない」という主張が検証されなくなる。

上限との比較は境界で等しくなる（`descending_similarities` の先頭は上限ちょうど）ため、
論点 O3 の方針どおり `math.isclose(rel_tol=1e-9)` を許容誤差に用いる。
"""

from collections.abc import Iterator
from typing import Final

import pytest
from pytest_bdd import given, parsers, scenario, then

from tests.conftest import FEATURE_FILE
from tests.step_defs.seam import RecommendationContext
from tests.support.candidates import descending_similarities
from tests.support.vectors import is_similarity_close

# 「すべてのキャラクターの類似度が 0.05 以下」「…が -0.10 以下」の両方を1文で受ける。
_ALL_SIMILARITIES_AT_MOST_PATTERN: Final = (
    r"すべてのキャラクターの類似度が (?P<ceiling>-?\d+(?:\.\d+)?) 以下になる埋め込みが置かれている"
)


class _CeilingGuard:
    """Given が宣言した上限を、シナリオ終了時に**実際の応答**で検証する見張り。"""

    def __init__(self, context: RecommendationContext) -> None:
        self._context = context
        self._ceiling: float | None = None

    def declare(self, ceiling: float) -> None:
        self._ceiling = ceiling

    def verify(self) -> None:
        if self._ceiling is None or not self._context.responses:
            return
        # 上限を宣言したシナリオは推薦一覧が返る前提である。非200 で `items` を読むと
        # teardown が `KeyError` で崩れるので、ここで前提そのものを言い切る。
        assert self._context.response.status_code == 200, (
            "上限を宣言したシナリオで推薦一覧が返っていない"
        )
        similarities = [float(item["similarity"]) for item in self._context.items]

        assert similarities, "上限を宣言したシナリオで推薦一覧が空である"
        assert all(_at_most(value, self._ceiling) for value in similarities), (
            f"応答の類似度が宣言した上限 {self._ceiling} を超えている: {similarities}"
        )


def _at_most(value: float, ceiling: float) -> bool:
    """`value <= ceiling`（境界は O3 の相対許容誤差で等しいとみなす）。

    許容誤差は `tests.support.vectors` の1箇所（O3 の決定）に従う。ここで再定義しない。
    """
    return value <= ceiling or is_similarity_close(value, ceiling)


@pytest.fixture
def ceiling_guard(recommendation_context: RecommendationContext) -> Iterator[_CeilingGuard]:
    guard = _CeilingGuard(recommendation_context)
    yield guard
    guard.verify()


# --- Rule 固有のステップ ----------------------------------------------------------------------


@given(parsers.re(_ALL_SIMILARITIES_AT_MOST_PATTERN))
def すべての類似度が上限以下である(
    recommendation_context: RecommendationContext,
    ceiling_guard: _CeilingGuard,
    ceiling: str,
) -> None:
    """全キャラクターを上限以下の**相異なる**類似度で埋める（順位が一意に定まる形）。"""
    limit = float(ceiling)
    recommendation_context.similarity_overrides = descending_similarities(limit)
    ceiling_guard.declare(limit)


@then("推薦一覧の1位の類似度は負値である")
def 一位の類似度は負値である(recommendation_context: RecommendationContext) -> None:
    """最上位ですら負値のまま返る（0 やゼロ方向への丸めをしていない）。"""
    assert float(recommendation_context.items[0]["similarity"]) < 0.0


# --- 束ね -------------------------------------------------------------------------------------


@scenario(FEATURE_FILE, "意味的に無関係な好み入力でも順位付きの一覧が返る")
def test_意味的に無関係な好み入力でも順位付きの一覧が返る() -> None:
    """@R-13: 類似度が軒並み低くても閾値で除外せず、14件を順位付きで返す。"""


@scenario(FEATURE_FILE, "最上位の類似度が負値でも負値のまま降順で返る")
def test_最上位の類似度が負値でも負値のまま降順で返る() -> None:
    """@R-13: 負値もそのまま保持し、降順で14件返す。"""
