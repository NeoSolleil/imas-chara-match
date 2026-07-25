"""キャラクターの値オブジェクトとエンティティ（design.md §3.2・D2）。

**`Character` は `profile_text` を持たない**。プロフィール文は infrastructure のローダ内で
検証（R-20）した時点で寿命が尽き、domain へ到達しない。フィールドが存在しないことが
R-14／R-15 の構造的な保証になる（design.md §3.7）。
"""

from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True, order=True, slots=True)
class CharacterId:
    """キャラクターの安定した識別子。

    `order=True`: 類似度が同値のときの整列第2キー（R-3）として昇順比較に用いる。
    """

    value: str

    def __post_init__(self) -> None:
        if not self.value:
            # 呼び出し側のバグ（実データ由来の不備はローダが `DomainError` へ変換する）。
            raise ValueError("character_id must not be empty")


class CharacterKind(StrEnum):
    """キャラクター種別。API の `character_kind` はこの値をそのまま用いる。"""

    IDOL = "idol"
    PRODUCER = "producer"


@dataclass(frozen=True, slots=True)
class Character:
    """推薦対象の人物。**プロフィール文・埋め込みベクトルのフィールドを持たない**（D2）。"""

    id: CharacterId
    display_name: str
    kind: CharacterKind

    def __post_init__(self) -> None:
        if not self.display_name:
            raise ValueError("display_name must not be empty")
