"""アプリケーション設定と埋め込みモデルの規約定数（design.md §2・§7.1・§7.3）。

**このモジュールは埋め込みモデルの「取り違えやすい確定事項」を1箇所に固定する。**
配布元（Hugging Face モデルカード・`modules.json`）で確認済みの一次情報は design.md §2 であり、
二次情報には誤りが流通している。値を変えるときは必ず design.md §2 と突き合わせること。

- **モデル識別子は `cl-nagoya/ruri-v3-30m`**。`cl-nagoya/ruri-v3-pt-30m` は
  **未ファインチューニングの事前学習版**であり、使ってはならない（design.md K1）。
- **prefix は Ruri v3 の規約**（`"検索クエリ: "` / `"検索文書: "`）。
  流通している `"クエリ: "` / `"文章: "` は v1/v2 のもので、v3 では誤り（design.md K2）。
  **末尾の半角スペースまでが prefix の一部**である。

prefix 定数を**この1箇所**に置くのは、ランタイム（`ruri_embedder`）と埋め込み生成スクリプト
（`scripts/build_embedding_index.py`）が**必ず同じ文字列を参照する**ようにするためである（C1）。
片方だけが変わると、テストは通るのに精度だけが静かに劣化する。
"""

from pathlib import Path
from typing import Final

from pydantic_settings import BaseSettings, SettingsConfigDict

# 好み入力（クエリ側）に前置する文字列。末尾の半角スペースを含む。
QUERY_PREFIX: Final = "検索クエリ: "

# プロフィール文（文書側）に前置する文字列。末尾の半角スペースを含む。
DOCUMENT_PREFIX: Final = "検索文書: "

# `app/infrastructure/config.py` → parents[0]=infrastructure, [1]=app, [2]=backend
_BACKEND_ROOT: Final = Path(__file__).resolve().parents[2]

# キャラクター台帳と埋め込みインデックスの置き場所。**いずれも非公開データ**であり、
# ディレクトリごと `.gitignore` 済みである（design.md §6・T02）。
_DATA_DIR: Final = _BACKEND_ROOT / "data"


class Settings(BaseSettings):
    """実行時設定。既定値は design.md §2・§7.3 の確定値である。"""

    model_config = SettingsConfigDict(env_prefix="IMAS_CHARA_MATCH_", frozen=True)

    # 保存済み埋め込みのモデル識別子と照合される期待値（R-16）。K1 の取り違えはここで止まる。
    embedding_model_id: str = "cl-nagoya/ruri-v3-30m"
    embedding_dimension: int = 256

    # 765プロのアイドル13人＋プロデューサー1人（R-23）。
    expected_character_count: int = 14

    # 推論のタイムアウト（R-28）。テストは短い値を注入する。
    inference_timeout_seconds: float = 5.0

    # 推論の同時実行数。1 に固定して `SentenceTransformer` の共有状態を構造的に守る（NFR-2）。
    # ハングでプールが塞がる縮退は G4 で受容済み。負荷測定の結果で上げられるよう設定値に残す。
    inference_max_workers: int = 1

    character_catalog_path: Path = _DATA_DIR / "characters.json"
    embedding_index_path: Path = _DATA_DIR / "embedding_index.json"
