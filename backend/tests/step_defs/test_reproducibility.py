"""束ね: 推薦の再現性（Rule R-25・R-26・T30）。

Gherkin 原本は `specs/0001-preference-recommendation/acceptance.feature` を**相対参照**する
（`tests.conftest.FEATURE_FILE`）。束ねるのは T30 の担当2件のみで、共通のステップ
（有効な埋め込みインデックス／推薦の要求／連続要求／取得済みの推薦一覧との同一性）は
`conftest.py` にある。ここに置くのは **Rule R-25・R-26 固有のステップ**だけである。

**「同一である」という同値検証は、何も起きていなければ自明に緑になる。** そこで両ステップは
比較の土台そのものを言い切る:

- R-25 の Then は、比較対象が**シナリオの言う回数ぶん実在すること**を先に確かめる。
  応答が0件・1件でも `all(...)` は真になってしまうためである。
- R-26 の Given は、`restart_client` が**別インスタンス**を返し、偽 `SentenceTransformer` の
  **構築回数が増えた**ことを確かめる（＝lifespan が確かに再実行された）。再起動が起きて
  いなければ「再起動をまたいでも同一」は同一プロセス内の再要求に過ぎず、R-26 を
  何も検証しない。この歯止めは Then 側では書けない（Then は比較しかできない）ので、
  再起動を起こす当のステップに置く。
"""

from typing import Final

from httpx2 import Response
from pytest_bdd import given, parsers, scenario, then

from tests.conftest import FEATURE_FILE
from tests.step_defs.seam import (
    RecommendationContext,
    identifiers_of,
    items_of,
    restart_client,
)

_SAME_RESULT_ACROSS_RUNS: Final = (
    r"(?P<times>\d+)回の推薦一覧は識別子の並びも類似度の値もすべて同一である"
)


def _identity(response: Response) -> list[tuple[str, float]]:
    """応答から「識別子の並び」と「類似度の値」の組を取り出す（比較の単位）。"""
    similarities = [item["similarity"] for item in items_of(response)]
    return list(zip(identifiers_of(response), similarities, strict=True))


# --- Given ---------------------------------------------------------------------------------


@given("アプリケーションを再起動している")
def アプリケーションを再起動している(recommendation_context: RecommendationContext) -> None:
    """同じフィクスチャファイルからアプリを起動し直す（R-26 のプロセス再起動）。

    再起動が本当に起きたことを、ここで2点から確かめる。この歯止めが無いと、後続の
    「取得済みの推薦一覧と同一である」は同一プロセス内の再要求を見ているだけになる。
    """
    before = recommendation_context.client
    assert before is not None, "先に「…の推薦一覧を取得済みである」を置くこと"
    constructions_before = recommendation_context.recorder.construction_count

    after = restart_client(recommendation_context)

    assert after is not before
    # 埋め込みモデルのロードは lifespan の中でしか起きない（R-19）。構築回数が増えた
    # ことが、lifespan を実際に走らせ直した動かぬ証拠になる。
    assert recommendation_context.recorder.construction_count == constructions_before + 1


# --- Then ----------------------------------------------------------------------------------


@then(parsers.re(_SAME_RESULT_ACROSS_RUNS))
def 毎回同一の結果である(recommendation_context: RecommendationContext, times: str) -> None:
    """連続要求の**すべて**の応答が、識別子の並びも類似度の値もビット単位で一致する。

    許容誤差での比較にしない（R-25）。類似度は JSON を完全往復した `float` であり、
    決定的な計算からは同じビット列が返るはずである（design.md §6.2）。
    """
    responses = recommendation_context.responses
    assert len(responses) == int(times)
    assert all(response.status_code == 200 for response in responses)

    identities = [_identity(response) for response in responses]
    # 比較対象が空だと、以下の全称判定は何も確かめずに真になる。
    assert identities[0]
    assert all(identity == identities[0] for identity in identities)


# --- 束ね ----------------------------------------------------------------------------------


@scenario(FEATURE_FILE, "同一の好み入力を10回連続で送ると10回とも同一結果になる")
def test_同一入力を10回送ると同一結果になる() -> None:
    """@R-25: 同一プロセス内の連続要求は同一結果である。"""


@scenario(FEATURE_FILE, "プロセス再起動をまたいでも同一結果になる")
def test_再起動をまたいでも同一結果になる() -> None:
    """@R-26: 再起動をまたいでも同一結果である。"""
