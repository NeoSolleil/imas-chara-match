"""内側2層（`app/domain/`・`app/application/`）の import 純粋性。

CLAUDE.md のアーキ不変条件と design.md §3.2・§4.1（C3）が定めるとおり、
`domain` は**標準ライブラリのみ**に依存する純粋な層であり、`application` は
そこへ domain を足しただけの層である。本テストはそれを機械検証する。

## なぜ禁止リストではなく許可リストなのか

以前の実装は「持ち込んではならないパッケージ」を数え上げる**禁止リスト**だった
（`numpy` / `fastapi` / `sqlalchemy` / …）。禁止リストは**名指しした物だけを弾き、
それ以外を全部通す**。つまり `requests` や `orjson` や `pandas` を domain へ
import しても検出されない。`numpy` が捕まっていたのは tasks.md Phase 1 前書きが
たまたま名指ししていたからにすぎず、**新しいライブラリが増えるたびに同じ穴が空き、
しかも静かに通る**。

そこで検査を反転し、`sys.stdlib_module_names`（標準ライブラリ名の集合）＋ 自分自身
（`app`）だけを許可する**許可リスト**にした。**未知のライブラリは既定で拒否される**
（fail closed）。規約が「標準ライブラリのみ」である以上、許す物を定義するのが実態に合う。

## import-linter との役割分担

- **import-linter** … *層間の依存方向*（layers 契約）と、名指しした FW の排除（forbidden 契約）。
- **本テスト** … *外部依存の純粋性*（標準ライブラリ以外を持ち込まないこと）。

両者は代替関係ではない。import-linter の `forbidden` 契約は**仕組み上そもそも禁止リスト**
であり、「標準ライブラリだけ許可」を表現できない（許可リスト型の契約を書くには独自
contract type のプラグインが必要）。ハーネス（`profile.yml`・import-linter 契約・CI）の
変更は本 feature の G5 が禁じているため、その表現力の隙間をここで埋める。

## 検査の作り

**AST で行う。** 文字列 grep はコメント・docstring に反応する
（実際 `embedding_index_file.py` のコメントには `numpy` の語がある）。
`import X` / `import X as y` / `from X import ...` をすべて捕捉し、
相対 import（`from .errors import ...` ＝ `ImportFrom` の `level > 0`）は
自パッケージ内なので許可する。

対象パスは `__file__` から辿る。`app` を import しないため、**違反モジュールが
存在しても収集時に落ちず、純粋な AST 検査として違反を報告できる**。

## なぜ `tests/` の直下にあるのか

本テストは `app/domain` と `app/application` の**両方**を検査する横断テストである。
`tests/domain/` に置くと、層ごとにテストを絞って回したとき（`pytest tests/application`）
application の検査が走らない。`tests/test_bdd_wiring.py` と同格の、
層に属さない検査としてルート直下に置く。
"""

import ast
import sys
from pathlib import Path

import pytest

# 許可するトップレベルパッケージ。これ以外は既定で拒否（fail closed）。
ALLOWED_ROOT_PACKAGES = frozenset(sys.stdlib_module_names) | {"app"}

# backend/tests/test_layer_purity.py → parents[0]=tests, [1]=backend
_APP_ROOT = Path(__file__).resolve().parents[1] / "app"

LAYER_NAMES = ("domain", "application")

# glob が空振りしてテストが素通りする事故を防ぐための期待件数（`__init__.py` を含む）。
EXPECTED_MODULE_COUNTS = {"domain": 8, "application": 4}

LAYER_MODULES = {layer: sorted((_APP_ROOT / layer).rglob("*.py")) for layer in LAYER_NAMES}

MODULE_PARAMS = [
    pytest.param(layer, module_path, id=f"{layer}/{module_path.name}")
    for layer in LAYER_NAMES
    for module_path in LAYER_MODULES[layer]
]


def _imported_modules(module_path: Path) -> set[str]:
    """モジュールが import している**絶対**モジュール名を AST から集める。

    相対 import（`level > 0`）は自パッケージ内なので集めない（＝常に許可）。
    """
    imported: set[str] = set()
    for node in ast.walk(ast.parse(module_path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module is not None:
            imported.add(node.module)
    return imported


@pytest.mark.parametrize("layer", LAYER_NAMES)
def test_走査対象のモジュールが期待どおり存在する(layer: str) -> None:
    assert len(LAYER_MODULES[layer]) >= EXPECTED_MODULE_COUNTS[layer]


@pytest.mark.parametrize(("layer", "module_path"), MODULE_PARAMS)
def test_標準ライブラリと自分自身以外をimportしない(layer: str, module_path: Path) -> None:
    """許可リスト方式。未知のサードパーティは名指ししていなくても拒否される。"""
    roots = {module.split(".")[0] for module in _imported_modules(module_path)}

    assert roots <= ALLOWED_ROOT_PACKAGES


@pytest.mark.parametrize(("layer", "module_path"), MODULE_PARAMS)
def test_外側の層をimportしない(layer: str, module_path: Path) -> None:
    """依存は内向きのみ。domain は `app.domain` だけ、application は `app.domain` と自層だけ。"""
    allowed_prefixes = ("app.domain", f"app.{layer}")
    app_modules = {module for module in _imported_modules(module_path) if module.startswith("app.")}

    assert all(module.startswith(allowed_prefixes) for module in app_modules)
