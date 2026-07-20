"""T34: 仕様書と実装を**機械的に**突き合わせる仕上げの回帰テスト。

T34 の確認事項のうち、目視では劣化を防げない2件をテストとして固定する。

1. **38シナリオ × 担当タスク**（tasks.md §3 の網羅表）。原本の `Scenario` 名・網羅表・
   `@scenario()` の明示バインドという3つの台帳が一致していることを検証する。
   一字でもずれれば pytest-bdd はシナリオを取り違える（あるいは静かに拾わなくなる）。
2. **`ErrorCode` → HTTP 写像表**（design.md §5.5）。実装の `ERROR_CODE_TO_STATUS` を、
   **design.md の表そのものを読んで**照合する。表をテスト側へ書き写すと、原本と写しが
   同時にずれる余地が残るため、ここで原本を直接読む唯一の場所とする。

仕様書は `Status: Approved` で凍結されている。このテストが赤くなったときに直すのは
**実装（またはバインド）の側**である。
ただし例外がひとつある: **パーサが空振りしたとき**（38行／14行を読み取れない）の原因は
実装ではなく**仕様書の書式変更**である。その場合に直すのはこのファイルのパーサ側になる。
"""

import re
from pathlib import Path
from typing import Final, NamedTuple

import pytest

from app.adapters.api.error_handling import ERROR_CODE_TO_STATUS
from app.domain.errors import ErrorCode
from tests.conftest import FEATURE_DIR, FEATURE_FILE

_TASKS_FILE: Final = FEATURE_DIR / "tasks.md"
_DESIGN_FILE: Final = FEATURE_DIR / "design.md"
_STEP_DEFS_DIR: Final = Path(__file__).resolve().parent / "step_defs"

_EXPECTED_SCENARIO_COUNT: Final = 38

# tasks.md §3 の表の1行。`| # | Rule | シナリオ名 | タグ | 担当タスク |`
# 先頭の `\d+`（連番）は取り出さないが、書式の目印として残す。これが無いと区切り行
# （`|---|---|`）や見出し行まで拾ってしまい、パーサが静かに水増しする。
_COVERAGE_ROW: Final = re.compile(
    r"^\|\s*\d+\s*\|[^|]+\|(?P<name>[^|]+)\|[^|]+\|(?P<task>[^|]+)\|\s*$",
    re.MULTILINE,
)
# 網羅表だけに付く注記（例: 「（**Outline**・5例）」）。原本の `Scenario` 名には含まれない。
_OUTLINE_NOTE: Final = re.compile(r"（\*\*Outline\*\*・\d+例）$")

# 原本の `Scenario:` / `Scenario Outline:` 見出し。
_FEATURE_SCENARIO: Final = re.compile(
    r"^\s*Scenario(?: Outline)?:\s*(?P<name>.+?)\s*$", re.MULTILINE
)

# `@scenario(FEATURE_FILE, "シナリオ名")` の明示バインド。
_BINDING: Final = re.compile(r"@scenario\(\s*FEATURE_FILE\s*,\s*\"(?P<name>[^\"]+)\"\s*\)")

# design.md §5.5 の表の1行。`| `CODE` | **422** | 意味 | 要件 |`
_STATUS_ROW: Final = re.compile(
    r"^\|\s*`(?P<code>[A-Z_]+)`\s*\|\s*\*\*(?P<status>\d{3})\*\*\s*\|", re.MULTILINE
)


class _Assignment(NamedTuple):
    """網羅表の1行（シナリオ名とその担当タスク）。"""

    scenario_name: str
    task_id: str


def _section(document: Path, heading: str) -> str:
    """見出しから次の水平線までを切り出す。"""
    body = document.read_text(encoding="utf-8")
    if heading not in body:
        raise AssertionError(f"{document.name} に見出し {heading!r} が無い")
    return body.split(heading, 1)[1].split("\n---", 1)[0]


def _coverage_table() -> tuple[_Assignment, ...]:
    """tasks.md §3 の網羅表を読む。"""
    section = _section(_TASKS_FILE, "## 3. 網羅確認")
    return tuple(
        _Assignment(
            scenario_name=_OUTLINE_NOTE.sub("", match["name"].strip()).strip(),
            task_id=match["task"].strip().strip("*"),
        )
        for match in _COVERAGE_ROW.finditer(section)
    )


def _feature_scenario_names() -> tuple[str, ...]:
    """Gherkin 原本の `Scenario` 名を出現順に読む。"""
    return tuple(
        match["name"]
        for match in _FEATURE_SCENARIO.finditer(Path(FEATURE_FILE).read_text(encoding="utf-8"))
    )


def _bindings() -> dict[str, list[str]]:
    """シナリオ名 → それを束ねているステップ定義モジュール名。"""
    found: dict[str, list[str]] = {}
    for module in sorted(_STEP_DEFS_DIR.glob("test_*.py")):
        for match in _BINDING.finditer(module.read_text(encoding="utf-8")):
            found.setdefault(match["name"], []).append(module.name)
    return found


def _design_status_table() -> dict[str, int]:
    """design.md §5.5 の写像表を読む。"""
    section = _section(_DESIGN_FILE, "### 5.5")
    return {match["code"]: int(match["status"]) for match in _STATUS_ROW.finditer(section)}


# --- 1. 38シナリオ × 担当タスク（tasks.md §3） ---------------------------------------------


def test_網羅表_38行を読み取れる() -> None:
    """パーサ自身が空振りしていないことの確認。以降の照合はこれに依存する。"""
    table = _coverage_table()

    assert len(table) == _EXPECTED_SCENARIO_COUNT
    assert len({row.scenario_name for row in table}) == _EXPECTED_SCENARIO_COUNT


def test_網羅表_原本のシナリオ名と過不足なく一致する() -> None:
    table_names = {row.scenario_name for row in _coverage_table()}
    feature_names = _feature_scenario_names()

    assert len(feature_names) == _EXPECTED_SCENARIO_COUNT
    assert table_names == set(feature_names)


def test_バインド_38シナリオすべてが束ねられている() -> None:
    bindings = _bindings()

    missing = {row.scenario_name for row in _coverage_table()} - set(bindings)
    assert missing == set()


def test_バインド_原本に無い名前を束ねていない() -> None:
    """存在しない名前へのバインドは pytest-bdd がエラーにするが、ここでも止める。"""
    unknown = set(_bindings()) - set(_feature_scenario_names())

    assert unknown == set()


def test_バインド_同一シナリオを複数モジュールが束ねていない() -> None:
    duplicated = {name: modules for name, modules in _bindings().items() if len(modules) > 1}

    assert duplicated == {}


def test_バインド_タスクごとに担当シナリオが漏れなく束ねられている() -> None:
    """網羅表のタスク単位で、担当シナリオが1件残らずバインドされていること。

    tasks.md はステップ定義の**モジュール構成を規定しない**（KT2 が述べるのは
    「Rule 固有のステップは各タスクのモジュールに置く」まで）。したがってタスクと
    モジュールの全単射までは要求せず、「そのタスクの担当分が漏れていない」ことだけを見る。
    こうしておけば、将来 1タスクのシナリオを2モジュールへ分割しても、
    実装が仕様に適合している限り赤くならない。
    """
    bindings = _bindings()

    unbound_by_task: dict[str, list[str]] = {}
    for row in _coverage_table():
        if row.scenario_name not in bindings:
            unbound_by_task.setdefault(row.task_id, []).append(row.scenario_name)

    assert unbound_by_task == {}


# --- 2. `ErrorCode` → HTTP 写像表（design.md §5.5） ----------------------------------------


def test_写像表_設計の表を14行読み取れる() -> None:
    assert len(_design_status_table()) == len(ErrorCode)


@pytest.mark.parametrize(("code_name", "expected_status"), sorted(_design_status_table().items()))
def test_写像表_設計の表と実装が一致する(code_name: str, expected_status: int) -> None:
    assert ERROR_CODE_TO_STATUS[ErrorCode[code_name]] == expected_status


def test_写像表_実装に設計外のコードが無い() -> None:
    assert {code.name for code in ERROR_CODE_TO_STATUS} == set(_design_status_table())
