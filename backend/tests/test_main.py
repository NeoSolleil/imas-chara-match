"""T22: composition root（`app/main.py`）の回帰テスト。

推薦の振る舞いそのものは受け入れシナリオ（`tests/step_defs/`）と各層の単体テストが見る。
ここが守るのは **composition root 固有の約束**だけである:

- `/health` を壊さない（T22 の完了条件）。
- 初期化に失敗しても**アプリは起動する**（design.md §7.2・R-27）。
- 推論用エグゼキュータの**生成と破棄の所有者が composition root である**（論点 O2）。
"""

import json
import threading
from collections.abc import Iterator
from concurrent.futures import Executor
from pathlib import Path
from typing import Final, cast

import pytest
from fastapi.testclient import TestClient

from app.adapters.api.recommendations import RECOMMENDATIONS_PATH
from app.domain.errors import ErrorCode
from app.infrastructure.config import Settings
from app.main import build_runtime, create_app
from tests.support.candidates import (
    DEFAULT_CHARACTER_COUNT,
    DEFAULT_MODEL_ID,
    build_catalog_payload,
    build_index_payload,
)
from tests.support.fake_sentence_transformers import (
    SentenceTransformerRecorder,
    install_fake_sentence_transformers,
)
from tests.support.vectors import DEFAULT_DIMENSION, query_values

_TIMEOUT_SECONDS: Final = 0.5


def _settings(tmp_path: Path, *, write_data: bool = True) -> Settings:
    catalog_path = tmp_path / "characters.json"
    index_path = tmp_path / "embedding_index.json"
    if write_data:
        catalog_path.write_text(json.dumps(build_catalog_payload()), encoding="utf-8")
        index_path.write_text(json.dumps(build_index_payload()), encoding="utf-8")
    return Settings(
        embedding_model_id=DEFAULT_MODEL_ID,
        embedding_dimension=DEFAULT_DIMENSION,
        expected_character_count=DEFAULT_CHARACTER_COUNT,
        inference_timeout_seconds=_TIMEOUT_SECONDS,
        inference_max_workers=1,
        character_catalog_path=catalog_path,
        embedding_index_path=index_path,
    )


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    install_fake_sentence_transformers(
        monkeypatch, SentenceTransformerRecorder(vector=query_values())
    )
    with TestClient(create_app(_settings(tmp_path))) as started:
        yield started


# --- /health（既存エンドポイントの保護） --------------------------------------------------


def test_health_推薦の結線後も200を返す(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# --- 初期化に失敗してもアプリは起動する（§7.2・R-27） --------------------------------------


def test_モデルのロードが失敗しても起動し_推薦要求が失敗を返す(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-27: 期待するのは「起動失敗」ではなく「推薦要求が失敗を返す」ことである。"""
    install_fake_sentence_transformers(
        monkeypatch, SentenceTransformerRecorder(error=RuntimeError("model files are missing"))
    )

    with TestClient(create_app(_settings(tmp_path))) as started:
        response = started.post(RECOMMENDATIONS_PATH, json={"preference": "元気な子"})

    assert response.status_code == 503
    assert response.json()["code"] == ErrorCode.EMBEDDING_MODEL_UNAVAILABLE.value


def test_候補データが読めなくても起動し_推薦要求が失敗を返す(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-20〜R-24 と同じ経路。組み立ての失敗は保持され、リクエストごとに 503 になる。"""
    install_fake_sentence_transformers(
        monkeypatch, SentenceTransformerRecorder(vector=query_values())
    )

    with TestClient(create_app(_settings(tmp_path, write_data=False))) as started:
        response = started.post(RECOMMENDATIONS_PATH, json={"preference": "元気な子"})

    assert response.status_code == 503


def test_初期化の失敗はbuild_runtimeから送出されない(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """起動を止めないことを、lifespan を通さず直接確かめる。"""
    install_fake_sentence_transformers(
        monkeypatch, SentenceTransformerRecorder(error=RuntimeError("model files are missing"))
    )

    runtime = build_runtime(_settings(tmp_path, write_data=False))

    # 「例外が出ないこと」が検証の本体である。組み立て済みのランタイムが返ることを明示しておく。
    assert runtime.usecase is not None

    runtime.executor.shutdown(wait=False)


# --- エグゼキュータの所有（論点 O2） -------------------------------------------------------


def test_シャットダウンでエグゼキュータが破棄される(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O2: 生成だけでなく**破棄**も composition root の責務である。

    破棄は「新しい仕事を受け付けなくなる」という公開された振る舞いで確かめる
    （プールの内部状態を覗かない）。
    """
    install_fake_sentence_transformers(
        monkeypatch, SentenceTransformerRecorder(vector=query_values())
    )
    app = create_app(_settings(tmp_path))

    with TestClient(app) as started:
        started.get("/health")
        executor = cast(Executor, app.state.recommendation_runtime.executor)

    with pytest.raises(RuntimeError):
        executor.submit(int)


def test_シャットダウンで待ち行列の推論は破棄される(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O2・K6: 停止を待ち行列の長さに引きずらせない。

    `max_workers` は1なので推論は直列に走る。破棄時にキュー待ちを捨てないと、
    ハングした推論（K6 の縮退）の後ろに溜まった要求まで順に走り切ってから停止することになる。
    実行中のスレッドは止められないため、ここで確かめるのは**待ち行列の分**だけである。
    """
    install_fake_sentence_transformers(
        monkeypatch, SentenceTransformerRecorder(vector=query_values())
    )
    app = create_app(_settings(tmp_path))
    occupied = threading.Event()
    released = threading.Event()

    with TestClient(app) as started:
        started.get("/health")
        executor = cast(Executor, app.state.recommendation_runtime.executor)
        running = executor.submit(_occupy_worker, occupied, released)
        assert occupied.wait(timeout=_TIMEOUT_SECONDS)
        queued = executor.submit(int)

    try:
        assert queued.cancelled()
    finally:
        # assert が落ちても占有ワーカーを解放する（失敗時だけ後始末が変わると診断が鈍る）。
        released.set()
        running.result(timeout=_TIMEOUT_SECONDS)


def _occupy_worker(occupied: threading.Event, released: threading.Event) -> None:
    """唯一のワーカーを占有し、待ち行列に後続を溜められる状態を作る。"""
    occupied.set()
    released.wait(timeout=_TIMEOUT_SECONDS)
