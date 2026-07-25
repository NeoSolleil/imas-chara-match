"""T14: `adapters/schemas/recommendation.py` の単体テスト（design.md §5.2〜§5.4）。

ここで確かめるのは **DTO の構造そのもの**である。R-14（非公開データを返さない）は
「うっかり入れないよう気をつける」ではなく、**入れられる型の器がスキーマに存在しない**
ことで担保する。したがって「`list[float]` のフィールドがレスポンススキーマのどこにも
無い」ことを走査で固定する。
"""

from typing import Literal, cast, get_args

import pytest
from pydantic import ValidationError

from app.adapters.schemas.recommendation import (
    MAX_RAW_PREFERENCE_LENGTH,
    ErrorResponse,
    RecommendationItemResponse,
    RecommendationResponse,
    RecommendRequest,
    to_recommendation_response,
)
from app.domain.character import Character, CharacterId, CharacterKind
from app.domain.embedding import Similarity
from app.domain.recommendation import Recommendation

# 推薦項目の5項目（R-5）。順序ではなく集合として固定する。
_EXPECTED_ITEM_FIELDS = {
    "character_id",
    "display_name",
    "rank",
    "similarity",
    "character_kind",
}

# 丸めれば必ず崩れる桁数を持つ値。R-7 の「生値で返る」を往復で確かめる。
_UNROUNDED_SIMILARITY = 0.4213456789012345


def _recommendation(*similarities: float) -> Recommendation:
    """類似度を指定して domain の `Recommendation` を作る（整列は生成口が行う）。"""
    return Recommendation.from_scored(
        [
            (
                Character(
                    id=CharacterId(f"char-{chr(ord('a') + position)}"),
                    display_name=f"表示名{position}",
                    kind=CharacterKind.PRODUCER if position == 0 else CharacterKind.IDOL,
                ),
                Similarity(similarity),
            )
            for position, similarity in enumerate(similarities)
        ]
    )


def _iter_schema_nodes(node: object) -> list[dict[str, object]]:
    """JSON スキーマを再帰的に走査し、すべての dict ノードを平坦に集める。"""
    collected: list[dict[str, object]] = []
    if isinstance(node, dict):
        entries = cast(dict[str, object], node)
        collected.append(entries)
        for child in entries.values():
            collected.extend(_iter_schema_nodes(child))
    elif isinstance(node, list):
        for child in cast(list[object], node):
            collected.extend(_iter_schema_nodes(child))
    return collected


def _is_number_array(node: dict[str, object]) -> bool:
    """埋め込みベクトルを表せる器（数値の配列）かどうか。"""
    items = node.get("items")
    if node.get("type") != "array" or not isinstance(items, dict):
        return False
    return cast(dict[str, object], items).get("type") == "number"


# --- RecommendRequest（§5.2・G6） ---------------------------------------------------------


def test_リクエスト_余分なキー_拒否される() -> None:
    with pytest.raises(ValidationError):
        RecommendRequest.model_validate({"preference": "元気な子", "limit": 5})


def test_リクエスト_粗い上限ちょうど_受理される() -> None:
    request = RecommendRequest.model_validate({"preference": "あ" * MAX_RAW_PREFERENCE_LENGTH})

    assert len(request.preference) == MAX_RAW_PREFERENCE_LENGTH


def test_リクエスト_粗い上限を1文字超える_拒否される() -> None:
    with pytest.raises(ValidationError):
        RecommendRequest.model_validate({"preference": "あ" * (MAX_RAW_PREFERENCE_LENGTH + 1)})


def test_リクエスト_粗い上限は10000文字である() -> None:
    """G6 の決定値。R-9 の 200 文字とは目的が異なる別の上限である。"""
    assert MAX_RAW_PREFERENCE_LENGTH == 10_000


def test_リクエスト_201文字_DTOでは拒否されない() -> None:
    """R-9 の 200 文字判定は正規化後に domain が行う。DTO に `max_length=200` を付けない。"""
    request = RecommendRequest.model_validate({"preference": "あ" * 201})

    assert len(request.preference) == 201


def test_リクエスト_前後の空白_そのまま保持される() -> None:
    """正規化は domain の `Preference.from_raw` の責務。DTO は生の文字列を運ぶだけ。"""
    request = RecommendRequest.model_validate({"preference": "  元気な子  "})

    assert request.preference == "  元気な子  "


# --- レスポンス DTO の構造（§5.3・R-5・R-14） --------------------------------------------


def test_推薦項目_フィールドがちょうど5項目である() -> None:
    assert set(RecommendationItemResponse.model_fields) == _EXPECTED_ITEM_FIELDS


def test_推薦項目_種別はidolとproducerのみを取る() -> None:
    annotation = RecommendationItemResponse.model_fields["character_kind"].annotation

    assert get_args(annotation) == get_args(Literal["idol", "producer"])


@pytest.mark.parametrize(
    "model",
    [RecommendationResponse, RecommendationItemResponse],
)
def test_レスポンススキーマ_数値配列のフィールドが存在しない(
    model: type[RecommendationResponse] | type[RecommendationItemResponse],
) -> None:
    """R-14 の構造保証: 埋め込みベクトルを表せる `list[float]` の器がどこにも無い。"""
    nodes = _iter_schema_nodes(model.model_json_schema())

    assert not [node for node in nodes if _is_number_array(node)]


def test_レスポンススキーマ_プロフィール文のフィールドが存在しない() -> None:
    nodes = _iter_schema_nodes(RecommendationResponse.model_json_schema())
    keys = {key for node in nodes for key in node}

    assert "profile_text" not in keys
    assert "embedding" not in keys


# --- 変換（domain → DTO） ----------------------------------------------------------------


def test_変換_順位と類似度と種別が写される() -> None:
    response = to_recommendation_response(_recommendation(0.9, 0.5))

    assert [item.rank for item in response.items] == [1, 2]
    assert [item.character_id for item in response.items] == ["char-a", "char-b"]
    assert [item.character_kind for item in response.items] == ["producer", "idol"]


def test_変換_類似度が丸められずに往復する() -> None:
    """R-7: 丸めも 0〜100 への変換も行わない。JSON 往復でビット単位に一致する。"""
    response = to_recommendation_response(_recommendation(_UNROUNDED_SIMILARITY))

    round_tripped = RecommendationResponse.model_validate_json(response.model_dump_json())

    assert round_tripped.items[0].similarity == _UNROUNDED_SIMILARITY


def test_変換_負の類似度もそのまま写される() -> None:
    """R-13: 負値でも負値のまま返る（クリップしない）。"""
    response = to_recommendation_response(_recommendation(-0.1))

    assert response.items[0].similarity == -0.1


def test_変換_出力に余分なキーが現れない() -> None:
    dumped = to_recommendation_response(_recommendation(0.5)).model_dump()

    assert set(dumped) == {"items"}
    assert set(dumped["items"][0]) == _EXPECTED_ITEM_FIELDS


# --- ErrorResponse（§5.4） ---------------------------------------------------------------


def test_エラー応答_codeとmessageのフラットな形である() -> None:
    dumped = ErrorResponse(code="PREFERENCE_EMPTY", message="…").model_dump()

    assert dumped == {"code": "PREFERENCE_EMPTY", "message": "…"}
