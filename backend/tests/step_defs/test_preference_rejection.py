"""束ね: 好み入力の拒否と正規化（Rule R-8・R-9・R-10・R-11・R-12・T25）。

Gherkin 原本は `specs/0001-preference-recommendation/acceptance.feature` を**相対参照**する
（`tests.conftest.FEATURE_FILE`）。束ねるのは T25 が担当する9シナリオ
（Scenario Outline 2件の Examples 展開で計15ケース）だけである。

このモジュールが確かめること:

- **拒否は 422 ＋ 安定したエラーコード**（design.md §5.5）。空・上限超過は呼び出し側が
  入力を直せば解決するので 5xx ではない。コードまで見るのは、
  「何かに失敗した」ではなく「**どちらの理由で**拒否したか」がシナリオの主張だからである。
- **R-9 の「推論の前に」は順序の主張**である。応答本文だけでは順序を観測できないため、
  偽 `SentenceTransformer` の**呼び出し回数が0**であること（`inference_counts[-1] == 0`）で
  検証する。長さ判定が推論の後にあれば、拒否しつつ回数が1になり、ここで破れる。
- **R-11 は「正規化後が等しければ同一の推薦」**（`_NormalizationGuard`）。
  共通 Then の「取得済みの推薦一覧と…同一である」だけでは**この主張は空回りする** —
  偽の埋め込み器はどんな文字列にも同じベクトルを返すため、正規化が丸ごと無くても
  2回の応答は一致してしまう。そこで、**埋め込み器へ実際に渡った文字列**が2回とも
  同一であることをシナリオ終了時に見張る（T26 の `_CeilingGuard` と同じ構え）。
"""

from collections.abc import Iterator
from typing import Final

import pytest
from pytest_bdd import parsers, scenario, then, when

from app.domain.errors import ErrorCode
from app.infrastructure.config import QUERY_PREFIX
from tests.conftest import FEATURE_FILE
from tests.step_defs.conftest import assert_error_body
from tests.step_defs.seam import RecommendationContext, request_recommendation

# 「空白の種類」（Examples の5行）→ その空白だけからなる好み入力。
# 全角スペース U+3000 は NFKC で半角へ畳まれ、改行・タブは `Cc` かつ空白なので
# 半角スペースへ畳まれる。いずれも `str.strip()` の既定で除去され、正規化後は0文字になる。
_WHITESPACE_KINDS: Final[dict[str, str]] = {
    "半角スペース": "   ",
    "全角スペース": "　　",
    "改行": "\n\n",
    "タブ": "\t\t",
    "全角スペースと改行": "　\n　",
}

# ゼロ幅文字（Unicode カテゴリ `Cf`）。ZWSP・ZWNJ・ZWJ・BOM。
_ZERO_WIDTH: Final = "​‌‍﻿"

# 制御文字（`Cc` かつ空白ではないもの）。空白扱いの制御文字とは経路が異なる（design.md §3.3-2）。
_CONTROL: Final = "\x01\x07"

# 文字数の境界（R-9・R-10）を作る素の文字。NFKC で変化せず、空白でもない。
_FILLER: Final = "あ"

# R-11 で前後に付ける空白と改行。
_SURROUNDING: Final = (" \n", "\n ")

_WHITESPACE_ONLY_REQUEST: Final = r"(?P<kind>\S+) だけからなる好み入力で推薦を要求する"
_LENGTHED_REQUEST: Final = r"(?P<length>\d+)文字の好み入力で推薦を要求する"
_MIXED_INVISIBLE_REQUEST: Final = (
    r"好み入力「(?P<preference>.*)」にゼロ幅文字と制御文字を混在させて推薦を要求する"
)


class _NormalizationGuard:
    """正規化の効き目を、**埋め込み器へ渡った文字列**で見張る（R-11）。

    共通 Then の応答比較だけでは足りない理由は、モジュールの docstring に記した通り
    「偽の埋め込み器が入力に依らず同じベクトルを返す」ためである。
    """

    def __init__(self, context: RecommendationContext) -> None:
        self._context = context
        self._declared = False

    def declare(self) -> None:
        self._declared = True

    def verify(self) -> None:
        if not self._declared:
            return
        # 観測するのは埋め込み器へ渡った文字列だけで、応答本文（`items`）は読まない。
        # そのため `_CeilingGuard` と違い、非200 応答で teardown が崩れる余地がない。
        texts = self._context.recorder.encoded_texts

        assert len(texts) == 2, "取得済みの1回と、表記をゆらした1回の計2回を要求する前提である"
        assert texts[0] == texts[1], (
            f"表記のゆれが正規化されずに埋め込み器まで届いている: {texts!r}"
        )


@pytest.fixture
def normalization_guard(
    recommendation_context: RecommendationContext,
) -> Iterator[_NormalizationGuard]:
    guard = _NormalizationGuard(recommendation_context)
    yield guard
    guard.verify()


def _requested_preference(context: RecommendationContext) -> str:
    """直前の要求で**実際に埋め込み器へ渡った好み入力**（prefix を除いた本体）。

    「同じ好み入力」をシナリオ本文から書き写さず、送られた実物から取り直す。
    """
    texts = context.recorder.encoded_texts
    assert texts, "先に「…の推薦一覧を取得済みである」を置くこと"
    assert texts[-1].startswith(QUERY_PREFIX), "好み入力には規約の prefix が付く（C1・K2）"
    return texts[-1].removeprefix(QUERY_PREFIX)


def _mix_invisible(preference: str) -> str:
    """1文字ごとにゼロ幅文字を挟み、前後を制御文字で挟む（R-11）。"""
    return _CONTROL + _ZERO_WIDTH.join(preference) + _CONTROL


# --- When ---------------------------------------------------------------------------------


@when(parsers.re(_WHITESPACE_ONLY_REQUEST))
def 空白だけの好み入力で推薦を要求する(
    recommendation_context: RecommendationContext, kind: str
) -> None:
    """「半角スペース／全角スペース／改行／タブ／全角スペースと改行」のみの入力（R-8）。"""
    request_recommendation(recommendation_context, _WHITESPACE_KINDS[kind])


@when("好み入力がゼロ幅文字のみで推薦を要求する")
def ゼロ幅文字のみの好み入力で推薦を要求する(
    recommendation_context: RecommendationContext,
) -> None:
    """**空文字ではない**入力が、正規化を経て空になる（R-8・R-11）。"""
    request_recommendation(recommendation_context, _ZERO_WIDTH)


@when(parsers.re(_LENGTHED_REQUEST))
def 指定文字数の好み入力で推薦を要求する(
    recommendation_context: RecommendationContext, length: str
) -> None:
    """正規化後の文字数がちょうど指定どおりになる入力（R-9 の201・R-10 の200）。"""
    request_recommendation(recommendation_context, _FILLER * int(length))


@when("同じ好み入力の前後に半角スペースと改行を付けて推薦を要求する")
def 前後に空白と改行を付けて推薦を要求する(
    recommendation_context: RecommendationContext, normalization_guard: _NormalizationGuard
) -> None:
    """取得済みと同じ好み入力を、前後の空白・改行だけ変えて送る（R-11）。"""
    leading, trailing = _SURROUNDING
    normalization_guard.declare()
    preference = _requested_preference(recommendation_context)
    request_recommendation(recommendation_context, f"{leading}{preference}{trailing}")


@when(parsers.re(_MIXED_INVISIBLE_REQUEST))
def ゼロ幅文字と制御文字を混在させて推薦を要求する(
    recommendation_context: RecommendationContext,
    normalization_guard: _NormalizationGuard,
    preference: str,
) -> None:
    """同じ好み入力に、見えない文字（`Cf`・`Cc`）だけを混ぜて送る（R-11）。"""
    normalization_guard.declare()
    request_recommendation(recommendation_context, _mix_invisible(preference))


# --- Then ----------------------------------------------------------------------------------


@then("好み入力が空である旨の拒否が返る")
def 好み入力が空である旨の拒否が返る(recommendation_context: RecommendationContext) -> None:
    """入力の誤りなので 422、理由は `PREFERENCE_EMPTY`（design.md §5.5・R-8）。"""
    assert_error_body(recommendation_context, ErrorCode.PREFERENCE_EMPTY, status=422)


@then("好み入力が上限200文字を超えた旨の拒否が返る")
def 好み入力が長すぎる旨の拒否が返る(recommendation_context: RecommendationContext) -> None:
    """入力の誤りなので 422、理由は `PREFERENCE_TOO_LONG`（design.md §5.5・R-9）。"""
    assert_error_body(recommendation_context, ErrorCode.PREFERENCE_TOO_LONG, status=422)


@then("埋め込み器による推論は1回も行われていない")
def 推論は1回も行われていない(recommendation_context: RecommendationContext) -> None:
    """R-9 の**順序**の主張。長さ判定が推論より後ろにあれば回数が1になり、ここで破れる。"""
    assert recommendation_context.inference_counts[-1] == 0


# --- 束ね ----------------------------------------------------------------------------------


@scenario(FEATURE_FILE, "空文字の好み入力は拒否される")
def test_空文字の好み入力は拒否される() -> None:
    """@R-8: 空文字は 422 ＋ `PREFERENCE_EMPTY`。"""


@scenario(FEATURE_FILE, "空白文字だけの好み入力は拒否される")
def test_空白文字だけの好み入力は拒否される() -> None:
    """@R-8: 空白類のみ（5種）は正規化後に空となり拒否される。"""


@scenario(FEATURE_FILE, "ゼロ幅文字のみの好み入力は正規化後に空となり拒否される")
def test_ゼロ幅文字のみの好み入力は拒否される() -> None:
    """@R-8 @R-11: ゼロ幅文字のみも正規化後に空となる。"""


@scenario(FEATURE_FILE, "201文字の好み入力は推論の前に拒否される")
def test_201文字の好み入力は推論の前に拒否される() -> None:
    """@R-9: 上限超過は推論を試みる前に拒否される。"""


@scenario(FEATURE_FILE, "200文字ちょうどの好み入力は受理される")
def test_200文字ちょうどの好み入力は受理される() -> None:
    """@R-10: 上限ちょうどは受理される。"""


@scenario(FEATURE_FILE, "1文字の好み入力は受理される")
def test_1文字の好み入力は受理される() -> None:
    """@R-10: 下限ちょうどは受理される。"""


@scenario(FEATURE_FILE, "前後の空白と改行の有無は推薦結果に影響しない")
def test_前後の空白と改行の有無は推薦結果に影響しない() -> None:
    """@R-11: 前後の空白・改行は正規化で除去される。"""


@scenario(FEATURE_FILE, "ゼロ幅文字と制御文字は正規化で除去される")
def test_ゼロ幅文字と制御文字は正規化で除去される() -> None:
    """@R-11: 見えない文字は正規化で除去される。"""


@scenario(FEATURE_FILE, "文字種を理由に好み入力を拒否しない")
def test_文字種を理由に好み入力を拒否しない() -> None:
    """@R-12: 記号のみ・絵文字・英語のいずれも拒否しない。"""
