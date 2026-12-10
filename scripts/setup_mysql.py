"""Connect GYMORA to MySQL (e.g. so you can browse the data in MySQL Workbench).

    python scripts/setup_mysql.py    (add --visible to see the password as you type it)

It asks for your MySQL login, tests it, creates the database if it is missing and saves the settings
to a `.env` file at the project root. After that just run `python scripts/seed.py` and `python run.py` as usual.
Delete the `.env` file to go back to the local SQLite file.
"""
import getpass
import os
import sys

import pymysql

ENV_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")


def explain(err):
    """Turn a PyMySQL error into plain advice."""
    code = err.args[0] if err.args and isinstance(err.args[0], int) else None
    text = str(err)
    if code == 1045:
        return ("MySQL rejected that username or password.\n"
                "  - Use exactly the user + password of the connection that works in MySQL Workbench.\n"
                "  - Forgot it? In Workbench run:  ALTER USER 'root'@'localhost' IDENTIFIED BY 'NewPass123';")
    if code == 2003 or "Can't connect" in text or "refused" in text.lower():
        return ("Could not reach the MySQL server.\n"
                "  - Check the host and port (default localhost / 3306; Workbench shows yours on the connection).\n"
                "  - Make sure the MySQL service is running (Windows: Services -> MySQL80 -> Start).")
    if "cryptography" in text:
        return "Run:  pip install cryptography   (MySQL 8 needs it for password login), then try again."
    return text


def connect(host, port, user, password):
    return pymysql.connect(host=host, port=port, user=user, password=password, charset="utf8mb4", connect_timeout=8)


def create_database(conn, name):
    if not name.replace("_", "").isalnum():
        raise ValueError("Database name may only contain letters, numbers and underscores.")
    with conn.cursor() as cur:
        cur.execute(f"CREATE DATABASE IF NOT EXISTS `{name}` CHARACTER SET utf8mb4")
    conn.commit()


def write_env(host, port, user, password, name, path=ENV_PATH):
    lines = ["# GYMORA local settings. Keep this file private. Delete it to go back to SQLite.",
             f"MYSQL_HOST={host}", f"MYSQL_PORT={port}", f"MYSQL_USER={user}",
             f"MYSQL_PASSWORD={password}", f"MYSQL_DATABASE={name}"]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def main():
    print("GYMORA MySQL setup (press Enter to accept the value in brackets)\n")
    host = input("MySQL host [localhost]: ").strip() or "localhost"
    port_text = input("MySQL port [3306]: ").strip() or "3306"
    user = input("MySQL user [root]: ").strip() or "root"
    visible = "--visible" in sys.argv
    password = input("MySQL password (visible): ") if visible else getpass.getpass("MySQL password (typing is hidden): ")
    print(f"  (received a password of {len(password)} characters)")
    name = input("Database name [gymora]: ").strip() or "gymora"
    try:
        port = int(port_text)
    except ValueError:
        sys.exit("Port must be a number, e.g. 3306.")
    try:
        conn = connect(host, port, user, password)
    except pymysql.MySQLError as err:
        sys.exit(f"\nCould not log in as {user}@{host}:{port}.\n" + explain(err) +
                 "\n\nTip: run again with  python setup_mysql.py --visible  to see what you type.")
    try:
        create_database(conn, name)
    except (pymysql.MySQLError, ValueError) as err:
        sys.exit("\nLogged in, but could not create the database.\n" + explain(err))
    finally:
        conn.close()
    write_env(host, port, user, password, name)
    print(f"\nConnected. Database '{name}' is ready and settings were saved to {ENV_PATH}")
    print("\nNext:\n  python scripts/seed.py     (demo data, optional)\n  python run.py\n"
          f"Then in MySQL Workbench: refresh SCHEMAS and open '{name}' -> Tables.")


if __name__ == "__main__":
    main()