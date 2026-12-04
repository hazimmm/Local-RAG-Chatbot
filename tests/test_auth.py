from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.auth import (
    create_token,
    get_current_user,
    hash_password,
    require_admin,
    verify_password,
)
from app.config import JWT_ALGORITHM, JWT_SECRET
from app.models import User


class FakeDb:
    """Stands in for a SQLAlchemy session: db.get(User, id) looks up a dict."""

    def __init__(self, *users: User):
        self.users = {u.id: u for u in users}

    def get(self, _model, user_id):
        return self.users.get(user_id)


def creds(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def make_user(role="user") -> User:
    return User(id="u1", username="sam", role=role, password_hash="x")


def test_password_hash_is_not_plaintext_and_verifies():
    hashed = hash_password("s3cret")
    assert hashed != "s3cret"
    assert verify_password("s3cret", hashed)
    assert not verify_password("wrong", hashed)


def test_same_password_hashes_differently_each_time():
    assert hash_password("s3cret") != hash_password("s3cret")


def test_token_carries_user_id_and_role():
    payload = jwt.decode(create_token(make_user("admin")), JWT_SECRET,
                         algorithms=[JWT_ALGORITHM])
    assert payload["sub"] == "u1"
    assert payload["role"] == "admin"


def test_valid_token_returns_the_user():
    user = make_user()
    got = get_current_user(creds(create_token(user)), FakeDb(user))
    assert got is user


def test_missing_credentials_is_401():
    with pytest.raises(HTTPException) as exc:
        get_current_user(None, FakeDb())
    assert exc.value.status_code == 401


def test_garbage_token_is_401():
    with pytest.raises(HTTPException) as exc:
        get_current_user(creds("not-a-token"), FakeDb())
    assert exc.value.status_code == 401


def test_expired_token_is_401():
    expired = jwt.encode(
        {"sub": "u1", "role": "user",
         "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        JWT_SECRET, algorithm=JWT_ALGORITHM)
    with pytest.raises(HTTPException) as exc:
        get_current_user(creds(expired), FakeDb(make_user()))
    assert exc.value.status_code == 401


def test_token_signed_with_other_secret_is_401():
    forged = jwt.encode(
        {"sub": "u1", "role": "admin",
         "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        "some-other-secret", algorithm=JWT_ALGORITHM)
    with pytest.raises(HTTPException) as exc:
        get_current_user(creds(forged), FakeDb(make_user()))
    assert exc.value.status_code == 401


def test_token_for_deleted_user_is_401():
    token = create_token(make_user())
    with pytest.raises(HTTPException) as exc:
        get_current_user(creds(token), FakeDb())  # user no longer in db
    assert exc.value.status_code == 401


def test_require_admin_blocks_regular_users_and_allows_admins():
    with pytest.raises(HTTPException) as exc:
        require_admin(make_user("user"))
    assert exc.value.status_code == 403
    admin = make_user("admin")
    assert require_admin(admin) is admin
