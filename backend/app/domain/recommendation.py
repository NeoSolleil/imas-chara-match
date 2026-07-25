"""推薦の順序付き集合（design.md §3.5・R-2〜R-6）。

**「整列してから渡す」のではなく「整列は生成側の責務」にする。**

- 生成口は `Recommendation.from_scored` のみ（`__init__` は直接呼ばない扱い）。
- 整列キーは `(-similarity, character_id)` の**全順序**。同値タイでも一意に決まり、
  入力順にも安定ソートの性質にも依存しない（R-3・R-25・R-26）。
- `__post_init__` が事後条件を再検証する。**生成経路が1つ・整列がその中・事後条件で二重確認**
  の三重で不変条件を守る。

事後条件違反は実データ由来ではなく実装のバグなので `ValueError` を送出する
（`DomainError` は API のエラー応答へ写像されるコードであり、ここでは用いない）。
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.domain.character import Character, CharacterId, CharacterKind
from app.domain.embedding import Similarity


@dataclass(frozen=True, slots=True)
class Rank:
    """推薦における位置。類似度の降順で1から1ずつ増える連番。"""

    value: int

    def __post_init__(self) -> None:
        if self.value < 1:
            raise ValueError("rank must be 1 or greater")


@dataclass(frozen=True, slots=True)
class RecommendationItem:
    """推薦の1要素。**ちょうど5項目**（R-5）。"""

    character_id: CharacterId
    display_name: str
    rank: Rank
    similarity: Similarity
    character_kind: CharacterKind


def _sort_key(pair: tuple[Character, Similarity]) -> tuple[float, str]:
    """類似度の降順・同値時は識別子の昇順（R-2・R-3）。"""
    scored_character, similarity = pair
    return (-similarity.value, scored_character.id.value)


@dataclass(frozen=True, slots=True)
class Recommendation:
    """類似度の降順に整列済みの推薦一覧。"""

    items: tuple[RecommendationItem, ...]

    def __post_init__(self) -> None:
        self._verify_unique_character_ids()
        self._verify_ordering()
        self._verify_sequential_ranks()

    @classmethod
    def from_scored(cls, scored: Iterable[tuple[Character, Similarity]]) -> "Recommendation":
        ordered = sorted(scored, key=_sort_key)
        items = tuple(
            RecommendationItem(
                character_id=scored_character.id,
                display_name=scored_character.display_name,
                rank=Rank(position),
                similarity=similarity,
                character_kind=scored_character.kind,
            )
            for position, (scored_character, similarity) in enumerate(ordered, start=1)
        )
        return cls(items)

    def _verify_unique_character_ids(self) -> None:
        identifiers = [item.character_id for item in self.items]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("recommendation must not contain duplicated character ids")

    def _verify_ordering(self) -> None:
        keys = [(-item.similarity.value, item.character_id.value) for item in self.items]
        if keys != sorted(keys):
            raise ValueError(
                "recommendation must be ordered by similarity desc, then character_id asc"
            )

    def _verify_sequential_ranks(self) -> None:
        ranks = [item.rank.value for item in self.items]
        if ranks != list(range(1, len(self.items) + 1)):
            raise ValueError("recommendation ranks must be a 1-based consecutive sequence")
