"""T06: `Embedding` / `Similarity` / `cosine_similarity`（design.md §3.2・§3.6・§4.1）。

- `Embedding.__repr__` は数値列を出さない（R-15）。
- 総和は逐次加算で順序を固定し、同一入力に対しビット単位で同一の結果を返す（R-25・R-26）。
- `Similarity` は丸めも 0〜100 変換もしない。数値ノイズのみクランプする（R-7・§3.6）。
"""

import math

import pytest

from app.domain.embedding import Embedding, Similarity, cosine_similarity
from app.domain.errors import DomainError, ErrorCode


def test_embedding_値と次元を保持する() -> None:
    embedding = Embedding((1.0, 0.0, 0.0))

    assert embedding.values == (1.0, 0.0, 0.0)
    assert embedding.dimension == 3


def test_embedding_ノルム0の構築は拒否される() -> None:
    """R-24: 0除算の経路を型の不変条件で断つ。"""
    with pytest.raises(DomainError) as exc_info:
        Embedding((0.0, 0.0, 0.0))

    assert exc_info.value.code is ErrorCode.EMBEDDING_ZERO_NORM


def test_embedding_次元0の構築は拒否される() -> None:
    with pytest.raises(DomainError) as exc_info:
        Embedding(())

    assert exc_info.value.code is ErrorCode.EMBEDDING_ZERO_NORM


@pytest.mark.parametrize(
    "invalid",
    [
        pytest.param(float("nan"), id="nan"),
        pytest.param(float("inf"), id="inf"),
        pytest.param(float("-inf"), id="-inf"),
    ],
)
def test_embedding_非有限な要素を含む構築は拒否される(invalid: float) -> None:
    """R-24: NaN/±Inf はノルム 0 ガードを素通りし、下流の類似度計算を 500 にしてしまう。

    ノルムの有限性を検査すれば、要素ごとのループ無しに全要素の有限性が従属的に決まる
    （NaN 要素はノルムを nan に、±Inf 要素はノルムを inf にする）。
    """
    with pytest.raises(DomainError) as exc_info:
        Embedding((0.6, invalid, 0.8))

    assert exc_info.value.code is ErrorCode.EMBEDDING_ZERO_NORM


def test_embedding_ノルムが無限大になる巨大値の構築は拒否される() -> None:
    """要素自体は有限でも、二乗和が浮動小数点の範囲を超えれば計算は破綻する。"""
    with pytest.raises(DomainError) as exc_info:
        Embedding((1e308, 1e308, 1e308))

    assert exc_info.value.code is ErrorCode.EMBEDDING_ZERO_NORM


def test_embedding_reprに数値列が現れない() -> None:
    """R-15: ログ・例外の文字列化・assert 出力へベクトルが漏れる経路を塞ぐ。"""
    embedding = Embedding((0.123456, -0.654321, 0.5))

    rendered = repr(embedding)

    assert rendered == "Embedding(dimension=3)"
    assert "0.123456" not in rendered
    assert "654321" not in rendered


def test_embedding_書式化してもベクトルが漏れない() -> None:
    embedding = Embedding((0.123456, -0.654321, 0.5))

    assert "0.123456" not in f"{embedding}"
    assert "0.123456" not in str([embedding])


def test_embedding_ノルムを計算できる() -> None:
    assert Embedding((3.0, 4.0)).norm == pytest.approx(5.0)


def test_similarity_値を丸めずに保持する() -> None:
    """R-7: 丸め・0〜100 変換を一切行わない。"""
    similarity = Similarity(0.42131234567891234)

    assert similarity.value == 0.42131234567891234


def test_similarity_負値をそのまま保持する() -> None:
    """R-13: 閾値による除外もフィルタも行わない。"""
    assert Similarity(-0.87).value == -0.87


@pytest.mark.parametrize("value", [1.0, -1.0, 0.0])
def test_similarity_値域内の値をそのまま受理する(value: float) -> None:
    assert Similarity(value).value == value


@pytest.mark.parametrize(
    ("given", "expected"),
    [(1.0000000000000002, 1.0), (-1.0000000000000002, -1.0), (1.0 + 1e-10, 1.0)],
)
def test_similarity_数値ノイズはクランプされる(given: float, expected: float) -> None:
    assert Similarity(given).value == expected


@pytest.mark.parametrize("value", [1.1, -1.1, 2.0])
def test_similarity_許容範囲を超えると値域エラーになる(value: float) -> None:
    with pytest.raises(DomainError) as exc_info:
        Similarity(value)

    assert exc_info.value.code is ErrorCode.SIMILARITY_OUT_OF_RANGE


def test_cosine_similarity_同一方向のベクトルは1になる() -> None:
    a = Embedding((1.0, 0.0, 0.0))
    b = Embedding((2.0, 0.0, 0.0))

    assert cosine_similarity(a, b).value == pytest.approx(1.0)


def test_cosine_similarity_直交するベクトルは0になる() -> None:
    assert cosine_similarity(Embedding((1.0, 0.0)), Embedding((0.0, 1.0))).value == 0.0


def test_cosine_similarity_逆方向のベクトルは負値になる() -> None:
    assert cosine_similarity(Embedding((1.0, 0.0)), Embedding((-1.0, 0.0))).value == -1.0


def test_cosine_similarity_正規化されていないベクトルでも正しい値を返す() -> None:
    """§2.1-3: 保存済みベクトルの正規化を前提にせず、ノルムで割る完全な式を実装する。"""
    a = Embedding((3.0, 4.0))
    b = Embedding((4.0, 3.0))

    assert cosine_similarity(a, b).value == pytest.approx(24.0 / 25.0)


def test_cosine_similarity_次元が異なると次元不一致エラーになる() -> None:
    with pytest.raises(DomainError) as exc_info:
        cosine_similarity(Embedding((1.0, 0.0)), Embedding((1.0, 0.0, 0.0)))

    assert exc_info.value.code is ErrorCode.EMBEDDING_DIMENSION_MISMATCH


def test_cosine_similarity_同一入力はビット単位で同一の結果を返す() -> None:
    """R-25・R-26: 逐次加算で加算順序を固定しているため再現する。"""
    values_a = tuple(math.sin(i) for i in range(256))
    values_b = tuple(math.cos(i) for i in range(256))
    a = Embedding(values_a)
    b = Embedding(values_b)

    results = [cosine_similarity(a, b).value for _ in range(10)]

    assert all(result == results[0] for result in results)
    assert cosine_similarity(Embedding(values_a), Embedding(values_b)).value == results[0]


def test_cosine_similarity_同一ベクトル同士は値域エラーにならず1に収まる() -> None:
    """浮動小数点誤差で 1.0000000000000002 が出ても値域エラーにしない（§3.6）。"""
    for seed in range(20):
        values = tuple(math.sin(seed * 7 + i) for i in range(256))
        embedding = Embedding(values)

        similarity = cosine_similarity(embedding, embedding)

        assert similarity.value <= 1.0
        assert math.isclose(similarity.value, 1.0, rel_tol=1e-9)


def test_cosine_similarity_総和にfsumを使わない() -> None:
    """§4.1: 必要なのは正確さではなく加算順序の固定である。"""
    import inspect

    import app.domain.embedding as embedding_module

    source = inspect.getsource(embedding_module)

    assert "fsum" not in source
