"""受け入れシナリオ（`@backend`）の共通フィクスチャと**共通ステップ**（KT2）。

Gherkin 原本は `specs/0001-preference-recommendation/acceptance.feature` ただ1つで、
束ねは各モジュールの `@scenario(FEATURE_FILE, "シナリオ名")` の**明示バインド**で行う
（`scenarios()` の一括バインドは使わない。未着手タスクのシナリオを undefined で拾うため）。

**このファイルに置くのは「2つ以上のタスクが同じ文言で使うステップ」だけである。**
Rule 固有のステップは各タスク（T23〜T31）のステップ定義モジュールへ置く。
テストシームそのもの（`RecommendationContext`・構築経路）は `tests/step_defs/seam.py`。

判定は「文が言っていること」ちょうどに保つ。強めると、後続タスクが弱い検証で
緑にできてしまう。弱めると、シナリオが実質的に何も確かめないものになる。
"""

from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, parsers, then, when

from app.domain.errors import ErrorCode
from tests.step_defs.seam import (
    BASELINE_REQUEST_PATTERN,
    PREFERENCE_REPEATED_REQUEST_PATTERN,
    PREFERENCE_REQUEST_PATTERN,
    RecommendationContext,
    character_id_for_label,
    identifiers_of,
    items_of,
    new_context,
    request_recommendation,
)
from tests.support.candidates import DEFAULT_CHARACTER_COUNT


def assert_error_body(
    context: RecommendationContext,
    expected: ErrorCode,
    *,
    status: int = 503,
) -> dict[str, Any]:
    """失敗応答の本文を返し、`ErrorCode` とステータスが期待どおりであることを確かめる。

    **ステータスだけを見て緑にしない**ための共通の締め。候補データの不備はすべて 503（G2）
    なので、ステータスだけでは「不備の注入が空振りして別の不備で落ちた」場合と見分けが
    つかない。どの `ErrorCode` かまで言い切ることが、Rule 固有の Then の役目である。
    """
    body: dict[str, Any] = context.response.json()

    assert body["code"] == expected, f"期待した失敗ではない: {body}"
    assert context.response.status_code == status

    return body


@pytest.fixture
def recommendation_context(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> Iterator[RecommendationContext]:
    """シナリオ1件分の文脈を用意し、起動したアプリを確実に停止する。"""
    with ExitStack() as stack:
        yield new_context(tmp_path, monkeypatch, caplog, capfd, stack)


# --- 共通ステップ ---------------------------------------------------------------------------


@given("14人のキャラクターについて有効な埋め込みインデックスが読み込まれている")
def 有効な埋め込みインデックス(recommendation_context: RecommendationContext) -> None:
    """有効な14件（アイドル13人＋プロデューサー1人）を候補に据える。

    ここでは指定を記録するだけで、まだアプリを起動しない（後続の Given が候補を
    差し替えられるようにするため）。既定値そのものなので実質は明示的な no-op である。
    """
    recommendation_context.character_count = DEFAULT_CHARACTER_COUNT


@given("キャラクターB のプロフィール文が空である埋め込みインデックスが読み込まれている")
def プロフィール文が空のキャラクターがいる(recommendation_context: RecommendationContext) -> None:
    """R-15（T27）と R-20（T29）が同じ文言で共有する不備版。"""
    recommendation_context.empty_profile_text_ids = (character_id_for_label("キャラクターB"),)


@given(parsers.re(BASELINE_REQUEST_PATTERN))
def 推薦一覧を取得済みである(
    recommendation_context: RecommendationContext, preference: str
) -> None:
    """比較の基準となる1回目の推薦を取得する（R-11・R-18・R-26）。"""
    recommendation_context.capture_baseline(
        request_recommendation(recommendation_context, preference)
    )


@when(parsers.re(PREFERENCE_REQUEST_PATTERN))
def 好み入力で推薦を要求する(
    recommendation_context: RecommendationContext, preference: str
) -> None:
    request_recommendation(recommendation_context, preference)


@when(parsers.re(PREFERENCE_REPEATED_REQUEST_PATTERN))
def 好み入力で推薦を連続で要求する(
    recommendation_context: RecommendationContext, preference: str, times: str
) -> None:
    """同じ好み入力を続けて要求する（R-3 の5回・R-19 の3回・R-25 の10回）。"""
    for _ in range(int(times)):
        request_recommendation(recommendation_context, preference)


@then("推薦一覧が返る")
def 推薦一覧が返る(recommendation_context: RecommendationContext) -> None:
    """**この判定を強めないこと。** 件数14件（R-4）・順位の連番（R-6）は、
    それぞれ専用の Then が言い切っている。ここへ畳み込むと、それらの文を持たない
    シナリオまで巻き添えで強く検証され、逆に各シナリオが何を確かめているのかが読めなくなる。
    """
    assert recommendation_context.response.status_code == 200
    assert len(recommendation_context.items) >= 1


@then("推薦一覧は返らない")
def 推薦一覧は返らない(recommendation_context: RecommendationContext) -> None:
    """成功応答でないこと、かつ本文に推薦一覧が入っていないこと（R-8〜R-9・R-16・R-27・R-28）。"""
    body: dict[str, Any] = recommendation_context.response.json()

    assert recommendation_context.response.status_code != 200
    assert "items" not in body


@then("推薦一覧の件数は14件である")
def 推薦一覧の件数は14件である(recommendation_context: RecommendationContext) -> None:
    assert len(recommendation_context.items) == DEFAULT_CHARACTER_COUNT


@then("推薦一覧の順位は先頭から 1, 2, 3, ... 14 の連番である")
def 推薦一覧の順位は連番である(recommendation_context: RecommendationContext) -> None:
    ranks = [item["rank"] for item in recommendation_context.items]

    assert ranks == list(range(1, DEFAULT_CHARACTER_COUNT + 1))


@then("推薦一覧の類似度は先頭から末尾に向かって単調非増加である")
def 類似度は単調非増加である(recommendation_context: RecommendationContext) -> None:
    similarities = [item["similarity"] for item in recommendation_context.items]

    assert all(
        current >= following
        for current, following in zip(similarities, similarities[1:], strict=False)
    )


@then("推薦一覧は取得済みの推薦一覧と識別子の並びも類似度の値も同一である")
def 取得済みの推薦一覧と同一である(recommendation_context: RecommendationContext) -> None:
    baseline = recommendation_context.baseline
    assert baseline is not None, "先に「…の推薦一覧を取得済みである」を置くこと"

    actual = recommendation_context.response
    assert identifiers_of(actual) == identifiers_of(baseline)
    # **ビット単位の一致**を要求する（R-25・R-26）。許容誤差での比較にしない。
    assert [item["similarity"] for item in items_of(actual)] == [
        item["similarity"] for item in items_of(baseline)
    ]


@then("データ不備を示す失敗が返る")
def データ不備を示す失敗が返る(recommendation_context: RecommendationContext) -> None:
    """候補データの不備は一律 503（G2）。どの `ErrorCode` かは各タスクの固有 Then が言う。"""
    assert recommendation_context.response.status_code == 503
