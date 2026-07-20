"""埋め込みインデックス（`embedding_index.json`）のローダ（design.md §6.2・§6.3）。

**単一 JSON ファイルである**（D3）。14 × 256 = 3,584 個の float で約 60〜80KB にすぎず、
起動時に1回パースするだけなので、`numpy` を実行時依存に持ち込む理由が無い。
Python の `float` は `repr` ⇄ `float()` が往復で完全一致するため、JSON を経由しても
ビット単位で同じ値が復元される（**R-26 の根拠**）。

**infrastructure は「読んで形にする」だけ**（design.md §6.3）。
ノルム0（R-24）・0件（R-21）・次元の混在（R-17）は domain の型（`Embedding` /
`EmbeddingIndex`）が構築時に判定するので、ここでは**握りつぶさずそのまま伝える**。
このモジュールが自ら表明する失敗は「ファイルとして読めない」（`EMBEDDING_INDEX_UNAVAILABLE`）だけである。

**来歴（provenance）情報は失敗判定に使わない**（design.md §10 の決定 **G3**）。
`normalized` / `document_prefix` / `generated_at` は起動時に構造化ログへ1回出し、
調査可能性だけを確保する。**とくに `document_prefix` の不一致を失敗にしない** —
R-16 が規定するのはモデル識別子の照合のみで、prefix の照合は要件の拡張になるためである
（必要になったら specify へ差し戻す。K3 の申し送りも参照）。

**失敗メッセージにファイルパスを含めない**（R-27 と同じ理由）。
"""

import json
import logging
from pathlib import Path
from typing import Final

from app.domain.character import CharacterId
from app.domain.embedding import Embedding
from app.domain.embedding_index import EmbeddingIndex, IndexEntry
from app.domain.errors import DomainError, ErrorCode
from app.infrastructure._json_reading import (
    MALFORMED,
    as_list,
    as_mapping,
    require_finite_float,
    require_int,
    require_str,
    unavailable,
)

logger: Final = logging.getLogger(__name__)

_MODEL_ID_KEY: Final = "embedding_model_id"
_DIMENSION_KEY: Final = "dimension"
_EMBEDDINGS_KEY: Final = "embeddings"

# 読み取りの部品と「壊れ方」の一覧は `_json_reading` が持つ。
# このモジュールが決めるのは、それらを `EMBEDDING_INDEX_UNAVAILABLE` へ写像することだけである。
_UNAVAILABLE_EVENT: Final = "embedding index is unavailable"


def load_embedding_index(path: Path) -> EmbeddingIndex:
    """埋め込みインデックスファイルを読み、`EmbeddingIndex` を返す。

    Raises:
        DomainError: 読めない・壊れている場合（`EMBEDDING_INDEX_UNAVAILABLE`）、
            または domain の不変条件に反する場合（`EMBEDDING_ZERO_NORM` /
            `EMBEDDING_INDEX_EMPTY` / `EMBEDDING_DIMENSION_MISMATCH`）。
    """
    payload = _read_payload(path)
    model_id, dimension, records = _read_header(payload)
    entries = tuple(_parse_entry(record) for record in records)

    index = EmbeddingIndex.from_entries(model_id, dimension, entries)
    _log_provenance(payload, index)
    return index


def _read_payload(path: Path) -> dict[str, object]:
    try:
        payload: object = json.loads(path.read_text(encoding="utf-8"))
        return as_mapping(payload)
    except MALFORMED as cause:
        error = _unavailable(cause)
    raise error  # `except` の外で送出し、元例外への連鎖を断つ（`_unavailable` の注記）。


def _read_header(payload: dict[str, object]) -> tuple[str, int, list[object]]:
    try:
        return (
            require_str(payload, _MODEL_ID_KEY),
            require_int(payload, _DIMENSION_KEY),
            as_list(payload[_EMBEDDINGS_KEY]),
        )
    except MALFORMED as cause:
        error = _unavailable(cause)
    raise error  # `except` の外で送出し、元例外への連鎖を断つ（`_unavailable` の注記）。


def _parse_entry(raw_record: object) -> IndexEntry:
    try:
        record = as_mapping(raw_record)
        identifier = CharacterId(require_str(record, "character_id"))
        vector = _parse_vector(record)
    except MALFORMED as cause:
        error = _unavailable(cause)
    else:
        # `Embedding` の構築はここから外す。ノルム0（R-24）は `DomainError` として
        # そのまま呼び出し元へ伝えるべきで、`EMBEDDING_INDEX_UNAVAILABLE` へ書き換えてはならない。
        # 厳密には `DomainError` は `MALFORMED` のどの型の派生でもないので、`try` の中に
        # 置いても捕捉はされない。ここで外に出すのは、`MALFORMED` が `ValueError` を含む以上、
        # domain 側が投げうる他の失敗まで巻き添えで写像される配置を作らないためである。
        return identifier, Embedding(vector)
    raise error  # `except` の外で送出し、元例外への連鎖を断つ（`_unavailable` の注記）。


def _parse_vector(record: dict[str, object]) -> tuple[float, ...]:
    return tuple(require_finite_float(value) for value in as_list(record["vector"]))


def _log_provenance(payload: dict[str, object], index: EmbeddingIndex) -> None:
    """来歴を1回だけ記録する（G3）。**失敗判定には使わない。**

    K3（台帳を編集したのに埋め込みを再生成し忘れる）は R-16 では検出できない。
    `generated_at` をログに残すことが、本 feature における唯一の手掛かりになる。
    """
    logger.info(
        "embedding index loaded",
        extra={
            "embedding_model_id": index.model_id,
            "dimension": index.dimension,
            "entry_count": len(index.entries),
            "normalized": payload.get("normalized"),
            "document_prefix": payload.get("document_prefix"),
            "generated_at": payload.get("generated_at"),
        },
    )


def _unavailable(cause: Exception) -> DomainError:
    """読み取りの失敗を `EMBEDDING_INDEX_UNAVAILABLE` として表明する。

    元例外のメッセージを記録しないのは、パース失敗の文言に埋め込みベクトルの断片が
    混ざりうるためである（R-15）。
    """
    return unavailable(logger, ErrorCode.EMBEDDING_INDEX_UNAVAILABLE, _UNAVAILABLE_EVENT, cause)
