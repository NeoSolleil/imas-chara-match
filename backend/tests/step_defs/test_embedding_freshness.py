"""束ね: 事前計算した埋め込みの鮮度検証（Rule R-16〜R-19・T28）。

Gherkin 原本は `specs/0001-preference-recommendation/acceptance.feature` を**相対参照**する
（`tests.conftest.FEATURE_FILE`）。束ねるのは T28 が担当する4シナリオのみで、
共通のステップ（有効な埋め込みインデックス／推薦の要求／取得済みの推薦一覧／推薦一覧は返らない）は
`conftest.py` にある。ここに置くのは **Rule R-16〜R-19 固有のステップ**だけである。

この Rule は「保存済みの埋め込みが現在の設定と食い違っていないか」を扱う。
検証の力点はシナリオごとに異なる。

- R-16: インデックスの `embedding_model_id` が設定と異なると 503（`EMBEDDING_MODEL_ID_MISMATCH`）。
- R-17: 次元が混在すると**類似度を1件も計算しないまま** 503（`EMBEDDING_DIMENSION_MISMATCH`）。
- R-18: 2回目の要求で走る推論は**好み入力の1回だけ**（候補側の埋め込みを再計算しない）。
- R-19: 埋め込みモデルのロードは起動時の1回のみ（`SentenceTransformer` の**構築回数**で観測・O4）。

**「503 だから緑」で済ませない。** R-16・R-17 はどちらも 503 なので、不備の注入がファイルへ
届いていなくても別の理由の 503 で緑になりうる。両者の Then は期待する `ErrorCode` まで
言い切る（共通ステップ `推薦一覧は返らない` は「成功応答でない」ことだけを見る、という分担）。

**R-17 の計数は Given で仕掛ける。** 次元の混在は**起動時**（インデックス読み込み時の
`EmbeddingIndex` の不変条件）で露見し、最初の When の中で失敗が確定する。When より後に
パッチを当てたのでは「計算されなかったこと」を観測できない。
"""

from collections.abc import Callable
from typing import Final

import pytest
from pytest_bdd import given, parsers, scenario, then

from app.domain import candidates as candidates_module
from app.domain.embedding import Embedding, Similarity
from app.domain.errors import ErrorCode
from tests.conftest import FEATURE_FILE
from tests.step_defs.conftest import assert_error_body
from tests.step_defs.seam import RecommendationContext, start_client
from tests.support.candidates import DEFAULT_MODEL_ID

# インデックス側にだけ書き込む「古い」モデル識別子（K1 の取り違えそのもの）。
# 設定側（`Settings.embedding_model_id`）は既定のまま動かさない。
_STALE_MODEL_ID: Final = "cl-nagoya/ruri-v3-pt-30m"

_MIXED_DIMENSIONS_PATTERN: Final = (
    r"埋め込みインデックスに (?P<declared>\d+) 次元と (?P<odd>\d+) 次元の埋め込みが混在している"
)
_REQUEST_INFERENCE_COUNT_PATTERN: Final = (
    r"(?P<ordinal>\d+)回目の要求における埋め込み器の推論回数は(?P<expected>\d+)回である"
)
_MODEL_LOAD_COUNT_PATTERN: Final = r"埋め込みモデルのロード回数は(?P<expected>\d+)回である"


class SimilarityCallCounter:
    """`cosine_similarity` の呼び出し回数を数える差し替え（R-17 の観測点）。

    **本物へ委譲する**。数えるためだけに振る舞いを変えると、パッチが当たったまま
    別の経路が通ったときに、計数ではなく壊れた計算で結果が変わってしまう。
    """

    def __init__(self, delegate: Callable[[Embedding, Embedding], Similarity]) -> None:
        self._delegate = delegate
        self.count = 0

    def __call__(self, a: Embedding, b: Embedding) -> Similarity:
        self.count += 1
        return self._delegate(a, b)


@pytest.fixture
def similarity_calls() -> SimilarityCallCounter:
    """本物の `cosine_similarity` を包む計数器（差し替えは Given が行う）。"""
    return SimilarityCallCounter(candidates_module.cosine_similarity)


# --- 束ね ---------------------------------------------------------------------------------


@scenario(FEATURE_FILE, "保存済み埋め込みのモデル識別子が設定と異なると失敗する")
def test_保存済み埋め込みのモデル識別子が設定と異なると失敗する() -> None:
    """@R-16: インデックスのモデル識別子が設定と食い違うと失敗する。"""


@scenario(FEATURE_FILE, "埋め込みの次元が混在すると類似度計算の前に失敗する")
def test_埋め込みの次元が混在すると類似度計算の前に失敗する() -> None:
    """@R-17: 次元の混在は類似度計算より前に検出される。"""


@scenario(FEATURE_FILE, "2回目のリクエストでキャラクター側の埋め込みを再計算しない")
def test_2回目のリクエストで候補側の埋め込みを再計算しない() -> None:
    """@R-18: 2回目の要求の推論は好み入力の1回だけである。"""


@scenario(FEATURE_FILE, "埋め込みモデルのロードは起動時の1回のみ行われる")
def test_埋め込みモデルのロードは起動時の1回のみ行われる() -> None:
    """@R-19: モデルのロードは起動時の1回のみである。"""


# --- Given ---------------------------------------------------------------------------------


@given("埋め込みインデックスに記録されたモデル識別子が現在の設定と異なる")
def モデル識別子が設定と異なる(recommendation_context: RecommendationContext) -> None:
    """インデックス側の識別子だけを既定からずらす（R-16）。

    設定側は既定のままである。期待値を一緒に動かすと照合そのものが空回りする。
    """
    recommendation_context.index_model_id = _STALE_MODEL_ID


@given(parsers.re(_MIXED_DIMENSIONS_PATTERN))
def 次元が混在している(
    recommendation_context: RecommendationContext,
    similarity_calls: SimilarityCallCounter,
    declared: str,
    odd: str,
) -> None:
    """宣言次元と異なる次元の埋め込みを1件だけ混ぜ、同時に計数を仕掛ける（R-17）。

    パッチをここで当てるのは、失敗が**起動時**に確定するからである（モジュール冒頭の説明）。
    """
    recommendation_context.index_dimension = int(declared)
    recommendation_context.odd_dimension = int(odd)
    recommendation_context.monkeypatch.setattr(
        candidates_module, "cosine_similarity", similarity_calls
    )


@given("アプリケーションが起動している")
def アプリケーションが起動している(recommendation_context: RecommendationContext) -> None:
    """lifespan を実際に走らせて起動する（R-19 の「起動時」を作る）。

    ここで起動しておくことが要点である。後続の When も未起動なら起動するが、
    それでは「ロードが要求とは別の出来事である」ことをシナリオが表現できない。
    """
    start_client(recommendation_context)


# --- Then ----------------------------------------------------------------------------------


@then("モデル識別子の不一致を示す失敗が返る")
def モデル識別子の不一致を示す失敗が返る(recommendation_context: RecommendationContext) -> None:
    """`EMBEDDING_MODEL_ID_MISMATCH` であることまで言い切る（R-16）。

    メッセージには設定値と保存値の**両方**が現れる（どちらが古いのかを運用が判断できる）。
    """
    body = assert_error_body(recommendation_context, ErrorCode.EMBEDDING_MODEL_ID_MISMATCH)
    assert recommendation_context.index_model_id != DEFAULT_MODEL_ID, (
        "インデックス側の識別子をずらしていない（Given が届いていない）"
    )

    message: str = body["message"]
    assert DEFAULT_MODEL_ID in message
    assert recommendation_context.index_model_id in message


@then("次元の不整合を示す失敗が返る")
def 次元の不整合を示す失敗が返る(recommendation_context: RecommendationContext) -> None:
    """`EMBEDDING_DIMENSION_MISMATCH` であることまで言い切る（R-17）。"""
    assert_error_body(recommendation_context, ErrorCode.EMBEDDING_DIMENSION_MISMATCH)

    assert recommendation_context.odd_dimension is not None, (
        "別次元の埋め込みを混ぜていない（Given が届いていない）"
    )


@then("類似度の計算は1件も行われていない")
def 類似度の計算は1件も行われていない(
    recommendation_context: RecommendationContext, similarity_calls: SimilarityCallCounter
) -> None:
    """`cosine_similarity` が1度も呼ばれていないこと（R-17）。

    **パッチが当たっていることを先に確かめる。** 当たっていなければ「呼び出し回数0」は
    自明に成立し、この Then は何も検証していないことになる。`recommend` は
    `candidates` モジュールのグローバル名を呼ぶので、その名前が計数器に結び付いていれば
    計算経路は必ずここを通る。
    """
    assert candidates_module.cosine_similarity is similarity_calls, (
        "`recommend` が呼ぶ名前に計数器が結び付いていない（パッチが当たっていない）"
    )

    assert similarity_calls.count == 0


@then(parsers.re(_REQUEST_INFERENCE_COUNT_PATTERN))
def 指定回目の推論回数が期待どおりである(
    recommendation_context: RecommendationContext, ordinal: str, expected: str
) -> None:
    """その要求「だけ」で走った推論回数を、累計の差分で測る（R-18）。

    差分が1であることは、候補側14件の埋め込みを**再計算していない**ことを意味する
    （再計算していれば、好み入力の1回に候補14件分が上乗せされる）。
    """
    counts = recommendation_context.inference_counts
    index = int(ordinal) - 1
    assert len(counts) > index, "要求の回数が足りない（Given/When が届いていない）"

    before = counts[index - 1] if index > 0 else 0
    assert counts[index] - before == int(expected)


@then(parsers.re(_MODEL_LOAD_COUNT_PATTERN))
def モデルのロード回数が期待どおりである(
    recommendation_context: RecommendationContext, expected: str
) -> None:
    """`SentenceTransformer` の**構築回数**で観測する（R-19・O4）。

    ポートに `load()` を足してフェイクで数える案は採らない（ロードは infrastructure の
    関心事であり、ポートへ漏らさない）。要求のたびにロードしていれば、構築回数は
    要求回数だけ増える。
    """
    assert recommendation_context.responses, "推薦を要求していない（When が届いていない）"

    assert recommendation_context.recorder.construction_count == int(expected)
