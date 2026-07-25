"""埋め込みインデックス生成スクリプトの単体テスト（tasks.md T32・design.md §6.4）。

**実モデルを使わない。** エンコーダはフェイクに差し替える（C2）。ここで固定するのは
「実データと実モデルが揃った環境でしか気づけない事故」— K1（モデル識別子の取り違え）と
K2（prefix 規約）、そして**スクリプトとローダの契約のズレ**である。

とくに最後の往復テスト（`test_書き出したファイル_ローダで読み戻せる`）は design.md に
明記が無いが、**生成側とランタイム側が別々に育つ**構造上、これが無いと形の食い違いは
本番の起動時にしか判明しない。
"""

import ast
import json
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest

from app.infrastructure.config import DOCUMENT_PREFIX, QUERY_PREFIX
from app.infrastructure.embedding_index_file import load_embedding_index
from scripts import build_embedding_index
from scripts.build_embedding_index import (
    SCHEMA_VERSION,
    DocumentEncoder,
    ProfileRecord,
    build_index,
    read_profile_records,
    write_index,
)

_GENERATED_AT = datetime(2026, 7, 20, 0, 0, 0, tzinfo=UTC)

# K1（`cl-nagoya/ruri-v3-pt-30m` との取り違え）の回帰は**固定値**で照合する。
# `Settings().embedding_model_id` を実体化すると、`IMAS_CHARA_MATCH_EMBEDDING_MODEL_ID` が
# 設定された端末では「設定値と設定値」を比べるだけになり、取り違えを検出できない。
_MODEL_ID = "cl-nagoya/ruri-v3-30m"

# `app/` 配下のモジュールがこのスクリプトを import していないことを検査する対象。
# backend/tests/scripts/test_build_embedding_index.py → parents[2]=backend
_BACKEND_ROOT = Path(__file__).resolve().parents[2]


class RecordingEncoder:
    """呼び出しを記録するフェイクのエンコーダ。

    返す値は入力の並び順に依存させる（`[1.0, i]`）。こうしておくと、**並べ替えが
    エンコード前に行われているか**（＝ベクトルと `character_id` の対応がズレていないか）
    が出力から判定できる。
    """

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], bool]] = []

    def encode(
        self, sentences: list[str], *, normalize_embeddings: bool
    ) -> list[tuple[float, ...]]:
        self.calls.append((list(sentences), normalize_embeddings))
        return [(1.0, float(position)) for position, _ in enumerate(sentences)]

    @property
    def sentences(self) -> list[str]:
        assert len(self.calls) == 1, "エンコードは1回の呼び出しにまとめる"
        return self.calls[0][0]


def _records(*pairs: tuple[str, str]) -> tuple[ProfileRecord, ...]:
    return tuple(pairs)


def _build(records: Sequence[ProfileRecord], encoder: RecordingEncoder) -> dict[str, object]:
    return build_index(
        records,
        encoder,
        model_id=_MODEL_ID,
        generated_at=_GENERATED_AT,
    )


def _embeddings(index: dict[str, object]) -> list[dict[str, object]]:
    embeddings = index["embeddings"]
    assert isinstance(embeddings, list)
    return cast("list[dict[str, object]]", embeddings)


def _write_catalog(path: Path, characters: list[dict[str, str]]) -> None:
    payload = {"schema_version": 1, "characters": characters}
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


# --- K2 の回帰: prefix -------------------------------------------------------


def test_build_index_プロフィール文_文書prefixが前置される() -> None:
    encoder = RecordingEncoder()

    _build(_records(("char_a", "明るい"), ("char_b", "静か")), encoder)

    assert encoder.sentences == ["検索文書: 明るい", "検索文書: 静か"]


def test_build_index_prefix_v1v2の規約でもクエリ側でもない() -> None:
    """`"文章: "`（v1/v2）や `"検索クエリ: "`（クエリ側）との取り違えを固定する。"""
    encoder = RecordingEncoder()

    _build(_records(("char_a", "明るい")), encoder)

    assert DOCUMENT_PREFIX == "検索文書: "
    assert encoder.sentences[0].startswith(DOCUMENT_PREFIX)
    assert not encoder.sentences[0].startswith("文章: ")
    assert not encoder.sentences[0].startswith("クエリ: ")
    assert not encoder.sentences[0].startswith(QUERY_PREFIX)


# --- 正規化 ------------------------------------------------------------------


def test_build_index_エンコード_normalize_embeddingsが真で渡る() -> None:
    """`encode()` は自動では正規化しない（design.md §2.1-3）。明示が要る。"""
    encoder = RecordingEncoder()

    _build(_records(("char_a", "明るい")), encoder)

    assert encoder.calls[0][1] is True


# --- K1 の回帰: モデル識別子 --------------------------------------------------


def test_build_index_メタデータ_モデル識別子がruri_v3_30mでありpt版でない() -> None:
    encoder = RecordingEncoder()

    index = _build(_records(("char_a", "明るい")), encoder)

    assert index["embedding_model_id"] == "cl-nagoya/ruri-v3-30m"
    assert "-pt-" not in str(index["embedding_model_id"])


# --- 決定性: character_id 昇順 ------------------------------------------------


def test_build_index_入力が降順_出力はcharacter_id昇順() -> None:
    encoder = RecordingEncoder()

    index = _build(_records(("char_c", "C"), ("char_a", "A"), ("char_b", "B")), encoder)

    identifiers = [entry["character_id"] for entry in _embeddings(index)]

    assert identifiers == ["char_a", "char_b", "char_c"]


def test_build_index_入力の並びが違っても_出力が同一になる() -> None:
    """R-26 の補強: ファイル自体を決定的にする。"""
    ascending = _build(_records(("char_a", "A"), ("char_b", "B")), RecordingEncoder())
    descending = _build(_records(("char_b", "B"), ("char_a", "A")), RecordingEncoder())

    assert ascending == descending


def test_build_index_並べ替え_ベクトルとcharacter_idの対応がズレない() -> None:
    """並べ替えは**エンコード前**に行う。後で並べ替えると対応がズレる。"""
    encoder = RecordingEncoder()

    index = _build(_records(("char_b", "B"), ("char_a", "A")), encoder)

    assert encoder.sentences == ["検索文書: A", "検索文書: B"]
    # フェイクは入力位置 i に対し `[1.0, i]` を返す。char_a は位置0。
    assert _embeddings(index) == [
        {"character_id": "char_a", "vector": [1.0, 0.0]},
        {"character_id": "char_b", "vector": [1.0, 1.0]},
    ]


# --- メタデータ ---------------------------------------------------------------


def test_build_index_メタデータ_来歴が揃っている() -> None:
    encoder = RecordingEncoder()

    index = _build(_records(("char_a", "A"), ("char_b", "B")), encoder)

    assert index["schema_version"] == SCHEMA_VERSION
    assert index["embedding_model_id"] == _MODEL_ID
    assert index["dimension"] == 2
    assert index["normalized"] is True
    assert index["document_prefix"] == DOCUMENT_PREFIX
    assert index["generated_at"] == "2026-07-20T00:00:00Z"


def test_build_index_generated_atがnaive_失敗する() -> None:
    """naive な `datetime` は黙ってローカル時刻とみなされ、ずれた値に `Z` が付く。

    `generated_at` は「台帳を編集して埋め込みの再生成を忘れた」事故を追う唯一の手掛かり
    （`embedding_index_file` の来歴ログ）である。静かにずれると調査を誤らせるので、
    aware 前提であることを型ではなく実行時に表明する。
    """
    with pytest.raises(ValueError, match="timezone-aware"):
        build_index(
            _records(("char_a", "A")),
            RecordingEncoder(),
            model_id=_MODEL_ID,
            generated_at=datetime(2026, 7, 20, 0, 0, 0),  # naive を意図的に渡す
        )


def test_build_index_識別子が重複_失敗する() -> None:
    """重複は次元混在と同じクラスの不備。ランタイム（503）まで持ち越さず生成時に落とす。"""
    with pytest.raises(ValueError, match="duplicate"):
        _build(_records(("char_a", "A"), ("char_a", "different")), RecordingEncoder())


def test_build_index_次元が期待値と違う_失敗する() -> None:
    """`settings.embedding_dimension` との不一致は、ランタイム起動まで持ち越さない。"""
    with pytest.raises(ValueError, match="dimension"):
        build_index(
            _records(("char_a", "A")),
            RecordingEncoder(),  # フェイクは2次元を返す
            model_id=_MODEL_ID,
            generated_at=_GENERATED_AT,
            expected_dimension=256,
        )


def test_build_index_次元が期待値と一致_成功する() -> None:
    index = build_index(
        _records(("char_a", "A")),
        RecordingEncoder(),
        model_id=_MODEL_ID,
        generated_at=_GENERATED_AT,
        expected_dimension=2,
    )

    assert index["dimension"] == 2


def test_build_index_次元が混在_失敗する() -> None:
    """次元の混在は生成時点で落とす（ランタイムの R-17 まで持ち越さない）。"""

    class MixedEncoder(RecordingEncoder):
        def encode(
            self, sentences: list[str], *, normalize_embeddings: bool
        ) -> list[tuple[float, ...]]:
            super().encode(sentences, normalize_embeddings=normalize_embeddings)
            return [(1.0, 0.0), (1.0,)]

    with pytest.raises(ValueError, match="dimension"):
        _build(_records(("char_a", "A"), ("char_b", "B")), MixedEncoder())


def test_build_index_キャラクターが0件_失敗する() -> None:
    with pytest.raises(ValueError, match="empty"):
        _build(_records(), RecordingEncoder())


# --- 台帳の読み取り -----------------------------------------------------------


def test_read_profile_records_台帳_識別子昇順のプロフィール文を返す(tmp_path: Path) -> None:
    catalog = tmp_path / "characters.json"
    _write_catalog(
        catalog,
        [
            {"character_id": "char_b", "display_name": "B", "profile_text": "静か"},
            {"character_id": "char_a", "display_name": "A", "profile_text": "明るい"},
        ],
    )

    assert read_profile_records(catalog) == (("char_a", "明るい"), ("char_b", "静か"))


def test_read_profile_records_台帳が壊れている_失敗する(tmp_path: Path) -> None:
    catalog = tmp_path / "characters.json"
    catalog.write_text('{"characters": [{"character_id": 1}]}', encoding="utf-8")

    with pytest.raises(TypeError):
        read_profile_records(catalog)


# --- 生成の手順（main） -------------------------------------------------------


def test_main_台帳が0件_モデルをロードする前に失敗する(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0件は台帳を読んだ直後に判定できる。実モデルのロード（数秒〜数分）を待たせない。"""
    catalog = tmp_path / "characters.json"
    _write_catalog(catalog, [])
    monkeypatch.setenv("IMAS_CHARA_MATCH_CHARACTER_CATALOG_PATH", str(catalog))
    monkeypatch.setenv("IMAS_CHARA_MATCH_EMBEDDING_INDEX_PATH", str(tmp_path / "index.json"))
    monkeypatch.setattr(
        build_embedding_index,
        "_load_encoder",
        _fail("0件の台帳でモデルをロードしてはならない"),
    )

    with pytest.raises(ValueError, match="empty"):
        build_embedding_index.main()


def _fail(message: str) -> Callable[[str], DocumentEncoder]:
    def _never_called(model_id: str) -> DocumentEncoder:
        raise AssertionError(message)

    return _never_called


# --- ローダとの契約（往復） ---------------------------------------------------


def test_書き出したファイル_ローダで読み戻せる(tmp_path: Path) -> None:
    """生成側とランタイム側の形が食い違うと、本番の起動時にしか判明しない。"""
    index = _build(_records(("char_b", "B"), ("char_a", "A")), RecordingEncoder())
    destination = tmp_path / "embedding_index.json"

    write_index(index, destination)
    loaded = load_embedding_index(destination)

    assert loaded.model_id == _MODEL_ID
    assert loaded.dimension == 2
    assert [identifier.value for identifier, _ in loaded.entries] == ["char_a", "char_b"]
    assert [embedding.values for _, embedding in loaded.entries] == [(1.0, 0.0), (1.0, 1.0)]


# --- 書き出しの原子性 ---------------------------------------------------------


def test_write_index_書き込みが中断_直前のインデックスが失われない(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`data/` は gitignore でバックアップが無い。切り詰められた JSON を残さない。

    差し替え（`os.replace`）の直前で落として、既存ファイルが無傷であることを見る。
    truncate 方式（`Path.write_text`）ならこの時点で既存が壊れている。
    """
    destination = tmp_path / "embedding_index.json"
    destination.write_text("先に置いた正常なインデックス", encoding="utf-8")
    monkeypatch.setattr(build_embedding_index.os, "replace", _boom)

    with pytest.raises(OSError, match="interrupted"):
        write_index(_build(_records(("char_a", "A")), RecordingEncoder()), destination)

    assert destination.read_text(encoding="utf-8") == "先に置いた正常なインデックス"


def test_write_index_書き込みが中断_一時ファイルを残さない(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = tmp_path / "embedding_index.json"
    monkeypatch.setattr(build_embedding_index.os, "replace", _boom)

    with pytest.raises(OSError, match="interrupted"):
        write_index(_build(_records(("char_a", "A")), RecordingEncoder()), destination)

    assert list(tmp_path.iterdir()) == []


def test_write_index_成功時_一時ファイルを残さない(tmp_path: Path) -> None:
    destination = tmp_path / "embedding_index.json"

    write_index(_build(_records(("char_a", "A")), RecordingEncoder()), destination)

    assert list(tmp_path.iterdir()) == [destination]


def _boom(source: object, target: object) -> None:
    raise OSError("interrupted")


# --- 配置の制約 ---------------------------------------------------------------


def test_app配下のモジュール_生成スクリプトをimportしない() -> None:
    """生成スクリプトはアプリ本体の外にある（design.md §6.4）。依存は script → app の一方向。"""
    offenders = [
        module.relative_to(_BACKEND_ROOT).as_posix()
        for module in sorted((_BACKEND_ROOT / "app").rglob("*.py"))
        if _imports_scripts(module)
    ]

    assert offenders == []


def _imports_scripts(module_path: Path) -> bool:
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(
            alias.name.split(".")[0] == "scripts" for alias in node.names
        ):
            return True
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "scripts":
            return True
    return False
