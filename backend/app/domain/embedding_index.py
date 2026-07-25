"""事前計算した埋め込みの集合（design.md §3.2・R-17・R-21・R-26）。

不変条件:

- 1件以上（`EMBEDDING_INDEX_EMPTY`・R-21）
- 全 `Embedding` が宣言された次元と一致し混在しない（`EMBEDDING_DIMENSION_MISMATCH`・R-17）
- `CharacterId` が重複しない
- **`CharacterId` の昇順で保持**（整列は生成口 `from_entries` の責務・R-26）

昇順保持により、ファイル中の並びやプロセス再起動に関わらず、走査順が固定される。
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.domain.character import CharacterId
from app.domain.embedding import Embedding
from app.domain.errors import DomainError, ErrorCode

IndexEntry = tuple[CharacterId, Embedding]


@dataclass(frozen=True, slots=True)
class EmbeddingIndex:
    """全キャラクターの埋め込みと、その生成元のモデル識別子・次元。"""

    model_id: str
    dimension: int
    entries: tuple[IndexEntry, ...]

    def __post_init__(self) -> None:
        self._verify_not_empty()
        self._verify_unique_ids()
        self._verify_uniform_dimension()
        self._verify_sorted_by_character_id()

    @classmethod
    def from_entries(
        cls, model_id: str, dimension: int, entries: Iterable[IndexEntry]
    ) -> "EmbeddingIndex":
        ordered = tuple(sorted(entries, key=lambda entry: entry[0].value))
        return cls(model_id=model_id, dimension=dimension, entries=ordered)

    @property
    def character_ids(self) -> frozenset[CharacterId]:
        return frozenset(identifier for identifier, _ in self.entries)

    def _verify_not_empty(self) -> None:
        if not self.entries:
            raise DomainError(ErrorCode.EMBEDDING_INDEX_EMPTY)

    def _verify_unique_ids(self) -> None:
        identifiers = [identifier for identifier, _ in self.entries]
        if len(set(identifiers)) != len(identifiers):
            # データ不備であり実装のバグではないため、503 へ写像されるコードを用いる。
            raise DomainError(ErrorCode.EMBEDDING_INDEX_UNAVAILABLE)

    def _verify_uniform_dimension(self) -> None:
        for _, embedding in self.entries:
            if embedding.dimension != self.dimension:
                raise DomainError(
                    ErrorCode.EMBEDDING_DIMENSION_MISMATCH,
                    expected_dimension=self.dimension,
                    actual_dimension=embedding.dimension,
                )

    def _verify_sorted_by_character_id(self) -> None:
        identifiers = [identifier.value for identifier, _ in self.entries]
        if identifiers != sorted(identifiers):
            # 整列は `from_entries` が済ませている。ここに来るのは実装のバグ。
            raise ValueError("embedding index entries must be sorted by character_id")
