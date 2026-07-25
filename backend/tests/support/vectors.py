"""目標コサイン値をもつ埋め込みを構成するビルダー（T12・論点 O3）。

**なぜ必要か**: 受け入れシナリオは「キャラクターA の類似度が 0.90 になる埋め込みが
置かれている」と書かれている。実モデル・実データ無しでこれを用意するには、
**任意のコサイン値をもつベクトルを作れる**必要がある（C2）。

**構成**: 好み入力側の単位ベクトル `q` を固定し、`q` と直交する
単位ベクトル `p = e_axis`（`axis >= 2`）を使って

    v = t * q + sqrt(1 - t^2) * p

とすると `|v| = 1`・`q・v = t` なので `cos(q, v) = t` になる。

**`q` を 1-hot（`e_0`）にしない理由**（R-15 の走査可能性）:
好み入力側のベクトルも「埋め込みベクトル」であり、応答やログへ漏れてはならない。
しかも候補側がプロフィール文由来なのに対し、**好み入力側はユーザーが書いた文そのもの
に由来する**。`e_0` は成分が `1.0` と `0.0` しかなく、漏洩走査に使える特徴的な値を
持たないため、「漏れても誰も気づかない」死角になる。そこで `q` を軸0・軸1 に
`(2, 3)` の比で張った単位ベクトルへ**基底ごと回した**。コサイン類似度は基底の
取り方に依存しないので目標値 `t` はそのまま保たれ、`q` の成分
（`0.5547001962252291` / `0.8320502943378437`）は候補側のどの成分とも重ならない
特徴的な値になる（`test_vectors.py` がこの性質を主張する）。

**副作用として `v[0]` はもう類似度そのものではない**（`t * q[0]` になる）。
漏洩走査（`test_data_leakage.py`）は「正規の出力（類似度）と重なる走査語」を
`v[0]` で代用せず、実際の類似度から採ること。

**誤差**: 平方根が絡むため厳密一致にはならない（相対誤差 1e-16 程度）。
比較は `is_similarity_close`（`math.isclose(rel_tol=1e-9)`）で行う。
一方、**同じ目標値からは同一のベクトルが決定的に生成される**ため、
同値タイ（R-3）は同じ目標値を2つの識別子に与えるだけで**厳密一致**になる。
"""

import math
from typing import Final

from app.domain.embedding import Embedding

DEFAULT_DIMENSION: Final = 256

# 類似度の比較に用いる相対許容誤差（tasks.md §5.3 の決定 O3）。
# 丸め・0〜100 変換をしていないことを十分に保証しつつ、構成上の平方根誤差を吸収する。
SIMILARITY_REL_TOL: Final = 1e-9

# 好み入力側のベクトルが張る軸と、その比。1-hot を避けて特徴的な成分値を作る（R-15）。
QUERY_AXES: Final = (0, 1)
QUERY_WEIGHTS: Final = (2.0, 3.0)

# 候補側が使える直交軸の下限（＝既定値）。好み入力側が張る軸は使えない。
DEFAULT_ORTHOGONAL_AXIS: Final = 2


def query_values(dimension: int = DEFAULT_DIMENSION) -> tuple[float, ...]:
    """好み入力側の単位ベクトル `q`（軸0・軸1 に `QUERY_WEIGHTS` の比で張る）。"""
    norm = math.hypot(*QUERY_WEIGHTS)
    values = [0.0] * dimension
    for axis, weight in zip(QUERY_AXES, QUERY_WEIGHTS, strict=True):
        values[axis] = weight / norm
    return tuple(values)


def query_embedding(dimension: int = DEFAULT_DIMENSION) -> Embedding:
    """好み入力側の埋め込み。候補側の類似度はすべてこれとの間で測る。"""
    return Embedding(query_values(dimension))


def values_with_similarity(
    target: float,
    *,
    dimension: int = DEFAULT_DIMENSION,
    axis: int = DEFAULT_ORTHOGONAL_AXIS,
) -> tuple[float, ...]:
    """`query_values()` とのコサイン類似度が `target` になるベクトルを返す。"""
    if not -1.0 <= target <= 1.0:
        raise ValueError("target similarity must be within -1..1")
    if not DEFAULT_ORTHOGONAL_AXIS <= axis < dimension:
        raise ValueError("orthogonal axis must differ from the query axes and fit the dimension")

    # `t * q` は好み入力側の張る軸にしか成分を持たないので、直交軸を上書きしても衝突しない。
    values = [target * component for component in query_values(dimension)]
    values[axis] = math.sqrt(1.0 - target * target)
    return tuple(values)


def embedding_with_similarity(
    target: float,
    *,
    dimension: int = DEFAULT_DIMENSION,
    axis: int = DEFAULT_ORTHOGONAL_AXIS,
) -> Embedding:
    """`query_embedding()` との類似度が `target` になる埋め込みを返す。"""
    return Embedding(values_with_similarity(target, dimension=dimension, axis=axis))


def zero_norm_values(dimension: int = DEFAULT_DIMENSION) -> tuple[float, ...]:
    """ノルム0のベクトル値（R-24 の不備版）。

    **「ノルム0の `Embedding`」というオブジェクトは存在しない**（構築時の不変条件で
    `EMBEDDING_ZERO_NORM` になる）。不備版フィクスチャはこの生値を渡し、
    構築が失敗することとして表現する。
    """
    return (0.0,) * dimension


def is_similarity_close(actual: float, expected: float) -> bool:
    """類似度の比較（O3 の決定: 相対許容誤差 1e-9）。"""
    return math.isclose(actual, expected, rel_tol=SIMILARITY_REL_TOL)
