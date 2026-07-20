"""T10: 集約ルート `RecommendationCandidates`（design.md §3.4・R-16〜R-24）。

R-16〜R-24 は「キャラクター台帳」と「埋め込みインデックス」の**2つのデータにまたがる整合性**
であり、片方だけ正しくても推薦は成立しない。組み立て時に全検証を通すことで、
**不正な候補集合というオブジェクトがそもそも存在しない**状態を作る。

検証順序（design.md §3.4 の表）は仕様の一部なので、同時に不備を持つ入力で固定する。
"""

import math

import pytest

from app.domain.candidates import RecommendationCandidates
from app.domain.character import Character, CharacterId, CharacterKind
from app.domain.embedding import Embedding
from app.domain.embedding_index import EmbeddingIndex
from app.domain.errors import DomainError, ErrorCode

MODEL_ID = "cl-nagoya/ruri-v3-30m"
DIMENSION = 4
CHARACTER_COUNT = 14


def character(identifier: str, kind: CharacterKind = CharacterKind.IDOL) -> Character:
    return Character(id=CharacterId(identifier), display_name=f"表示名-{identifier}", kind=kind)


def embedding(seed: int) -> Embedding:
    return Embedding(tuple(math.sin(seed * 3 + axis) + 1.5 for axis in range(DIMENSION)))


def characters(count: int = CHARACTER_COUNT) -> list[Character]:
    return [character(f"char-{index:02d}") for index in range(count)]


def index_for(
    catalog: list[Character], model_id: str = MODEL_ID, dimension: int = DIMENSION
) -> EmbeddingIndex:
    # 埋め込みは**識別子から**決めることで、台帳の並び順に依存しないようにする
    # （並びを変えても同じ候補集合になることを検証したいため）。
    entries = [(item.id, embedding(seed_of(item.id.value))) for item in catalog]
    return EmbeddingIndex.from_entries(model_id, dimension, entries)


def seed_of(identifier: str) -> int:
    return sum(ord(character_code) for character_code in identifier)


def assemble(
    catalog: list[Character],
    index: EmbeddingIndex,
    expected_model_id: str = MODEL_ID,
    expected_dimension: int = DIMENSION,
    expected_character_count: int = CHARACTER_COUNT,
) -> RecommendationCandidates:
    return RecommendationCandidates.assemble(
        characters=catalog,
        embedding_index=index,
        expected_model_id=expected_model_id,
        expected_dimension=expected_dimension,
        expected_character_count=expected_character_count,
    )


def unchecked_empty_index() -> EmbeddingIndex:
    """不変条件を迂回して0件のインデックスを作る（**テスト専用**）。

    通常経路では `EmbeddingIndex.from_entries` が0件を弾くため、
    `assemble` の検証1が検証2より先に走ることを確かめる手段がこれしかない。
    """
    index = object.__new__(EmbeddingIndex)
    object.__setattr__(index, "model_id", "別のモデル")
    object.__setattr__(index, "dimension", DIMENSION)
    object.__setattr__(index, "entries", ())
    return index


def test_assemble_整合した候補集合を組み立てられる() -> None:
    catalog = characters()

    candidates = assemble(catalog, index_for(catalog))

    assert len(candidates.characters) == CHARACTER_COUNT
    assert candidates.embedding_index.model_id == MODEL_ID


def test_assemble_検証1_埋め込みが0件だと失敗する() -> None:
    """R-21。"""
    with pytest.raises(DomainError) as exc_info:
        assemble(characters(), unchecked_empty_index())

    assert exc_info.value.code is ErrorCode.EMBEDDING_INDEX_EMPTY


def test_assemble_検証2_モデル識別子が設定と異なると失敗する() -> None:
    """R-16: `ruri-v3-pt-30m` との取り違え（K1）もここで捕捉される。"""
    catalog = characters()

    with pytest.raises(DomainError) as exc_info:
        assemble(catalog, index_for(catalog, model_id="cl-nagoya/ruri-v3-pt-30m"))

    assert exc_info.value.code is ErrorCode.EMBEDDING_MODEL_ID_MISMATCH


def test_assemble_検証3_次元が設定と異なると失敗する() -> None:
    """R-17。"""
    catalog = characters()
    index = index_for(catalog)

    with pytest.raises(DomainError) as exc_info:
        assemble(catalog, index, expected_dimension=256)

    assert exc_info.value.code is ErrorCode.EMBEDDING_DIMENSION_MISMATCH


def test_assemble_検証4_ノルム0は埋め込みの構築時点で捕捉される() -> None:
    """R-24: 集約は再検証しない。不変条件は型が守る（design.md §3.4 の脚注）。"""
    with pytest.raises(DomainError) as exc_info:
        Embedding((0.0,) * DIMENSION)

    assert exc_info.value.code is ErrorCode.EMBEDDING_ZERO_NORM


def test_assemble_検証5_識別子集合が一致しないと失敗する() -> None:
    """R-22。"""
    catalog = characters()
    other = [character("char-99")] + catalog[1:]

    with pytest.raises(DomainError) as exc_info:
        assemble(catalog, index_for(other))

    assert exc_info.value.code is ErrorCode.CHARACTER_ID_SET_MISMATCH


def test_assemble_検証6_件数が14件でないと失敗する() -> None:
    """R-23。"""
    catalog = characters(13)

    with pytest.raises(DomainError) as exc_info:
        assemble(catalog, index_for(catalog))

    assert exc_info.value.code is ErrorCode.CHARACTER_COUNT_MISMATCH


def test_assemble_検証順序_0件はモデル識別子不一致より先に出る() -> None:
    with pytest.raises(DomainError) as exc_info:
        assemble(characters(), unchecked_empty_index())

    assert exc_info.value.code is ErrorCode.EMBEDDING_INDEX_EMPTY


def test_assemble_検証順序_モデル識別子不一致は次元不一致より先に出る() -> None:
    catalog = characters()
    index = index_for(catalog, model_id="cl-nagoya/ruri-v3-pt-30m")

    with pytest.raises(DomainError) as exc_info:
        assemble(catalog, index, expected_dimension=256)

    assert exc_info.value.code is ErrorCode.EMBEDDING_MODEL_ID_MISMATCH


def test_assemble_検証順序_識別子集合不一致は件数不一致より先に出る() -> None:
    catalog = characters(13)
    other = [character("char-99")] + catalog[1:]

    with pytest.raises(DomainError) as exc_info:
        assemble(catalog, index_for(other))

    assert exc_info.value.code is ErrorCode.CHARACTER_ID_SET_MISMATCH


def test_recommend_全14件の推薦を返す() -> None:
    """R-1・R-4。"""
    catalog = characters()
    candidates = assemble(catalog, index_for(catalog))

    recommendation = candidates.recommend(embedding(100))

    assert len(recommendation.items) == CHARACTER_COUNT
    assert len({item.character_id.value for item in recommendation.items}) == CHARACTER_COUNT
    assert [item.rank.value for item in recommendation.items] == list(range(1, 15))


def test_recommend_好み入力の次元が異なると失敗する() -> None:
    """R-17。"""
    catalog = characters()
    candidates = assemble(catalog, index_for(catalog))

    with pytest.raises(DomainError) as exc_info:
        candidates.recommend(Embedding((1.0, 0.0)))

    assert exc_info.value.code is ErrorCode.EMBEDDING_DIMENSION_MISMATCH


def test_recommend_類似度の降順に並ぶ() -> None:
    """R-2。"""
    catalog = characters()
    candidates = assemble(catalog, index_for(catalog))

    recommendation = candidates.recommend(embedding(100))
    values = [item.similarity.value for item in recommendation.items]

    assert values == sorted(values, reverse=True)


def test_recommend_同一入力は毎回同一の結果を返す() -> None:
    """R-25: 走査順が `CharacterId` 昇順に固定されているため再現する。"""
    catalog = characters()
    candidates = assemble(catalog, index_for(catalog))
    query = embedding(100)

    results = [
        [
            (item.character_id.value, item.similarity.value)
            for item in candidates.recommend(query).items
        ]
        for _ in range(10)
    ]

    assert all(result == results[0] for result in results)


def test_recommend_台帳の並びが変わっても同一の結果を返す() -> None:
    """R-26。"""
    catalog = characters()
    forward = assemble(catalog, index_for(catalog))
    shuffled = list(reversed(catalog))
    backward = assemble(shuffled, index_for(shuffled))
    query = embedding(100)

    assert forward.recommend(query) == backward.recommend(query)


def test_recommend_負の類似度も除外せず返す() -> None:
    """R-13: 閾値による除外・フィルタが存在しない。"""
    catalog = characters()
    entries = [(item.id, Embedding((-1.0, -1.0, -1.0, -1.0))) for item in catalog]
    index = EmbeddingIndex.from_entries(MODEL_ID, DIMENSION, entries)
    candidates = assemble(catalog, index)

    recommendation = candidates.recommend(Embedding((1.0, 1.0, 1.0, 1.0)))

    assert len(recommendation.items) == CHARACTER_COUNT
    assert all(item.similarity.value < 0 for item in recommendation.items)
