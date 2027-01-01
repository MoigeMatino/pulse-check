"""Set an account's password: the way back in for whoever runs the database.

    python scripts/set_password.py

It asks for the database address (or reads DATABASE_URL), the account's email, and
the new password twice, all but the email hidden. The password must meet the
sign-up rule. It sets the password and ends the account's sessions. It prints
nothing secret: no password, hash or database address, and no SQL.

Until "Forgot password?" exists (it needs email), this is how a locked-out owner
gets back in.
"""

import getpass
import os
import sys
from contextlib import contextmanager
from pathlib import Path

from passlib.context import CryptContext
from sqlalchemy import delete, func
from sqlmodel import Session, create_engine, select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# The same hashing as app.auth. Imported separately so the script needs only
# the database address, not the app's other settings.
hasher = CryptContext(schemes=["bcrypt"], deprecated="auto")


@contextmanager
def app_importable(url: str):
    """Importing from `app` loads the web app, which requires a database address
    and two settings this script never uses (it signs nobody in). Supply what's
    missing while the app loads, then put the environment back as it was."""
    needed = {
        "DATABASE_URL": url,
        "SECRET_KEY": "not-used-by-set-password",
        "ENCRYPTION_ALGO": "HS256",
    }
    added = [name for name in needed if name not in os.environ]
    os.environ.update({name: needed[name] for name in added})
    try:
        yield
    finally:
        for name in added:
            os.environ.pop(name, None)


class Refused(Exception):
    """A reason nothing was changed, fit to show the person."""


def set_password(db: Session, email: str, password: str) -> tuple[str, int]:
    """Set the password of the account with this email (capitals ignored) and end
    its sessions. Returns the account's email as stored, and how many sessions
    were ended."""
    from app.api.v1.models import RefreshToken, User
    from app.api.v1.schemas import UserCreate

    try:
        UserCreate.validate_password(password)
    except ValueError as error:
        raise Refused(" ".join(str(error).split()) + ". Nothing was changed.")
    wanted = email.strip().lower()
    users = db.exec(select(User).where(func.lower(User.email) == wanted)).all()
    if not users:
        raise Refused("No account has that email. Nothing was changed.")
    if len(users) > 1:
        raise Refused(
            "More than one account has that email with different capitals. "
            "Nothing was changed."
        )
    user = users[0]
    user.password_hash = hasher.hash(password)
    db.add(user)
    ended = db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
    db.commit()
    return user.email, ended.rowcount


def main() -> int:
    url = os.environ.get("DATABASE_URL") or getpass.getpass("Database URL (hidden): ")
    email = input("Email: ")
    password = getpass.getpass("New password (hidden): ")
    if getpass.getpass("Same password again: ") != password:
        print("The two passwords differ. Nothing was changed.")
        return 1
    engine = create_engine(url.strip(), echo=False)
    with app_importable(url.strip()), Session(engine) as db:
        try:
            account, ended = set_password(db, email, password)
        except Refused as reason:
            print(reason)
            return 1
    print(
        f"Password set for {account}. Sessions ended: {ended}. "
        "A sign-in already open stays valid for at most 30 minutes."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
