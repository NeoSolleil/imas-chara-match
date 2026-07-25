"""実モデルとの契約テスト（tasks.md T33・design.md §9.2）。

**CI からは既定で除外される。** `pyproject.toml` の `addopts = "-m 'not requires_model'"` が
本モジュールのテストを**デセレクト**する（`pytestmark` の `requires_model` マーカー）。
手動実行は次のとおり:

```
uv sync --extra embedding      # torch を含む数百MB。CI では実行しない
uv run pytest -m requires_model
```

## import をモジュールの先頭に置かない理由

マーカーによるデセレクトは**収集（＝モジュールの import）の後**に効く。
`sentence_transformers` をモジュールの先頭で import すると、extra 未導入の環境では
デセレクトされる前に `ModuleNotFoundError` で**収集が落ちる**（既定の `uv run pytest` が
壊れる）。したがって import は必ず**フィクスチャの中**で `pytest.importorskip` を通す。
extra 未導入で `-m requires_model` を指定した場合は、理由付きの **skip** になる。

## ここで何を確かめるか

design.md §9.2 の5点に絞る。K1（`ruri-v3-pt-30m` の取り違え）と K2（prefix 規約）は
実モデル無しでも `tests/infrastructure/test_config.py`・`tests/scripts/` が固定しており、
本モジュールはその**最終確認**と「実際に 256 次元が返る」ことの確認を担う。

あわせて、**テストダブルでは原理的に確かめられない外部の不変条件**をここで固定する。

- **バッチの順序が保存される**（最重要）: `SentenceTransformer.encode` はバッチ処理の
  ために内部で入力を長さ順にソートし、返す前に元の順序へ復元する。
  `scripts.build_embedding_index` の `zip(ordered, vectors, strict=True)` はこの復元が
  効いていることを前提にしている。ここがズレると**全キャラクターの推薦が静かに壊れる**が、
  テストダブルは順序を保つので単体テストでは検出できない。
- **モデルが入力を区別する**: 次元と再現性だけを見ていると、あらゆる入力に同じベクトルを
  返す壊れたモデルでも緑になる。この feature の正確性はここに乗っている。
- **正規化が効く**: `normalize_embeddings=True` の戻り値の L2 ノルムが 1 であること
  （design.md §2.1-3。類似度をコサイン類似度として扱う前提）。
"""

import math
import time
from collections.abc import Callable, Sequence
from typing import Final, Protocol, cast, overload

import pytest

from app.infrastructure.config import DOCUMENT_PREFIX, QUERY_PREFIX, Settings

pytestmark = pytest.mark.requires_model

_MISSING_EXTRA: Final = (
    "embedding extra が未導入。`uv sync --extra embedding` の後に "
    "`uv run pytest -m requires_model` を実行する"
)

# design.md §2 の確定事項。**`cl-nagoya/ruri-v3-pt-30m`（事前学習版）ではない**（K1）。
EXPECTED_MODEL_ID: Final = "cl-nagoya/ruri-v3-30m"
EXPECTED_DIMENSION: Final = 256


# 正規化されたベクトル同士の内積（＝コサイン類似度）に許す誤差。float32 の推論を
# Python の float へ写す往復ぶんを見込む。
_TOLERANCE: Final = 1e-6

# 意味的に近い対・遠い対（**実キャラクターは使わない**。ここはモデルの性質の確認であって
# 推薦結果の期待値ではない）。
_NEAR_A: Final = "犬を散歩させるのが好きだ"
_NEAR_B: Final = "毎朝、飼い犬と一緒に歩いている"
_FAR: Final = "確定申告の書類を郵送した"

# バッチ内で長さが大きく違う2文。長さ順ソートが入力順と食い違う並びにしてある。
_LONG_SENTENCE: Final = "落ち着いた雰囲気で、努力を人に見せずに続けるところに惹かれている"
_SHORT_SENTENCE: Final = "元気な子"


class SentenceEncoder(Protocol):
    @overload
    def encode(self, sentences: str, *, normalize_embeddings: bool) -> Sequence[float]: ...

    @overload
    def encode(
        self, sentences: list[str], *, normalize_embeddings: bool
    ) -> Sequence[Sequence[float]]: ...

    def encode(
        self, sentences: str | list[str], *, normalize_embeddings: bool
    ) -> Sequence[float] | Sequence[Sequence[float]]: ...


@pytest.fixture(scope="module")
def settings() -> Settings:
    return Settings()


@pytest.fixture(scope="module")
def encoder(settings: Settings) -> SentenceEncoder:
    """実モデルを1回だけロードする（重い。モジュール内で共有する）。"""
    module = pytest.importorskip("sentence_transformers", reason=_MISSING_EXTRA)
    factory = cast(Callable[[str], SentenceEncoder], module.SentenceTransformer)
    return factory(settings.embedding_model_id)


def _encode(encoder: SentenceEncoder, text: str) -> list[float]:
    return [float(value) for value in encoder.encode(text, normalize_embeddings=True)]


def _encode_batch(encoder: SentenceEncoder, texts: list[str]) -> list[list[float]]:
    return [
        [float(value) for value in vector]
        for vector in encoder.encode(texts, normalize_embeddings=True)
    ]


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    """正規化済みベクトル同士の内積。`ruri_embedder` と同じ扱い方をする。"""
    return math.fsum(a * b for a, b in zip(left, right, strict=True))


def _norm(vector: Sequence[float]) -> float:
    return math.sqrt(math.fsum(value * value for value in vector))


def test_モデル識別子_設定値がruri_v3_30mでありpt版でない(settings: Settings) -> None:
    """K1 の最終確認。`-pt-` は未ファインチューニングの事前学習版で、品質が異なる。"""
    assert settings.embedding_model_id == EXPECTED_MODEL_ID
    assert "-pt-" not in settings.embedding_model_id


def test_埋め込みモデル_ロードして符号化まで到達できる(encoder: SentenceEncoder) -> None:
    """`is not None` は恒真になる。実際に `encode` が呼べて有限の値が返るところまで見る。"""
    vector = _encode(encoder, QUERY_PREFIX + _SHORT_SENTENCE)

    assert vector
    assert all(math.isfinite(value) for value in vector)


def test_好み入力の埋め込み_次元が256(encoder: SentenceEncoder, settings: Settings) -> None:
    vector = _encode(encoder, QUERY_PREFIX + "元気で明るいアイドル")

    assert len(vector) == EXPECTED_DIMENSION
    assert len(vector) == settings.embedding_dimension


def test_プロフィール文の埋め込み_次元が256(encoder: SentenceEncoder) -> None:
    """文書側 prefix でも同じ次元が返る（生成スクリプトが書き出す次元）。"""
    vector = _encode(encoder, DOCUMENT_PREFIX + "明るく前向きな性格のアイドル")

    assert len(vector) == EXPECTED_DIMENSION


def test_同一の好み入力_同一のベクトルが返る(encoder: SentenceEncoder) -> None:
    """R-25 の実モデル側の裏付け。"""
    text = QUERY_PREFIX + "元気で明るいアイドル"

    assert _encode(encoder, text) == _encode(encoder, text)


def test_バッチ符号化_入力の順序が保存される(encoder: SentenceEncoder) -> None:
    """`encode` は内部で入力を長さ順にソートし、返す前に元の順序へ復元する。

    `scripts.build_embedding_index` は `zip(ordered, vectors, strict=True)` で
    `character_id` とベクトルを対応づけており、この復元が前提になっている。ここが崩れると
    全キャラクターの推薦が静かに壊れる（例外もエラーも出ない）。テストダブルは順序を
    保つため、**実モデルでしか確かめられない**。

    長さの大きく違う2文を、長い方を先にして渡す（内部のソート順と入力順が食い違う並び）。
    """
    long_text = DOCUMENT_PREFIX + _LONG_SENTENCE
    short_text = DOCUMENT_PREFIX + _SHORT_SENTENCE

    batch = _encode_batch(encoder, [long_text, short_text])
    individually = [_encode(encoder, long_text), _encode(encoder, short_text)]

    assert len(batch) == 2
    for row, expected in zip(batch, individually, strict=True):
        assert row == pytest.approx(expected, abs=_TOLERANCE)


def test_符号化_入力の違いがベクトルに現れる(encoder: SentenceEncoder) -> None:
    """次元・再現性だけでは「常に同じベクトルを返す壊れたモデル」を通してしまう。

    意味的に近い対の類似度が、遠い対の類似度より高いことを表明する。
    （閾値は置かない。モデル更新のたびに揺れる絶対値ではなく、**大小関係**だけを見る。）
    """
    near_a = _encode(encoder, QUERY_PREFIX + _NEAR_A)
    near_b = _encode(encoder, QUERY_PREFIX + _NEAR_B)
    far = _encode(encoder, QUERY_PREFIX + _FAR)

    assert _cosine(near_a, near_b) > _cosine(near_a, far)


def test_符号化_normalize_embeddingsが真ならL2ノルムが1(encoder: SentenceEncoder) -> None:
    """コサイン類似度を内積で計算してよい根拠（design.md §2.1-3）。"""
    for text in (QUERY_PREFIX + _NEAR_A, DOCUMENT_PREFIX + _LONG_SENTENCE):
        assert _norm(_encode(encoder, text)) == pytest.approx(1.0, abs=_TOLERANCE)


def test_prefix付きの推論_タイムアウト時間内に返る(
    encoder: SentenceEncoder, settings: Settings
) -> None:
    """R-28 のタイムアウト（既定5秒）に対し、実推論が十分に速いことを確認する。"""
    started = time.perf_counter()
    _encode(encoder, QUERY_PREFIX + "落ち着いていて努力家なアイドル")
    elapsed = time.perf_counter() - started

    assert elapsed < settings.inference_timeout_seconds
