"""T08: `Rank` / `RecommendationItem` / `Recommendation`（design.md §3.5・R-2〜R-6）。

整列は生成側の責務。生成口は `Recommendation.from_scored` のみで、整列キーは
`(-similarity, character_id)` の**全順序**であるため、同値タイでも入力順に依存しない。
"""

import dataclasses

import pytest

from app.domain.character import Character, CharacterId, CharacterKind
from app.domain.embedding import Similarity
from app.domain.recommendation import Rank, Recommendation, RecommendationItem


def character(identifier: str, kind: CharacterKind = CharacterKind.IDOL) -> Character:
    return Character(id=CharacterId(identifier), display_name=f"表示名-{identifier}", kind=kind)


def scored(*pairs: tuple[str, float]) -> list[tuple[Character, Similarity]]:
    return [(character(identifier), Similarity(value)) for identifier, value in pairs]


def test_rank_1以上の値を保持する() -> None:
    assert Rank(1).value == 1


@pytest.mark.parametrize("value", [0, -1])
def test_rank_1未満は拒否される(value: int) -> None:
    with pytest.raises(ValueError):
        Rank(value)


def test_recommendation_item_5属性のみを持つ() -> None:
    """R-5・R-14: 非公開データのフィールドが構造として存在しない。"""
    field_names = {field.name for field in dataclasses.fields(RecommendationItem)}

    assert field_names == {"character_id", "display_name", "rank", "similarity", "character_kind"}
    assert len(field_names) == 5


def test_from_scored_類似度の降順に並ぶ() -> None:
    """R-2。"""
    recommendation = Recommendation.from_scored(
        scored(("char-b", 0.50), ("char-a", 0.90), ("char-c", 0.70))
    )

    assert [item.character_id.value for item in recommendation.items] == [
        "char-a",
        "char-c",
        "char-b",
    ]


def test_from_scored_僅差でも順位が一意に定まる() -> None:
    """R-2: 小数2桁の表示では同点に見える差でも順序が決まる。"""
    recommendation = Recommendation.from_scored(scored(("char-a", 0.83419), ("char-b", 0.83421)))

    assert [item.character_id.value for item in recommendation.items] == ["char-b", "char-a"]


def test_from_scored_同値のときは識別子の昇順に並ぶ() -> None:
    """R-3。"""
    recommendation = Recommendation.from_scored(
        scored(("char-c", 0.75), ("char-a", 0.75), ("char-b", 0.75))
    )

    assert [item.character_id.value for item in recommendation.items] == [
        "char-a",
        "char-b",
        "char-c",
    ]


def test_from_scored_入力順を変えても結果が同一になる() -> None:
    """R-3・R-25: 安定ソートに頼らず、全順序のキーで一意に決める。"""
    pairs = [("char-c", 0.75), ("char-a", 0.75), ("char-b", 0.90), ("char-d", 0.75)]
    forward = Recommendation.from_scored(scored(*pairs))
    reversed_input = Recommendation.from_scored(scored(*reversed(pairs)))

    assert forward == reversed_input
    assert [item.character_id.value for item in forward.items] == [
        "char-b",
        "char-a",
        "char-c",
        "char-d",
    ]


def test_from_scored_順位は1から連番で振られる() -> None:
    """R-6。"""
    recommendation = Recommendation.from_scored(
        scored(("char-a", 0.9), ("char-b", 0.8), ("char-c", 0.7), ("char-d", 0.6))
    )

    assert [item.rank.value for item in recommendation.items] == [1, 2, 3, 4]


def test_from_scored_表示名と種別を引き継ぐ() -> None:
    """R-5。"""
    pairs = [(character("char-p", CharacterKind.PRODUCER), Similarity(0.9))]

    recommendation = Recommendation.from_scored(pairs)
    item = recommendation.items[0]

    assert item.display_name == "表示名-char-p"
    assert item.character_kind is CharacterKind.PRODUCER


def test_from_scored_負の類似度もそのまま降順に並ぶ() -> None:
    """R-13。"""
    recommendation = Recommendation.from_scored(
        scored(("char-a", -0.30), ("char-b", -0.10), ("char-c", -0.50))
    )

    assert [item.character_id.value for item in recommendation.items] == [
        "char-b",
        "char-a",
        "char-c",
    ]
    assert recommendation.items[0].similarity.value == -0.10


def test_from_scored_識別子が重複すると拒否される() -> None:
    """R-4。"""
    pairs = [
        (character("char-a"), Similarity(0.9)),
        (character("char-a"), Similarity(0.8)),
    ]

    with pytest.raises(ValueError):
        Recommendation.from_scored(pairs)


def test_recommendation_事後条件_降順でない並びは拒否される() -> None:
    items = (
        RecommendationItem(
            character_id=CharacterId("char-a"),
            display_name="A",
            rank=Rank(1),
            similarity=Similarity(0.1),
            character_kind=CharacterKind.IDOL,
        ),
        RecommendationItem(
            character_id=CharacterId("char-b"),
            display_name="B",
            rank=Rank(2),
            similarity=Similarity(0.9),
            character_kind=CharacterKind.IDOL,
        ),
    )

    with pytest.raises(ValueError):
        Recommendation(items)


def test_recommendation_事後条件_同値時に識別子降順だと拒否される() -> None:
    items = (
        RecommendationItem(
            character_id=CharacterId("char-b"),
            display_name="B",
            rank=Rank(1),
            similarity=Similarity(0.5),
            character_kind=CharacterKind.IDOL,
        ),
        RecommendationItem(
            character_id=CharacterId("char-a"),
            display_name="A",
            rank=Rank(2),
            similarity=Similarity(0.5),
            character_kind=CharacterKind.IDOL,
        ),
    )

    with pytest.raises(ValueError):
        Recommendation(items)


def test_recommendation_事後条件_順位が連番でないと拒否される() -> None:
    items = (
        RecommendationItem(
            character_id=CharacterId("char-a"),
            display_name="A",
            rank=Rank(1),
            similarity=Similarity(0.9),
            character_kind=CharacterKind.IDOL,
        ),
        RecommendationItem(
            character_id=CharacterId("char-b"),
            display_name="B",
            rank=Rank(3),
            similarity=Similarity(0.5),
            character_kind=CharacterKind.IDOL,
        ),
    )

    with pytest.raises(ValueError):
        Recommendation(items)


def test_from_scored_14件を扱える() -> None:
    """R-4: 全キャラクターが1回ずつ現れる。"""
    pairs = [(f"char-{index:02d}", 1.0 - index / 100) for index in range(14)]

    recommendation = Recommendation.from_scored(scored(*pairs))

    assert len(recommendation.items) == 14
    assert len({item.character_id.value for item in recommendation.items}) == 14
    assert [item.rank.value for item in recommendation.items] == list(range(1, 15))
