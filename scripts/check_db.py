import sqlite3


def main() -> None:
    conn = sqlite3.connect("project/database/expense.db")
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    print([r[0] for r in rows])
    conn.close()


if __name__ == "__main__":
    main()

