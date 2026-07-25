"""`Embedder` ポートの具象（design.md §2・§7.1・§9.1）。

**遅延 import である。** `sentence_transformers` と `torch` は `load()` の中で読み込む。
これらは `embedding` extra（§9.1）にのみ含まれ、CI・pre-commit の通常の同期では入らない。
モジュールレベルで import すると extra 未導入の環境でテストが収集すらできなくなるため、
**モジュールの import は必ず成功し、使用不能はロード時に `EMBEDDING_MODEL_UNAVAILABLE`
として現れる**構造にしてある（C2・R-27 と同じ経路）。

**prefix は `config.py` の定数を参照する**（C1・K2）。ここで文字列を直書きすると、
埋め込み生成スクリプト側（`"検索文書: "`）とランタイム側が別々に変わりうる。
どちらの側かという情報は `embed_preference` というメソッド名が運んでおり、
その語も文字列も application より内側には現れない（D6）。

**`encode()` は自動では正規化しない**（design.md §2.1-3）。`modules.json` は
Transformer → Pooling のみで `Normalize` を含まないため、`normalize_embeddings=True` を
**明示**する。

**R-27**: ロード失敗の元例外の型・メッセージ・スタックは**サーバ側ログにのみ**記録し、
レスポンス（＝`DomainError.message`）には載せない。
"""

import importlib
import logging
from collections.abc import Callable, Iterable
from typing import Final, Protocol, cast

from app.domain.embedding import Embedding
from app.domain.errors import DomainError, ErrorCode
from app.infrastructure.config import QUERY_PREFIX

logger: Final = logging.getLogger(__name__)

# 推論スレッド数の既定。1リクエスト1本の推論を1ワーカーで直列に回す構成（NFR-2・G4）では、
# BLAS 側のスレッドを増やしても意味が薄く、スレッド爆発の害の方が大きい。
DEFAULT_NUM_THREADS: Final = 1


class SentenceEncoder(Protocol):
    """`SentenceTransformer` のうち、本モジュールが使う部分だけの形。"""

    def encode(self, sentences: str, *, normalize_embeddings: bool) -> Iterable[float]: ...


class RuriEmbedder:
    """Ruri v3 による好み入力の埋め込み器。"""

    def __init__(self, model_id: str, *, num_threads: int = DEFAULT_NUM_THREADS) -> None:
        self._model_id = model_id
        self._num_threads = num_threads
        self._model: SentenceEncoder | None = None

    def load(self) -> None:
        """埋め込みモデルを構築する。**起動時に1回だけ呼ぶ**（R-19）。

        Raises:
            DomainError: 依存が未導入、またはモデルの初期化に失敗した場合
                （`EMBEDDING_MODEL_UNAVAILABLE`）。呼び出し元（composition root）は
                これを捕捉し、アプリ自体は起動させる（design.md §7.2）。
        """
        try:
            _set_num_threads(self._num_threads)
            self._model = _build_sentence_transformer(self._model_id)
        except Exception:
            # 元例外の型・メッセージ・スタックはここ（サーバ側ログ）にだけ残す（R-27）。
            # 送出する `DomainError` は固定テンプレートで、モデル名もパスも含まない。
            logger.exception(
                "embedding model failed to load",
                extra={"error_code": ErrorCode.EMBEDDING_MODEL_UNAVAILABLE.value},
            )
            # ここは `from None` で足りる（`_json_reading.unavailable` の注記との違い）。
            # `from None` は `__context__` を残すため、**保持される**失敗には不十分である。
            # この `DomainError` は保持されない — 起動時は composition root の
            # `suppress(DomainError)` が捨て、リクエスト経路の `embed_preference` は
            # 毎回新しい `DomainError` を作る。到達可能な寿命が呼び出しの中で閉じている。
            raise DomainError(ErrorCode.EMBEDDING_MODEL_UNAVAILABLE) from None

    def embed_preference(self, text: str) -> Embedding:
        """正規化済みの好み入力を、クエリ側の埋め込みとして返す。

        Raises:
            DomainError: モデルが未ロードの場合（`EMBEDDING_MODEL_UNAVAILABLE`）。
                ロードに失敗した状態でもアプリは起動しているため、この経路が
                リクエストのたびに同じ失敗を返す（R-27）。
        """
        if self._model is None:
            raise DomainError(ErrorCode.EMBEDDING_MODEL_UNAVAILABLE)

        vector = self._model.encode(QUERY_PREFIX + text, normalize_embeddings=True)
        return Embedding(tuple(float(value) for value in vector))


def _build_sentence_transformer(model_id: str) -> SentenceEncoder:
    """`sentence_transformers` を遅延 import してモデルを構築する。"""
    module = importlib.import_module("sentence_transformers")
    factory = cast(Callable[[str], SentenceEncoder], module.SentenceTransformer)
    return factory(model_id)


def _set_num_threads(num_threads: int) -> None:
    """`torch` のスレッド数を明示設定する（design.md §7.3）。"""
    torch = importlib.import_module("torch")
    cast(Callable[[int], None], torch.set_num_threads)(num_threads)
