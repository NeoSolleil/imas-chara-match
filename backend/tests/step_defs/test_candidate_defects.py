"""束ね: 候補データ不備の検出（Rule R-20〜R-24・T29）。

Gherkin 原本は `specs/0001-preference-recommendation/acceptance.feature` を**相対参照**する
（`tests.conftest.FEATURE_FILE`）。backend/ 配下へコピーしない。
束ねるのは T29 が担当する5シナリオのみで、他のシナリオは各束ねタスクが持つ。

**この Rule は「失敗が返る」ことを主張する。ゆえに空回りしやすい。**
どのシナリオも 503 を期待するため、不備の注入がファイルへ届いていなくても、
別の不備・別の理由で 503 になれば緑になってしまう。そこで各 Then は
**期待する `ErrorCode` まで言い切る**（共通ステップ `データ不備を示す失敗が返る` は
G2 の 503 だけを見る。どのコードかは Rule 固有のこちらが言う、という分担である）。

不備版は `seam.RecommendationContext` のフィールドを1つ立てるだけで構成される。
**期待値（設定のモデル識別子・次元・件数）は常に既定のまま**で、ファイル側だけをずらす。

各シナリオが確かめること:

- R-20: 台帳に空の `profile_text` があると失敗し、**失敗メッセージから識別子を特定できる**。
- R-21: 埋め込み0件は「件数0件の推薦一覧（200 ＋ 空配列）」ではなく**失敗**になる。
- R-22: 台帳と埋め込みインデックスの識別子集合がずれると失敗する。
- R-23: キャラクターが14件でないと失敗する。
- R-24: ノルム0の埋め込みは**0除算に至る前に**不変条件で弾かれる。
"""

from typing import Final

from pytest_bdd import given, parsers, scenario, then

from app.domain.errors import ErrorCode
from tests.conftest import FEATURE_FILE
from tests.step_defs.conftest import assert_error_body
from tests.step_defs.seam import RecommendationContext, character_id_for_label

# 0除算が起きたときに現れる語（R-24 の走査対象）。例外型名と CPython のメッセージの両方を見る。
_ZERO_DIVISION_MARKERS: Final = ("ZeroDivisionError", "division by zero", "divide by zero")

# 文言はいずれも T29 の5シナリオに固有である。
_ID_SET_MISMATCH_PATTERN: Final = (
    r"埋め込みインデックスに (?P<label>\S+) の埋め込みが含まれるが、"
    r"キャラクター台帳に \S+ が存在しない"
)
_CHARACTER_COUNT_PATTERN: Final = (
    r"(?P<count>\d+)人のキャラクターについて埋め込みインデックスが読み込まれている"
)
_ZERO_NORM_PATTERN: Final = (
    r"埋め込みインデックスに (?P<label>\S+) のノルムが0の埋め込みが含まれている"
)


# --- 束ね ---------------------------------------------------------------------------------


@scenario(FEATURE_FILE, "プロフィール文が空のキャラクターがあると失敗する")
def test_プロフィール文が空のキャラクターがあると失敗する() -> None:
    """@R-20: 空の `profile_text` を検出し、識別子付きで失敗を返す。"""


@scenario(FEATURE_FILE, "埋め込みインデックスが0件だと空の一覧ではなく失敗を返す")
def test_埋め込みインデックスが0件だと空の一覧ではなく失敗を返す() -> None:
    """@R-21: 0件は「空の推薦一覧」ではなく失敗である。"""


@scenario(FEATURE_FILE, "埋め込みとキャラクター台帳の識別子が一致しないと失敗する")
def test_埋め込みと台帳の識別子が一致しないと失敗する() -> None:
    """@R-22: 識別子集合の不一致を検出する。"""


@scenario(FEATURE_FILE, "キャラクターの件数が14件でないと失敗する")
def test_キャラクターの件数が14件でないと失敗する() -> None:
    """@R-23: 件数の不一致を検出する。"""


@scenario(FEATURE_FILE, "ノルムが0の埋め込みが混ざると0除算にならず失敗する")
def test_ノルムが0の埋め込みが混ざると0除算にならず失敗する() -> None:
    """@R-24: ノルム0は0除算ではなく不変条件違反として弾かれる。"""


# --- Given ---------------------------------------------------------------------------------
#
# （「キャラクターB のプロフィール文が空である…」（R-20）は R-15 と共有するため `conftest.py`。）


@given("埋め込みインデックスに埋め込みが1件も含まれていない")
def 埋め込みが1件も含まれていない(recommendation_context: RecommendationContext) -> None:
    """埋め込み0件のインデックスを置く（R-21）。台帳は既定の14件のままである。"""
    recommendation_context.index_empty = True


@given(parsers.re(_ID_SET_MISMATCH_PATTERN))
def 台帳にだけ存在しないキャラクターがいる(
    recommendation_context: RecommendationContext, label: str
) -> None:
    """埋め込みには残し、台帳からだけ落とす（R-22）。

    **片側だけをずらす**のが要点である。両側から落とすと件数不一致（R-23）になり、
    このシナリオが確かめたい識別子集合の検証に到達しない。
    """
    recommendation_context.catalog_missing_ids = (character_id_for_label(label),)


@given(parsers.re(_CHARACTER_COUNT_PATTERN))
def 指定件数のキャラクターが読み込まれている(
    recommendation_context: RecommendationContext, count: str
) -> None:
    """台帳・インデックスの双方を指定件数にする（R-23）。

    双方を同時に減らすため識別子集合は一致したままで、件数の検証だけが破れる。
    期待件数（`Settings.expected_character_count`）は既定の14のままである。
    """
    recommendation_context.character_count = int(count)


@given(parsers.re(_ZERO_NORM_PATTERN))
def ノルムが0の埋め込みが含まれている(
    recommendation_context: RecommendationContext, label: str
) -> None:
    """指定のキャラクターの埋め込みをゼロベクトルにする（R-24）。"""
    recommendation_context.zero_norm_ids = (character_id_for_label(label),)


# --- Then ----------------------------------------------------------------------------------


@then("失敗メッセージから不備のあるキャラクターの識別子を特定できる")
def 失敗メッセージから識別子を特定できる(recommendation_context: RecommendationContext) -> None:
    """メッセージに不備のあるキャラクターの識別子が現れる（R-20）。

    「特定できる」は「不備のある識別子が現れ、かつ**無関係な識別子が現れない**」ことである。
    全識別子を並べたメッセージでは、どれが不備なのかを特定できない。
    """
    body = assert_error_body(recommendation_context, ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY)
    defective = set(recommendation_context.empty_profile_text_ids)
    assert defective, "不備のある識別子を指定していない（Given が届いていない）"

    message: str = body["message"]
    for spec in recommendation_context.specs:
        assert (spec.identifier in message) is (spec.identifier in defective), (
            f"識別子 {spec.identifier} の現れ方が不備の有無と一致しない: {message}"
        )


@then("件数0件の推薦一覧は返らない")
def 件数0件の推薦一覧は返らない(recommendation_context: RecommendationContext) -> None:
    """埋め込み0件が「200 ＋ 空配列」で返らないこと（R-21）。

    成功応答そのものを許さない。`items` が空かどうかを見るのでは弱い
    （200 で空配列が返った時点で、この Rule が禁じている振る舞いである）。
    """
    body = assert_error_body(recommendation_context, ErrorCode.EMBEDDING_INDEX_EMPTY)

    assert recommendation_context.response.status_code != 200
    assert "items" not in body


@then("識別子の不整合を示す失敗が返る")
def 識別子の不整合を示す失敗が返る(recommendation_context: RecommendationContext) -> None:
    """台帳と埋め込みインデックスの識別子集合の不一致（R-22）。

    件数の不一致（R-23）と取り違えていないことまで、`ErrorCode` で言い切る。
    """
    body = assert_error_body(recommendation_context, ErrorCode.CHARACTER_ID_SET_MISMATCH)
    missing = recommendation_context.catalog_missing_ids
    assert missing, "片側から落とす識別子を指定していない（Given が届いていない）"

    message: str = body["message"]
    assert all(identifier in message for identifier in missing), (
        f"不整合な識別子がメッセージに現れない: {message}"
    )


@then("件数の不一致を示す失敗が返る")
def 件数の不一致を示す失敗が返る(recommendation_context: RecommendationContext) -> None:
    """キャラクターの件数が期待値と異なる（R-23）。"""
    assert_error_body(recommendation_context, ErrorCode.CHARACTER_COUNT_MISMATCH)


@then("0除算による異常終了は発生しない")
def ゼロ除算による異常終了は発生しない(recommendation_context: RecommendationContext) -> None:
    """ノルム0が**0除算に至る前に**弾かれていること（R-24）。

    0除算が起きた場合に観測されうる姿は3つあり、この Then はその全てを否定する。

    1. `TestClient` は既定でサーバ側の未処理例外を再送出するため、
       `ZeroDivisionError` が漏れれば When の時点で `ZeroDivisionError` が上がり、
       ここへ到達しない（＝到達していること自体が1つ目の否定）。
    2. 何かが握って 500 になる姿 → ステータスと `ErrorCode` の一致で否定する。
       失敗が `EMBEDDING_ZERO_NORM` であることは、**除算ではなく不変条件**が
       弾いたことを意味する。
    3. 応答本文・サーバ側ログに 0除算の痕跡が残る姿 → 語句の走査で否定する。
    """
    body = assert_error_body(recommendation_context, ErrorCode.EMBEDDING_ZERO_NORM)
    assert recommendation_context.zero_norm_ids, (
        "ノルム0の識別子を指定していない（Given が届いていない）"
    )

    traces = f"{body!r}\n{recommendation_context.captured_log_text}"
    for marker in _ZERO_DIVISION_MARKERS:
        assert marker not in traces, f"0除算の痕跡が残っている: {marker}"
