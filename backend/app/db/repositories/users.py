from mysql.connector import errors, errorcode
from .. import pool


class DuplicateEmail(Exception):
    pass


def create(email: str, name: str, password_hash: str, is_demo: bool = False) -> int:
    try:
        new_id, _ = pool.execute(
            "INSERT INTO users (email, name, password_hash, is_demo) VALUES (%s, %s, %s, %s)",
            (email.lower(), name, password_hash, int(is_demo)))
    except errors.IntegrityError as e:
        if e.errno == errorcode.ER_DUP_ENTRY:
            raise DuplicateEmail(email) from e
        raise
    return new_id


def get_by_email(email: str) -> dict | None:
    return pool.fetch_one("SELECT * FROM users WHERE email = %s", (email.lower(),))


def get_by_id(user_id: int) -> dict | None:
    return pool.fetch_one("SELECT * FROM users WHERE id = %s", (user_id,))


def update_password(user_id: int, password_hash: str) -> None:
    pool.execute("UPDATE users SET password_hash = %s WHERE id = %s", (password_hash, user_id))


def delete(user_id: int) -> None:
    pool.execute("DELETE FROM users WHERE id = %s", (user_id,))


def bump_token_version(user_id: int) -> None:
    pool.execute("UPDATE users SET token_version = token_version + 1 WHERE id = %s", (user_id,))
