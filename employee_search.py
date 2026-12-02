from dataclasses import dataclass
import logging
import sqlite3


logger = logging.getLogger(__name__) 


class InvalidInputError(ValueError):
    """検索名または件数が不正です。"""


class AccessDeniedError(PermissionError):
    """ログインまたは検索権限がありません。"""


class NoEmployeesFoundError(LookupError):
    """検索結果が0件です。"""


class SearchServiceError(RuntimeError):
    """社員検索処理で障害が発生しました。"""


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """認証ミドルウェアで検証済みのサーバー側情報。"""

    employee_id: int
    role: str


@dataclass(frozen=True)
class EmployeeSearchResult:
    """返却項目は氏名と業務用メールアドレスのみです。"""

    name: str
    business_email: str


def search_employees(
    principal: AuthenticatedPrincipal | None,
    search_name: str,
    count: int,
    db: sqlite3.Connection,
) -> list[EmployeeSearchResult]:
    """認証済み一般社員が、自部署の社員を氏名部分一致で検索します。"""

    if principal is None:
        raise AccessDeniedError("ログインが必要です")
    if principal.role != "employee":
        raise AccessDeniedError("この操作を行う権限がありません")

    if not isinstance(search_name, str):
        raise InvalidInputError("検索名は文字列で指定してください")

    search_name = search_name.strip()
    if not 1 <= len(search_name) <= 100:
        raise InvalidInputError("検索名は1〜100文字で指定してください")

    # bool は int のサブクラスなので明示的に除外します。
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 100:
        raise InvalidInputError("件数は1〜100の整数で指定してください")

    try:
        # 部署IDはクライアント入力ではなく、本人の社員レコードから取得します。
        row = db.execute(
            """
            SELECT department_id
            FROM employees
            WHERE employee_id = ?
            """,
            (principal.employee_id,),
        ).fetchone()

        if row is None:
            raise AccessDeniedError("社員情報を確認できません")

        department_id = row[0]

        # LIKE のワイルドカード文字をエスケープします。
        escaped_name = (
            search_name
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        pattern = f"%{escaped_name}%"

        rows = db.execute(
            """
            SELECT full_name, business_email
            FROM employees
            WHERE department_id = ?
              AND full_name LIKE ? ESCAPE '\\'
            LIMIT ?
            """,
            (department_id, pattern, count),
        ).fetchall()

    except AccessDeniedError:
        raise
    except sqlite3.Error:
        # 検索語や社員情報はログに残しません。
        logger.error("employee_search_failed category=database_error")
        raise SearchServiceError("社員検索で障害が発生しました") from None

    if not rows:
        raise NoEmployeesFoundError("該当する社員はいません")

    return [
        EmployeeSearchResult(name=name, business_email=email)
        for name, email in rows
    ]
