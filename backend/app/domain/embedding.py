"""埋め込みベクトル・類似度と、コサイン類似度の計算（design.md §3.2・§3.6・§4.1）。

**コサイン類似度は domain に置き、標準ライブラリのみで実装する**（D1）。
`similarity` はビジネス語彙そのものであり、R-2/R-3/R-7/R-13/R-24 が値と並びを直接規定する。
候補は14件固定・256次元で、1リクエストあたり 3,584 回の積和にすぎない（NFR-1 の支配項ではない）。

総和は**単純な逐次加算**で行う。加算順序が固定されることが、同一入力に対する
ビット単位の再現性（R-25・R-26）の根拠である（正確な総和を与える標準関数は、
順序の固定という目的には不要なので使わない）。
"""

import math
from dataclasses import dataclass

from app.domain.errors import DomainError, ErrorCode

# 浮動小数点の丸め誤差として許容し、±1.0 へクランプする幅（design.md §3.6）。
_SIMILARITY_TOLERANCE = 1e-9


@dataclass(frozen=True, repr=False, slots=True)
class Embedding:
    """固定長の埋め込みベクトル。

    `repr=False` とし `__repr__` を次元だけの表示に固定する。ログ・例外の文字列化・
    pytest の assert 出力に**数値列が出る経路を塞ぐ**ため（R-15・design.md §3.7）。
    """

    values: tuple[float, ...]

    def __post_init__(self) -> None:
        # 不変条件は「有限かつノルム > 0」。ノルムの有限性を検査するだけで、要素ごとの
        # ループ無しに全要素の有限性が従属的に決まる（NaN 要素はノルムを nan に、
        # ±Inf 要素と二乗和の溢れはノルムを inf にする）。
        #
        # NaN を素通しにしてはならない: `nan <= 0.0` は偽なので構築が通ってしまい、
        # 下流の `cosine_similarity` が `SIMILARITY_OUT_OF_RANGE`（＝計算バグ・500）を
        # 投げる。候補データの不備は 503 で出す（ゲート決定 G2）。
        #
        # 次元 0 はノルムも 0 になるため、同一の不変条件で捉えられる。
        if not math.isfinite(self.norm) or self.norm <= 0.0:
            raise DomainError(ErrorCode.EMBEDDING_ZERO_NORM)

    def __repr__(self) -> str:
        return f"Embedding(dimension={self.dimension})"

    @property
    def dimension(self) -> int:
        return len(self.values)

    @property
    def norm(self) -> float:
        total = 0.0
        for value in self.values:
            total += value * value
        return math.sqrt(total)


@dataclass(frozen=True, slots=True)
class Similarity:
    """コサイン類似度の値。値域 -1〜1（R-7）。

    **丸め・0〜100 変換を一切行わない。** 値域を僅かに超える数値ノイズだけを ±1.0 へ
    クランプし、それを超えたら計算式のバグとして送出する（design.md §3.6）。
    """

    value: float

    def __post_init__(self) -> None:
        if -1.0 <= self.value <= 1.0:
            return
        if abs(self.value) <= 1.0 + _SIMILARITY_TOLERANCE:
            object.__setattr__(self, "value", math.copysign(1.0, self.value))
            return
        raise DomainError(ErrorCode.SIMILARITY_OUT_OF_RANGE)


def cosine_similarity(a: Embedding, b: Embedding) -> Similarity:
    """2つの埋め込みのコサイン類似度を返す。

    保存済みベクトルの正規化を前提にせず、ノルムで割る完全な式を実装する（design.md §2.1-3）。
    """
    if a.dimension != b.dimension:
        raise DomainError(
            ErrorCode.EMBEDDING_DIMENSION_MISMATCH,
            expected_dimension=a.dimension,
            actual_dimension=b.dimension,
        )

    dot = 0.0
    for left, right in zip(a.values, b.values, strict=True):
        dot += left * right

    denominator = a.norm * b.norm
    if denominator == 0.0:
        # 到達不能: ノルム 0 は Embedding の不変条件が構築時に排除している（R-24）。
        # 0除算経路が存在しないことを明示するための防御的チェックである。
        raise DomainError(ErrorCode.EMBEDDING_ZERO_NORM)

    return Similarity(dot / denominator)
