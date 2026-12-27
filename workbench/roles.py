"""Manage existing local workbench accounts from the host console only."""
import argparse
from pathlib import Path

from .accounts import Accounts


def assign(accounts, username, role):
    with accounts.connect() as conn:
        user = conn.execute("SELECT uid, name FROM users WHERE canonical=?",
                            (username.casefold(),)).fetchone()
        if not user:
            raise ValueError("请先在工作台注册该账号。")
        if role == "member":
            conn.execute("DELETE FROM approval_roles WHERE uid=?", (user["uid"],))
        else:
            conn.execute("""INSERT INTO approval_roles(uid,role) VALUES (?,?)
                            ON CONFLICT(uid) DO UPDATE SET role=excluded.role""", (user["uid"], role))
        return user["name"]


def main():
    parser = argparse.ArgumentParser(description="指定本机知识审批中心的账号角色，member 可撤销审批权限")
    parser.add_argument("username")
    parser.add_argument("role", choices=["member", "reviewer", "publisher"])
    args = parser.parse_args()
    db = Path(__file__).resolve().parents[1] / "private" / "decision-ui-users.sqlite"
    if not db.is_file():
        parser.error("请先启动工作台并注册账号。")
    try:
        name = assign(Accounts(db), args.username, args.role)
    except ValueError as exc:
        parser.error(str(exc))
    print(name, args.role)


if __name__ == "__main__":
    main()
