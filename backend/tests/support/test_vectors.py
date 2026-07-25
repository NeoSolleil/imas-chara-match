"""T12: 類似度ビルダーの自己テスト（KT3・論点 O3）。

ビルダーは「キャラクターA の類似度が 0.90 になる埋め込み」を作る道具であり、
**Phase 6 の受け入れシナリオ全体がこの正しさに乗る**。したがってビルダー自身に
自己テストを課す（生成した埋め込みの `cosine_similarity` が目標値に一致すること）。

構成: 好み入力側の単位ベクトル `q` を固定し、`q` と直交する単位ベクトル `p` を使って
`v = t*q + sqrt(1 - t^2)*p` を作る。すると `cos(q, v) = t` になる。

平方根が絡むため厳密一致はできない。比較は **O3 の決定どおり
`math.isclose(rel_tol=1e-9)`**（丸め・0〜100 変換をしていないことを十分に保証する精度）。
**同値タイ（R-3）だけは同一ベクトルを2識別子に割り当てて厳密一致させる。**
"""

import math

import pytest

from app.domain.embedding import Embedding, cosine_similarity
from app.domain.errors import DomainError, ErrorCode
from tests.support.vectors import (
    DEFAULT_DIMENSION,
    QUERY_AXES,
    SIMILARITY_REL_TOL,
    embedding_with_similarity,
    is_similarity_close,
    query_embedding,
    query_values,
    values_with_similarity,
    zero_norm_values,
)

# シナリオ本文に現れる値（0.90・0.83419・0.83421・0.75・0.4213・0.05・-0.10）と境界値。
TARGETS = [1.0, 0.90, 0.83421, 0.83419, 0.75, 0.4213, 0.05, 0.0, -0.10, -0.999, -1.0]


@pytest.mark.parametrize("target", TARGETS)
def test_生成した埋め込みの類似度が目標値に一致する(target: float) -> None:
    actual = cosine_similarity(query_embedding(), embedding_with_similarity(target)).value
    assert is_similarity_close(actual, target)


@pytest.mark.parametrize("target", TARGETS)
def test_許容誤差は相対1e_9である(target: float) -> None:
    actual = cosine_similarity(query_embedding(), embedding_with_similarity(target)).value
    assert math.isclose(actual, target, rel_tol=SIMILARITY_REL_TOL)
    assert SIMILARITY_REL_TOL == 1e-9


def test_同じ目標値からは同一ベクトルが生成される_同値タイの厳密一致() -> None:
    # R-3 の同値タイは「僅差」ではなく**厳密な同値**でなければならない。
    left = embedding_with_similarity(0.75)
    right = embedding_with_similarity(0.75)
    assert left.values == right.values
    query = query_embedding()
    assert cosine_similarity(query, left).value == cosine_similarity(query, right).value


def test_目標値の大小関係が類似度の大小関係として保たれる() -> None:
    query = query_embedding()
    values = [
        cosine_similarity(query, embedding_with_similarity(target)).value
        for target in (0.90, 0.70, 0.50)
    ]
    assert values == sorted(values, reverse=True)


def test_僅差の目標値も別の値として区別できる() -> None:
    query = query_embedding()
    lower = cosine_similarity(query, embedding_with_similarity(0.83419)).value
    upper = cosine_similarity(query, embedding_with_similarity(0.83421)).value
    assert lower < upper


def test_生成した埋め込みは既定で256次元である() -> None:
    assert DEFAULT_DIMENSION == 256
    assert embedding_with_similarity(0.5).dimension == 256
    assert query_embedding().dimension == 256


def test_次元を指定して生成できる() -> None:
    assert embedding_with_similarity(0.5, dimension=8).dimension == 8
    assert query_embedding(dimension=8).dimension == 8


def test_直交軸を変えると別ベクトルになるが類似度は同じ() -> None:
    query = query_embedding()
    first = embedding_with_similarity(0.5, axis=2)
    second = embedding_with_similarity(0.5, axis=3)
    assert first.values != second.values
    assert is_similarity_close(cosine_similarity(query, first).value, 0.5)
    assert is_similarity_close(cosine_similarity(query, second).value, 0.5)


def test_好み入力側のベクトルは単位ベクトルである() -> None:
    assert is_similarity_close(query_embedding().norm, 1.0)


def test_好み入力側のベクトルは走査可能な特徴的成分を持つ() -> None:
    """R-15 の走査可能性を支える性質。

    好み入力側のベクトルが `1.0` と `0.0` だけでできていると、漏洩走査に使える
    特徴的な値が無く、**漏れても検出できない**。成分は正規の出力語彙（類似度・順位）
    と衝突しない多桁の値でなければならない。
    """
    nonzero = [value for value in query_embedding().values if value]

    assert len(nonzero) == len(QUERY_AXES)
    # 17桁の `repr` を持つ＝正規の出力に偶然現れない値であることの機械的な代理指標。
    assert all(len(repr(value)) >= 18 for value in nonzero), [repr(value) for value in nonzero]


@pytest.mark.parametrize("target", TARGETS)
def test_好み入力側の成分は候補側のベクトルに現れない(target: float) -> None:
    """走査語として候補側と区別できること。重なると漏洩の出所を切り分けられない。

    `target = 1.0`（＝好み入力そのもの）だけは定義上一致するので対象外。
    """
    if target == 1.0:
        return
    query_components = {value for value in query_values() if value}

    assert query_components.isdisjoint(values_with_similarity(target))


@pytest.mark.parametrize("axis", [0, 1])
def test_直交軸に好み入力側の軸を指定できない(axis: int) -> None:
    with pytest.raises(ValueError):
        values_with_similarity(0.5, axis=axis)


@pytest.mark.parametrize("target", [1.5, -1.5])
def test_値域外の目標値は呼び出し側のバグとして拒否される(target: float) -> None:
    with pytest.raises(ValueError):
        values_with_similarity(target)


def test_ノルム0の値はEmbeddingの構築時点で拒否される() -> None:
    # ノルム0は `Embedding` の不変条件なので「ノルム0の Embedding」は作れない。
    # 不備版フィクスチャは**構築時の DomainError** として表現する（R-24）。
    values = zero_norm_values()
    assert values == (0.0,) * DEFAULT_DIMENSION
    with pytest.raises(DomainError) as error:
        Embedding(values)
    assert error.value.code is ErrorCode.EMBEDDING_ZERO_NORM
