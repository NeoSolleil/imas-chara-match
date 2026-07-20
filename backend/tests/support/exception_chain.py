"""送出された例外から**到達できる文字列**を集めるテスト用ヘルパ（R-15・design.md §3.7）。

`DomainError` 自体が非公開データを持たないことは `domain/errors.py` の構造が保証する。
残る漏洩面は**連鎖した元例外**である。とくに `json.JSONDecodeError` は `.doc` に
パース対象の文字列全体（＝台帳の `profile_text` や埋め込みベクトルの全文）を保持するため、
`__cause__` / `__context__` を1つでも残すと、その原文がプロセス寿命ぶん到達可能になる。

連鎖と並ぶもう一つの経路が `__traceback__` である（`traceback_locals_text`）。
連鎖を断っても、例外がトレースバックを持つ限り、送出時点の各フレームの
**ローカル変数**（ローダが読み込んだレコード列そのもの）が到達可能なまま残る。

「レスポンスに出ない」ことと「メモリから到達できない」ことは別の性質である。
ここが見るのは後者（コアダンプ・デバッガ経由の露出面）。
"""

from typing import Final

# 例外が中身を抱え込む属性。`JSONDecodeError.doc` はパース対象の文字列そのもの。
_PAYLOAD_ATTRIBUTES: Final = ("doc",)


def reachable_text(error: BaseException) -> str:
    """`__cause__` / `__context__` を辿り、到達できる文字列をすべて連結して返す。

    連鎖は**単線ではなく木**である。`except` の中で `raise X from Y` と書くと
    `__cause__`（= Y）と `__context__`（= 捕捉中の例外）の両方がセットされるため、
    どちらか一方で打ち切ると他方にぶら下がった原文を見落とす（偽陰性）。
    合流・循環は `seen` が吸収する。
    """
    parts: list[str] = []
    seen: set[int] = set()
    pending: list[BaseException] = [error]

    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        parts.extend((repr(current), str(current)))
        parts.extend(_payload_strings(current))
        links = (current.__cause__, current.__context__)
        pending.extend(link for link in links if link is not None)

    return "\n".join(parts)


def traceback_locals_text(error: BaseException) -> str:
    """`__traceback__` の各フレームのローカル変数から到達できる文字列を連結して返す。

    `reachable_text` が見る連鎖とは**独立した経路**である。連鎖を断っても、
    トレースバックが生きていればフレームのローカル変数が原文を掴み続ける。
    保持され続ける例外（起動時に組み立てへ失敗した `DomainError` 等）では、
    これがプロセス寿命ぶんの露出面になる。
    """
    parts: list[str] = []
    frame = error.__traceback__

    while frame is not None:
        parts.append(repr(frame.tb_frame.f_locals))
        frame = frame.tb_next

    return "\n".join(parts)


def _payload_strings(error: BaseException) -> list[str]:
    values = (getattr(error, name, None) for name in _PAYLOAD_ATTRIBUTES)
    return [value for value in values if isinstance(value, str)]
