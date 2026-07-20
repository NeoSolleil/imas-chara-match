"""T09: `EmbeddingIndex`（design.md §3.2・R-17・R-21・R-26）。

`CharacterId` 昇順で保持することが、ファイル中の並びやプロセス再起動に左右されない
決定性（R-26）の土台になる。整列は生成口の責務。
"""

import pytest

from app.domain.character import CharacterId
from app.domain.embedding import Embedding
from app.domain.embedding_index import EmbeddingIndex
from app.domain.errors import DomainError, ErrorCode

MODEL_ID = "cl-nagoya/ruri-v3-30m"


def entry(identifier: str, first: float = 1.0) -> tuple[CharacterId, Embedding]:
    return (CharacterId(identifier), Embedding((first, 0.5, 0.25)))


def test_モデル識別子と次元と要素を保持する() -> None:
    index = EmbeddingIndex.from_entries(MODEL_ID, 3, [entry("char-a")])

    assert index.model_id == MODEL_ID
    assert index.dimension == 3
    assert len(index.entries) == 1


def test_0件は拒否される() -> None:
    """R-21: 空の一覧ではなく失敗を返す。"""
    with pytest.raises(DomainError) as exc_info:
        EmbeddingIndex.from_entries(MODEL_ID, 3, [])

    assert exc_info.value.code is ErrorCode.EMBEDDING_INDEX_EMPTY


def test_次元が混在すると拒否される() -> None:
    """R-17。"""
    entries = [entry("char-a"), (CharacterId("char-b"), Embedding((1.0, 0.0)))]

    with pytest.raises(DomainError) as exc_info:
        EmbeddingIndex.from_entries(MODEL_ID, 3, entries)

    assert exc_info.value.code is ErrorCode.EMBEDDING_DIMENSION_MISMATCH


def test_宣言した次元と要素の次元が違うと拒否される() -> None:
    """R-17。"""
    with pytest.raises(DomainError) as exc_info:
        EmbeddingIndex.from_entries(MODEL_ID, 256, [entry("char-a")])

    assert exc_info.value.code is ErrorCode.EMBEDDING_DIMENSION_MISMATCH


def test_識別子が重複すると拒否される() -> None:
    entries = [entry("char-a", 1.0), entry("char-a", 0.9)]

    with pytest.raises(DomainError) as exc_info:
        EmbeddingIndex.from_entries(MODEL_ID, 3, entries)

    assert exc_info.value.code is ErrorCode.EMBEDDING_INDEX_UNAVAILABLE


def test_ファイル中の並びに関わらず識別子の昇順で保持される() -> None:
    """R-26: 並びが決定的になる。"""
    entries = [entry("char-c"), entry("char-a"), entry("char-b")]

    index = EmbeddingIndex.from_entries(MODEL_ID, 3, entries)

    assert [identifier.value for identifier, _ in index.entries] == [
        "char-a",
        "char-b",
        "char-c",
    ]


def test_並びを入れ替えても同一のインデックスになる() -> None:
    """R-26。"""
    forward = EmbeddingIndex.from_entries(
        MODEL_ID, 3, [entry("char-a"), entry("char-b"), entry("char-c")]
    )
    backward = EmbeddingIndex.from_entries(
        MODEL_ID, 3, [entry("char-c"), entry("char-b"), entry("char-a")]
    )

    assert forward == backward


def test_識別子集合を取得できる() -> None:
    index = EmbeddingIndex.from_entries(MODEL_ID, 3, [entry("char-b"), entry("char-a")])

    assert index.character_ids == frozenset({CharacterId("char-a"), CharacterId("char-b")})


def test_事後条件_昇順でない並びの直接構築は拒否される() -> None:
    entries = (entry("char-b"), entry("char-a"))

    with pytest.raises(ValueError):
        EmbeddingIndex(model_id=MODEL_ID, dimension=3, entries=entries)
