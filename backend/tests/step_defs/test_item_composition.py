"""束ね: 推薦項目の構成（Rule R-5・R-6・R-7・T24）。

Gherkin 原本は `specs/0001-preference-recommendation/acceptance.feature` を**相対参照**する
（`tests.conftest.FEATURE_FILE`）。backend/ 配下へコピーしない。
束ねるのは T24 が担当する4シナリオのみで、他のシナリオは各束ねタスクが持つ。

このモジュールが確かめること:

- **項目はちょうど5個のキーを持つ**（R-5）。「5個を含む」ではなく**キー集合の一致**で見る。
  部分集合で緩めると、非公開データ（プロフィール文・埋め込みベクトル）の混入を見逃す。
- `character_kind` だけで種別を判別できる（R-5）。表示名や順位から推測しない。
- `rank` は 1 始まりの連番（R-6・判定は共通ステップ）。
- `similarity` は**コサイン類似度の生値**（R-7）。相対許容誤差 1e-9 で照合するため、
  丸め（0.42）も 0〜100 への変換（42.13）も通らない（tasks.md §5.3 の決定 O3）。
"""

from typing import Any, Final

from pytest_bdd import given, parsers, scenario, then

from tests.conftest import FEATURE_FILE
from tests.step_defs.seam import RecommendationContext, character_id_for_label
from tests.support.vectors import is_similarity_close

# 推薦項目が持つべきキーの**全体**（design.md §5.3・R-5）。ここに項目を足さない。
_EXPECTED_ITEM_KEYS: Final = frozenset(
    {"character_id", "display_name", "rank", "similarity", "character_kind"}
)

# シナリオの語彙（日本語）→ 応答の `character_kind`。
_KIND_LABELS: Final[dict[str, str]] = {"アイドル": "idol", "プロデューサー": "producer"}

# 「類似度が最大になる」ときに与える目標値。コサイン類似度の上限そのものであり、
# 既定の候補（最大 0.90）より確実に大きい。
_MAX_SIMILARITY: Final = 1.0

# 文言はいずれも T24 の3シナリオに固有である（他タスクの類似文とは一致しない）。
_TARGET_SIMILARITY_PATTERN: Final = (
    r"(?P<label>\S+) の類似度が (?P<target>-?[\d.]+) になる埋め込みが置かれている"
)
_REPORTED_SIMILARITY_PATTERN: Final = r"(?P<label>\S+) の類似度は (?P<expected>-?[\d.]+) として返る"
_KIND_AT_RANK_PATTERN: Final = (
    r"推薦一覧の(?P<rank>\d+)位のキャラクター種別は (?P<label>\S+) である"
)


# --- 束ね ---------------------------------------------------------------------------------


@scenario(FEATURE_FILE, "推薦項目は識別子・表示名・順位・類似度・種別を持つ")
def test_推薦項目は5項目を持つ() -> None:
    """@R-5: 推薦項目はちょうど5項目である。"""


@scenario(FEATURE_FILE, "プロデューサーが上位に来てもキャラクター種別で判別できる")
def test_プロデューサーが上位でも種別で判別できる() -> None:
    """@R-5: 上位に来ても `character_kind` で種別を判別できる。"""


@scenario(FEATURE_FILE, "順位は1から連番で振られる")
def test_順位は1から連番で振られる() -> None:
    """@R-6: 順位は 1〜14 の連番である。"""


@scenario(FEATURE_FILE, "類似度はコサイン類似度の生値で返る")
def test_類似度はコサイン類似度の生値で返る() -> None:
    """@R-7: 丸めも 0〜100 変換もしない生値が返る。"""


# --- Given ---------------------------------------------------------------------------------


@given("プロデューサーの類似度が最大になる埋め込みが置かれている")
def プロデューサーの類似度が最大になる(recommendation_context: RecommendationContext) -> None:
    """種別がプロデューサーのキャラクターを最上位へ押し上げる（R-5）。

    識別子を直に書かず、**候補の指定から `PRODUCER` を引く**。フィクスチャ側で
    プロデューサーの位置が変わってもシナリオの意味がずれない。
    """
    producer_ids = [
        spec.identifier
        for spec in recommendation_context.specs
        if spec.kind.value == _KIND_LABELS["プロデューサー"]
    ]
    assert len(producer_ids) == 1, "候補にはプロデューサーがちょうど1人いる前提である"

    recommendation_context.similarity_overrides = {producer_ids[0]: _MAX_SIMILARITY}


@given(parsers.re(_TARGET_SIMILARITY_PATTERN))
def 指定のキャラクターの類似度が目標値になる(
    recommendation_context: RecommendationContext, label: str, target: str
) -> None:
    """「キャラクターA の類似度が 0.4213 になる埋め込みが置かれている」（R-7）。"""
    recommendation_context.similarity_overrides = {
        character_id_for_label(label): float(target),
    }


# --- Then ----------------------------------------------------------------------------------


@then("推薦一覧のすべての項目が 識別子・表示名・順位・類似度・キャラクター種別 を持つ")
def すべての項目が5項目を持つ(recommendation_context: RecommendationContext) -> None:
    """**キー集合の一致**で見る（R-5）。過不足のどちらも許さない。"""
    for item in recommendation_context.items:
        assert frozenset(item) == _EXPECTED_ITEM_KEYS


@then(parsers.re(_KIND_AT_RANK_PATTERN))
def 指定順位のキャラクター種別(
    recommendation_context: RecommendationContext, rank: str, label: str
) -> None:
    """順位で項目を引き、`character_kind` だけで種別を判別する（R-5）。"""
    item = _item_at_rank(recommendation_context, int(rank))

    assert item["character_kind"] == _KIND_LABELS[label]


@then(parsers.re(_REPORTED_SIMILARITY_PATTERN))
def 指定のキャラクターの類似度が生値で返る(
    recommendation_context: RecommendationContext, label: str, expected: str
) -> None:
    """相対許容誤差 1e-9 で照合する（O3）。

    この幅では、丸め（0.4213 → 0.42）も 0〜100 への正規化（→ 42.13）も通らない。
    """
    item = _item_for(recommendation_context, character_id_for_label(label))

    assert is_similarity_close(item["similarity"], float(expected))


@then("推薦一覧のすべての類似度が -1 以上 1 以下である")
def すべての類似度が値域に収まる(recommendation_context: RecommendationContext) -> None:
    """コサイン類似度の値域（R-7）。0〜100 に変換されていれば、ここで破れる。"""
    for item in recommendation_context.items:
        assert -1.0 <= item["similarity"] <= 1.0


def _item_at_rank(context: RecommendationContext, rank: int) -> dict[str, Any]:
    matched = [item for item in context.items if item["rank"] == rank]
    assert len(matched) == 1, f"順位 {rank} の項目がちょうど1件ではない"
    return matched[0]


def _item_for(context: RecommendationContext, character_id: str) -> dict[str, Any]:
    matched = [item for item in context.items if item["character_id"] == character_id]
    assert len(matched) == 1, f"識別子 {character_id} の項目がちょうど1件ではない"
    return matched[0]
