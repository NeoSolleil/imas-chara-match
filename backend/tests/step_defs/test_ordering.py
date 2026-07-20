"""束ね: 並び順の一意性と全件性（Rule R-2・R-3・R-4・T23）。

Gherkin 原本は `specs/0001-preference-recommendation/acceptance.feature` を**相対参照**する
（`tests.conftest.FEATURE_FILE`）。束ねるのは T23 の担当6件のみで、
共通のステップ（有効な埋め込みインデックス／推薦の要求／件数14件／単調非増加）は
`conftest.py` にある。ここに置くのは **Rule R-2・R-3・R-4 固有のステップ**だけである。

**同値タイは厳密一致で作る**（O3）。`similarity_overrides` に同じ目標値を2つの識別子へ
与えると、`vectors.values_with_similarity` が決定的に**同一のベクトル**を返すため、
コサイン類似度は許容誤差ではなく `==` の意味で一致する。並びの決め手が
「類似度の同値 → 識別子の昇順」であることを、平方根の誤差に紛れさせずに検証できる。
"""

from typing import Final

from pytest_bdd import given, parsers, scenario, then

from tests.conftest import FEATURE_FILE
from tests.step_defs.seam import (
    RecommendationContext,
    character_id_for_label,
    identifiers_of,
)
from tests.support.candidates import descending_similarities

# シナリオが識別子を直接指すときの前置き（「識別子 char-a」）。
_IDENTIFIER_PREFIX: Final = "識別子 "

# 名指しした3件を上位に据えるため、残りの候補を最小の指定値からどれだけ下へ引き離すか。
_UNNAMED_MARGIN: Final = 0.05

_NAMED_SIMILARITIES: Final = (
    r"(?P<labels>\S+) の類似度がそれぞれ (?P<values>\S+) になる埋め込みが置かれている"
)
_PAIRED_SIMILARITIES: Final = (
    r"(?P<first_label>\S+) の類似度が (?P<first>[-\d.]+)、"
    r"(?P<second_label>\S+) の類似度が (?P<second>[-\d.]+) になる埋め込みが置かれている"
)
_TIED_SIMILARITIES: Final = (
    r"識別子 (?P<first>\S+) と識別子 (?P<second>\S+) の類似度がいずれも "
    r"(?P<value>[-\d.]+) になる埋め込みが置かれている"
)
_LEADING_ORDER: Final = r"推薦一覧の先頭(?P<count>\d+)件は (?P<labels>\S+) の順である"
_RANKED_ABOVE: Final = r"推薦一覧では (?P<higher>.+?) が (?P<lower>.+?) より上位である"
_SAME_ORDER_ACROSS_RUNS: Final = r"(?P<times>\d+)回の推薦一覧の識別子の並びはすべて同一である"


def _identifier(token: str) -> str:
    """シナリオの語（「キャラクターA」「識別子 char-a」）を識別子へ写す。"""
    return character_id_for_label(token.removeprefix(_IDENTIFIER_PREFIX))


# --- Given ---------------------------------------------------------------------------------


@given(parsers.re(_NAMED_SIMILARITIES))
def 名指しの類似度が置かれている(
    recommendation_context: RecommendationContext, labels: str, values: str
) -> None:
    """名指しの数件に目標類似度を与える（R-2 の降順）。

    **名指ししなかった候補は、最小の指定値より下へ引き離す。** 既定の類似度は
    0.90 から 0.05 刻みで、指定値（0.90・0.70・0.50）の間に割り込む。そのままでは
    「先頭3件は A・B・C の順」がシナリオの意図と無関係な既定値のせいで崩れ、
    降順そのものを確かめられない。
    """
    named = {
        _identifier(label): float(value)
        for label, value in zip(labels.split("・"), values.split("・"), strict=True)
    }
    unnamed = descending_similarities(min(named.values()) - _UNNAMED_MARGIN)
    recommendation_context.similarity_overrides = {**unnamed, **named}


@given(parsers.re(_PAIRED_SIMILARITIES))
def 僅差の類似度が置かれている(
    recommendation_context: RecommendationContext,
    first_label: str,
    first: str,
    second_label: str,
    second: str,
) -> None:
    """2件に僅差の目標類似度を与える（R-2 の 0.83419／0.83421）。"""
    recommendation_context.similarity_overrides = {
        _identifier(first_label): float(first),
        _identifier(second_label): float(second),
    }


@given(parsers.re(_TIED_SIMILARITIES))
def 同値の類似度が置かれている(
    recommendation_context: RecommendationContext, first: str, second: str, value: str
) -> None:
    """2件に**同一の**目標類似度を与える（R-3）。

    同じ目標値からは同一のベクトルが決定的に生成されるため、類似度は厳密に同値になる。
    """
    tied = float(value)
    recommendation_context.similarity_overrides = {
        _identifier(first): tied,
        _identifier(second): tied,
    }


# --- Then ----------------------------------------------------------------------------------


@then(parsers.re(_LEADING_ORDER))
def 先頭の並びが一致する(
    recommendation_context: RecommendationContext, count: str, labels: str
) -> None:
    expected = [_identifier(label) for label in labels.split("・")]
    assert len(expected) == int(count)

    assert identifiers_of(recommendation_context.response)[: int(count)] == expected


@then(parsers.re(_RANKED_ABOVE))
def 一方が他方より上位である(
    recommendation_context: RecommendationContext, higher: str, lower: str
) -> None:
    returned = identifiers_of(recommendation_context.response)

    assert returned.index(_identifier(higher)) < returned.index(_identifier(lower))


@then(parsers.re(_SAME_ORDER_ACROSS_RUNS))
def 並びが毎回同一である(recommendation_context: RecommendationContext, times: str) -> None:
    """連続要求の**すべて**の応答で識別子の並びが一致する（R-3 の決定性）。"""
    orders = [
        [item["character_id"] for item in response.json()["items"]]
        for response in recommendation_context.responses
    ]

    assert len(orders) == int(times)
    assert all(order == orders[0] for order in orders)


@then("推薦一覧に同一の識別子が2回以上現れない")
def 識別子が重複しない(recommendation_context: RecommendationContext) -> None:
    returned = identifiers_of(recommendation_context.response)

    assert len(set(returned)) == len(returned)


@then("推薦一覧の識別子の集合は登録済みキャラクターの識別子の集合と一致する")
def 識別子の集合が登録済みと一致する(recommendation_context: RecommendationContext) -> None:
    registered = {spec.identifier for spec in recommendation_context.specs}

    assert set(identifiers_of(recommendation_context.response)) == registered


# --- 束ね ----------------------------------------------------------------------------------


@scenario(FEATURE_FILE, "推薦一覧は類似度の降順に並ぶ")
def test_推薦一覧は類似度の降順に並ぶ() -> None:
    """@R-2: 類似度の降順に並ぶ。"""


@scenario(FEATURE_FILE, "小数2桁の表示では同点に見える僅差でも順位は一意に定まる")
def test_僅差でも順位は一意に定まる() -> None:
    """@R-2: 表示上は同点に見える僅差でも順位は一意である。"""


@scenario(FEATURE_FILE, "類似度が同値のときは識別子の昇順に並ぶ")
def test_同値のときは識別子の昇順に並ぶ() -> None:
    """@R-3: 同値タイは識別子の昇順で解く。"""


@scenario(FEATURE_FILE, "類似度が同値のキャラクターの並びは実行のたびに入れ替わらない")
def test_同値の並びは実行のたびに入れ替わらない() -> None:
    """@R-3: 同値タイの並びは決定的である。"""


@scenario(FEATURE_FILE, "推薦一覧は14件で同一キャラクターが重複しない")
def test_推薦一覧は14件で重複しない() -> None:
    """@R-4: 14件・重複なし。"""


@scenario(FEATURE_FILE, "登録済みの全キャラクターが推薦一覧に1回ずつ現れる")
def test_登録済みの全キャラクターが1回ずつ現れる() -> None:
    """@R-4: 登録済みの全件が現れる。"""
