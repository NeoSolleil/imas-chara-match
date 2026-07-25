"""埋め込みインデックスローダのテスト（T19・design.md §6.2・§6.3・R-21／R-24／R-26）。

**G3 の決定の回帰テストを含む。** 来歴情報（`normalized` / `document_prefix` / `generated_at`）は
起動時に構造化ログへ1回出すだけで、**失敗判定に使わない**。とくに `document_prefix` の不一致は
失敗にしない（R-16 が規定するのはモデル識別子の照合のみで、prefix の照合は要件の拡張になる）。
この決定はコードから読み取りにくいので、テストで明示的に固定する。

**R-26**: JSON を経由しても `float` は往復で完全一致する。これがプロセス再起動をまたいだ
同一結果の根拠であり、ここが崩れると再現性が静かに壊れる。
"""

import json
import logging
from pathlib import Path
from typing import cast

import pytest

from app.domain.errors import DomainError, ErrorCode
from app.infrastructure.embedding_index_file import load_embedding_index
from tests.support.candidates import (
    DEFAULT_CHARACTER_COUNT,
    DEFAULT_MODEL_ID,
    build_index_payload,
    default_specs,
)
from tests.support.exception_chain import reachable_text
from tests.support.vectors import DEFAULT_DIMENSION, zero_norm_values

# `repr` と `float()` の往復で完全一致することを確かめるための、丸めに弱い値（R-26）。
_ROUND_TRIP_SENSITIVE_VALUES = (0.1, 0.30000000000000004, -1.7976931348623157e-05, 2.5e-16)


def _index_file(tmp_path: Path, payload: object) -> Path:
    path = tmp_path / "embedding_index.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _embeddings_of(payload: dict[str, object]) -> list[dict[str, object]]:
    embeddings = payload["embeddings"]
    assert isinstance(embeddings, list)
    return cast("list[dict[str, object]]", embeddings)


class TestValidIndex:
    def test_モデル識別子と次元と件数を復元する(self, tmp_path: Path) -> None:
        index = load_embedding_index(_index_file(tmp_path, build_index_payload()))

        assert index.model_id == DEFAULT_MODEL_ID
        assert index.dimension == DEFAULT_DIMENSION
        assert len(index.entries) == DEFAULT_CHARACTER_COUNT

    def test_ファイル中の並びに関わらず識別子の昇順で保持される(self, tmp_path: Path) -> None:
        """R-26: 走査順がファイルの並びに左右されない。"""
        payload = build_index_payload()
        _embeddings_of(payload).reverse()

        index = load_embedding_index(_index_file(tmp_path, payload))

        identifiers = [identifier.value for identifier, _ in index.entries]
        assert identifiers == sorted(identifiers)
        assert identifiers[0] == "char-a"

    def test_floatが往復で完全一致する(self, tmp_path: Path) -> None:
        """R-26: ビット単位の一致。近似比較ではなく `==` で確かめる。"""
        payload = build_index_payload(default_specs(1))
        vector = [0.0] * DEFAULT_DIMENSION
        for position, value in enumerate(_ROUND_TRIP_SENSITIVE_VALUES):
            vector[position] = value
        _embeddings_of(payload)[0]["vector"] = vector

        index = load_embedding_index(_index_file(tmp_path, payload))

        _, embedding = index.entries[0]
        assert embedding.values == tuple(vector)
        assert embedding.values[: len(_ROUND_TRIP_SENSITIVE_VALUES)] == _ROUND_TRIP_SENSITIVE_VALUES


class TestProvenanceIsLogOnly:
    """G3: 来歴情報は記録するだけで、失敗判定に使わない。"""

    def test_document_prefixが異なっても読み込みは成功する(self, tmp_path: Path) -> None:
        payload = build_index_payload(document_prefix="クエリ: ")

        index = load_embedding_index(_index_file(tmp_path, payload))

        assert len(index.entries) == DEFAULT_CHARACTER_COUNT

    def test_normalizedがfalseでも読み込みは成功する(self, tmp_path: Path) -> None:
        payload = build_index_payload(normalized=False)

        assert load_embedding_index(_index_file(tmp_path, payload)).entries

    def test_来歴キーが無くても読み込みは成功する(self, tmp_path: Path) -> None:
        payload = build_index_payload()
        for key in ("normalized", "document_prefix", "generated_at"):
            del payload[key]

        assert load_embedding_index(_index_file(tmp_path, payload)).entries

    def test_来歴を構造化ログへ1回出す(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        payload = build_index_payload(document_prefix="検索文書: ")

        with caplog.at_level(logging.INFO):
            load_embedding_index(_index_file(tmp_path, payload))

        logged = [record.__dict__ for record in caplog.records if "generated_at" in record.__dict__]
        assert len(logged) == 1
        assert logged[0]["document_prefix"] == "検索文書: "
        assert logged[0]["normalized"] is True
        assert logged[0]["generated_at"] == "2026-07-20T00:00:00Z"
        assert logged[0]["entry_count"] == DEFAULT_CHARACTER_COUNT


class TestUnreadableIndex:
    def test_ファイルが存在しない(self, tmp_path: Path) -> None:
        with pytest.raises(DomainError) as raised:
            load_embedding_index(tmp_path / "missing.json")

        assert raised.value.code is ErrorCode.EMBEDDING_INDEX_UNAVAILABLE

    def test_json構文エラー(self, tmp_path: Path) -> None:
        broken = tmp_path / "embedding_index.json"
        broken.write_text('{"embeddings": [', encoding="utf-8")

        with pytest.raises(DomainError) as raised:
            load_embedding_index(broken)

        assert raised.value.code is ErrorCode.EMBEDDING_INDEX_UNAVAILABLE

    def test_失敗した例外から埋め込みベクトルへ到達できない(self, tmp_path: Path) -> None:
        """R-15: 埋め込みベクトルも非公開データである（台帳と同じ扱いにする）。

        `json.JSONDecodeError` は `.doc` にパース対象の**全文**を保持するため、
        連鎖した元例外を残すとベクトル列がプロセス寿命ぶん到達可能になる。
        """
        marker = "-0.987654321012345"
        broken = tmp_path / "embedding_index.json"
        broken.write_text(f'{{"embeddings": [{{"vector": [{marker}]}}', encoding="utf-8")

        with pytest.raises(DomainError) as raised:
            load_embedding_index(broken)

        # 検出器の性質に依存しない直接の主張。連鎖そのものが存在しない。
        assert raised.value.__cause__ is None
        assert raised.value.__context__ is None
        assert marker not in reachable_text(raised.value)

    @pytest.mark.parametrize("missing_key", ["embedding_model_id", "dimension", "embeddings"])
    def test_必須キーの欠落(self, tmp_path: Path, missing_key: str) -> None:
        payload = build_index_payload()
        del payload[missing_key]

        with pytest.raises(DomainError) as raised:
            load_embedding_index(_index_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.EMBEDDING_INDEX_UNAVAILABLE

    def test_次元が整数でない(self, tmp_path: Path) -> None:
        payload = build_index_payload()
        payload["dimension"] = "256"

        with pytest.raises(DomainError) as raised:
            load_embedding_index(_index_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.EMBEDDING_INDEX_UNAVAILABLE

    def test_ベクトルが配列でない(self, tmp_path: Path) -> None:
        payload = build_index_payload()
        _embeddings_of(payload)[0]["vector"] = "0.1,0.2"

        with pytest.raises(DomainError) as raised:
            load_embedding_index(_index_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.EMBEDDING_INDEX_UNAVAILABLE

    def test_ベクトルの要素が数値でない(self, tmp_path: Path) -> None:
        payload = build_index_payload()
        vector = [0.0] * DEFAULT_DIMENSION
        vector[0] = 1.0
        _embeddings_of(payload)[0]["vector"] = ["x", *vector[1:]]

        with pytest.raises(DomainError) as raised:
            load_embedding_index(_index_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.EMBEDDING_INDEX_UNAVAILABLE

    @pytest.mark.parametrize(
        ("label", "value"),
        [("NaN", float("nan")), ("Infinity", float("inf")), ("-Infinity", float("-inf"))],
    )
    def test_ベクトルの要素が非有限の数値(self, tmp_path: Path, label: str, value: float) -> None:
        """`json.loads` は裸の `NaN` / `Infinity` を既定で受理する。

        非有限値は `Embedding` のノルム0ガード（`nan <= 0.0` は偽）も次元検査も素通りし、
        推薦要求のたびに `SIMILARITY_OUT_OF_RANGE`（500）として表面化してしまう。
        候補データの不備は**起動時に確定して 503 になる**（design.md §6.3・§7.2・G2）ため、
        型不正としてここで弾く。
        """
        payload = build_index_payload()
        vector = [0.0] * DEFAULT_DIMENSION
        vector[0] = 1.0
        _embeddings_of(payload)[0]["vector"] = [value, *vector[1:]]
        path = _index_file(tmp_path, payload)
        assert label in path.read_text(encoding="utf-8")

        with pytest.raises(DomainError) as raised:
            load_embedding_index(path)

        assert raised.value.code is ErrorCode.EMBEDDING_INDEX_UNAVAILABLE

    def test_識別子が空文字(self, tmp_path: Path) -> None:
        payload = build_index_payload()
        _embeddings_of(payload)[0]["character_id"] = ""

        with pytest.raises(DomainError) as raised:
            load_embedding_index(_index_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.EMBEDDING_INDEX_UNAVAILABLE

    def test_失敗メッセージにファイルパスが現れない(self, tmp_path: Path) -> None:
        missing = tmp_path / "very-distinctive-index-name.json"

        with pytest.raises(DomainError) as raised:
            load_embedding_index(missing)

        assert "very-distinctive-index-name" not in raised.value.message
        assert str(tmp_path) not in raised.value.message


class TestDomainInvariantsSurfaceUnchanged:
    """domain の不変条件による失敗は、ローダが握りつぶさずそのまま伝える（design.md §6.3）。"""

    def test_ノルム0の埋め込み(self, tmp_path: Path) -> None:
        """R-24: `Embedding` の構築時点で判明する。0除算には決してならない。"""
        payload = build_index_payload()
        _embeddings_of(payload)[0]["vector"] = list(zero_norm_values())

        with pytest.raises(DomainError) as raised:
            load_embedding_index(_index_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.EMBEDDING_ZERO_NORM

    def test_0件(self, tmp_path: Path) -> None:
        """R-21: 空の一覧ではなく失敗を返す。"""
        payload = build_index_payload()
        payload["embeddings"] = []

        with pytest.raises(DomainError) as raised:
            load_embedding_index(_index_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.EMBEDDING_INDEX_EMPTY

    def test_宣言された次元と実際の次元が異なる(self, tmp_path: Path) -> None:
        """R-17。"""
        payload = build_index_payload()
        payload["dimension"] = DEFAULT_DIMENSION + 1

        with pytest.raises(DomainError) as raised:
            load_embedding_index(_index_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.EMBEDDING_DIMENSION_MISMATCH
