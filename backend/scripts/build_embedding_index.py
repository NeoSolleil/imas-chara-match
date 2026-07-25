"""埋め込みインデックス生成スクリプト（design.md §6.4）。

```
characters.json を読む
  → 各 profile_text に "検索文書: " を前置（design.md §2.1）
  → SentenceTransformer("cl-nagoya/ruri-v3-30m").encode(..., normalize_embeddings=True)
  → character_id 昇順に並べて embedding_index.json へ書き出す
```

**このスクリプトは公開してよい。** 生成物（`embedding_index.json`）と入力
（`characters.json`）は非公開である。ここに実データの中身を書かないこと。

## 配置と依存の向き

`app/` の**外**に置く。依存は **script → app の一方向**である
（`app/` からこのスクリプトを import しない。`tests/scripts/` が機械検証する）。

`app.infrastructure.config` を参照するのは意図的である。**prefix 定数とモデル識別子の
単一の真実は `config.py` の1箇所**であり（design.md §7.1・C1）、ランタイム
（`ruri_embedder`）と本スクリプトが必ず同じ文字列を見る必要がある。片方だけが変わると、
テストは通るのに推薦の精度だけが静かに劣化する。

## 実行手順

`embedding` extra（design.md §9.1）が入った環境でのみ実行できる。**`backend/` を
カレントディレクトリにして**、次を順に実行する。

```
cd backend
uv sync --extra embedding                       # torch(CPU) を含む。数百MB・数分かかる
uv run pytest -m requires_model                 # 埋め込みモデルの契約テスト（T33）
uv run python -m scripts.build_embedding_index  # 生成本体
uv run pytest                                   # 既定の依存に戻して回帰確認
```

- **`uv sync --extra embedding`**: 実モデル（`sentence_transformers` と torch）は既定の
  依存に**含まれない**。この extra を入れた時だけ生成と契約テストが動く。
- **`-m requires_model`**: 実モデルを要する契約テストは既定でデセレクトされている。
  生成の前にここを緑にしておくと、モデル側の想定（次元・正規化・prefix）のずれを、
  インデックスを作ってしまう前に検出できる。
- **`python -m` 形式である理由**: このスクリプトは `app.infrastructure.config` を import
  する。`-m` で起動するとカレントディレクトリが `sys.path` に載るため、`backend/` から
  実行すれば `app` パッケージが解決できる。`uv run scripts/build_embedding_index.py` の
  ようにファイルパスで起動すると `sys.path` に載るのは `scripts/` だけで、
  `ModuleNotFoundError: app` になる。
- **最後の `uv run pytest`**: extra を入れた状態は生成のためだけの一時的なもの。
  既定の依存で全テストが緑であることを確認して締める。

## 入出力

既定パスは `backend/` 基準。いずれも環境変数で上書きできる（`Settings` の
`env_prefix="IMAS_CHARA_MATCH_"`）。

- 入力（キャラクター台帳）: `data/characters.json`
  — `IMAS_CHARA_MATCH_CHARACTER_CATALOG_PATH`
- 出力（埋め込みインデックス）: `data/embedding_index.json`
  — `IMAS_CHARA_MATCH_EMBEDDING_INDEX_PATH`

`data/` は `.gitignore` 済みで、**入力・出力とも非公開データ**である（コミットしない）。
入力の形式は design.md §6.1、出力の形式は §6.2 を参照する（このファイルに実データの
中身を書かない）。標準出力に出すのも件数と次元だけで、識別子もプロフィール文も載せない。

`sentence_transformers` は **`_load_encoder()` の中で遅延 import** する。extra 未導入でも
モジュールの import 自体は成功し、単体テスト（フェイクのエンコーダ）が動く（C2）。

## 決定性（R-26 の補強）

`character_id` 昇順に**エンコード前**へ並べ替えることで、台帳中の並びが変わっても
出力ファイルがバイト単位で同一になる。並べ替えを後段に置くと、ベクトルと識別子の
対応がズレる余地が生まれる。
"""

import importlib
import json
import os
import tempfile
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Protocol, cast

from app.infrastructure.config import DOCUMENT_PREFIX, Settings

# `embedding_index.json` の形の版（design.md §6.2）。
SCHEMA_VERSION: Final = 1

# (character_id, profile_text)。`profile_text` は**非公開データ**であり、
# このスクリプトの実行中にしか存在しない（ログにも出力にも載せない）。
ProfileRecord = tuple[str, str]


class DocumentEncoder(Protocol):
    """`SentenceTransformer` のうち、本スクリプトが使う部分だけの形。"""

    def encode(
        self, sentences: list[str], *, normalize_embeddings: bool
    ) -> Iterable[Iterable[float]]: ...


def read_profile_records(path: Path) -> tuple[ProfileRecord, ...]:
    """キャラクター台帳を読み、`character_id` 昇順の (識別子, プロフィール文) を返す。"""
    payload = _as_mapping(json.loads(path.read_text(encoding="utf-8")))
    records = [
        (_require_str(record, "character_id"), _require_str(record, "profile_text"))
        for record in (_as_mapping(item) for item in _as_list(payload["characters"]))
    ]
    return _sorted_by_character_id(records)


def build_index(
    records: Sequence[ProfileRecord],
    encoder: DocumentEncoder,
    *,
    model_id: str,
    generated_at: datetime,
    expected_dimension: int | None = None,
) -> dict[str, object]:
    """埋め込みインデックスの内容を組み立てる（**ファイル入出力をしない**）。

    `expected_dimension` を渡すと、モデルが返した次元が設定値と一致することも確かめる
    （`main` は `settings.embedding_dimension` を渡す）。
    """
    # 入力の検査は**エンコードの前**に済ませる（エンコードは重い）。
    ordered = _require_unique(_sorted_by_character_id(records))
    timestamp = _format_timestamp(generated_at)

    sentences = [DOCUMENT_PREFIX + profile_text for _, profile_text in ordered]
    vectors = [
        [float(value) for value in vector]
        for vector in encoder.encode(sentences, normalize_embeddings=True)
    ]
    embeddings = [
        {"character_id": identifier, "vector": vector}
        for (identifier, _), vector in zip(ordered, vectors, strict=True)
    ]

    return {
        "schema_version": SCHEMA_VERSION,
        "embedding_model_id": model_id,
        "dimension": _single_dimension(vectors, expected_dimension),
        "normalized": True,
        "document_prefix": DOCUMENT_PREFIX,
        "generated_at": timestamp,
        "embeddings": embeddings,
    }


def write_index(index: dict[str, object], path: Path) -> None:
    """インデックスを JSON として書き出す。

    `json.dump` の float 表記は `repr` 相当の最短往復表現であり、`float()` で
    ビット単位に同じ値へ戻る（design.md §6.2）。丸めや書式指定を挟んではならない。

    **書き出しは原子的に行う。** `Path.write_text` は書き込み前に既存ファイルを truncate
    するため、途中で中断すると切り詰められた JSON が残り、直前の正常なインデックスが
    失われる（`data/` は gitignore でバックアップが無い）。同一ディレクトリの一時ファイルへ
    書いてから `os.replace` で差し替える（同一ファイルシステム内なので原子的）。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(index, ensure_ascii=False, indent=2) + "\n"

    handle, temporary_name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    temporary = Path(temporary_name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(body)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def main() -> None:
    settings = Settings()
    records = read_profile_records(settings.character_catalog_path)
    # 0件は台帳を読んだ直後に判定できる。**モデルのロードより前**に落として、
    # 数秒〜数分の待ち時間の後に空だと知る、という手順にしない。
    _require_non_empty(records)
    encoder = _load_encoder(settings.embedding_model_id)
    index = build_index(
        records,
        encoder,
        model_id=settings.embedding_model_id,
        generated_at=datetime.now(UTC),
        expected_dimension=settings.embedding_dimension,
    )
    write_index(index, settings.embedding_index_path)
    # 出力に**識別子もプロフィール文も載せない**（非公開データ）。件数と次元だけを報告する。
    print(f"wrote {len(records)} embeddings (dimension={index['dimension']})")


def _load_encoder(model_id: str) -> DocumentEncoder:
    """`sentence_transformers` を遅延 import してモデルを構築する（§9.1）。"""
    module = importlib.import_module("sentence_transformers")
    factory = cast(Callable[[str], DocumentEncoder], module.SentenceTransformer)
    return factory(model_id)


def _sorted_by_character_id(records: Iterable[ProfileRecord]) -> tuple[ProfileRecord, ...]:
    return tuple(sorted(records, key=lambda record: record[0]))


def _require_non_empty(records: Sequence[ProfileRecord]) -> None:
    if not records:
        raise ValueError("character catalog is empty")


def _require_unique(records: tuple[ProfileRecord, ...]) -> tuple[ProfileRecord, ...]:
    """`character_id` の重複を生成時に落とす。

    重複はランタイムでも `EmbeddingIndex` が捕捉する（`EMBEDDING_INDEX_UNAVAILABLE`・503）が、
    次元の混在とまったく同じクラスの不備であり、そこで気づくのは遅い。
    """
    _require_non_empty(records)
    identifiers = [identifier for identifier, _ in records]
    duplicated = sorted({name for name in identifiers if identifiers.count(name) > 1})
    if duplicated:
        raise ValueError(f"duplicate character_id: {duplicated}")
    return records


def _single_dimension(vectors: Sequence[Sequence[float]], expected: int | None) -> int:
    """全ベクトルが同じ次元であることを確かめ、その次元を返す。

    次元の混在はランタイムでも検出される（R-17）が、そこで気づくのは遅い。
    生成した時点で落とす。設定値（`embedding_dimension`）との不一致も同様に、
    ランタイムの起動まで持ち越さない。
    """
    dimensions = {len(vector) for vector in vectors}
    if len(dimensions) != 1:
        raise ValueError(f"embedding dimension is not uniform: {sorted(dimensions)}")
    dimension = dimensions.pop()
    if expected is not None and dimension != expected:
        raise ValueError(f"embedding dimension {dimension} does not match expected {expected}")
    return dimension


def _format_timestamp(moment: datetime) -> str:
    """`2026-07-20T00:00:00Z` 形式（design.md §6.2）。

    **naive な `datetime` は受け取らない。** `astimezone()` は naive をローカル時刻と
    みなして変換するため、ずれた値に `Z`（＝UTC）が付いてしまう。`generated_at` は
    台帳の更新に対する埋め込みの鮮度を追う唯一の手掛かり（`embedding_index_file` の
    来歴ログ）であり、静かにずれると調査を誤らせる。
    """
    if moment.tzinfo is None or moment.tzinfo.utcoffset(moment) is None:
        raise ValueError("generated_at must be timezone-aware")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# 以下3つは `app.infrastructure._json_reading` の `as_mapping` / `as_list` / `require_str` と
# 同じ形だが、あちらを再利用しない。**`_json_reading` は先頭アンダースコアの private モジュール**
# であり、`scripts/` から import すると「`app` への意図的な結合は `config` の1点だけ」という
# 境界（このファイルの冒頭）を private API まで広げてしまうためである。
# 判断基準: 3つ目の複製が生まれたら、public な共有モジュールへ昇格させて全員がそれを使う。
def _as_mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise TypeError("expected a JSON object")
    return cast("dict[str, object]", value)


def _as_list(value: object) -> list[object]:
    if not isinstance(value, list):
        raise TypeError("expected a JSON array")
    return cast("list[object]", value)


def _require_str(record: dict[str, object], key: str) -> str:
    value = record[key]
    if not isinstance(value, str):
        raise TypeError(f"{key} must be a string")
    return value


if __name__ == "__main__":
    main()
