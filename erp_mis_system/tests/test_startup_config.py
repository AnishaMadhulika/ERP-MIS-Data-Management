"""Startup configuration safety: SQLite fallback policy and admin seeding.

Covers the ALLOW_SQLITE_FALLBACK enforcement in create_app and the rule that
automatic administrator creation never uses a hard-coded or weak default
password.
"""

import pytest

from app import _seed_default_departments_and_admin, create_app
from app.extensions import db
from app.models import User


def _prod_fallback_config():
    """Mirrors ProductionConfig when DATABASE_URL is missing."""

    class ProdSQLiteFallback:
        SECRET_KEY = "prod-fallback-test-key"
        SQLALCHEMY_DATABASE_URI = "sqlite:///fallback_prod.sqlite3"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        _used_sqlite_fallback = True
        USED_SQLITE_FALLBACK = True
        ALLOW_SQLITE_FALLBACK = False
        TESTING = False
        WTF_CSRF_ENABLED = False

    return ProdSQLiteFallback


def _dev_fallback_config():
    class DevSQLiteFallback:
        SECRET_KEY = "dev-fallback-test-key"
        SQLALCHEMY_DATABASE_URI = "sqlite:///fallback_dev.sqlite3"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        _used_sqlite_fallback = True
        ALLOW_SQLITE_FALLBACK = True
        TESTING = False
        WTF_CSRF_ENABLED = False

    return DevSQLiteFallback


def test_production_without_database_url_and_fallback_disallowed_fails():
    with pytest.raises(RuntimeError, match="ALLOW_SQLITE_FALLBACK"):
        create_app(_prod_fallback_config())


def test_fallback_allowed_when_explicitly_enabled():
    app = create_app(_dev_fallback_config())
    assert app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite")
    with app.app_context():
        db.session.remove()
        db.drop_all()


def test_fallback_flag_absent_config_not_blocked():
    """Custom configs that explicitly set their own URI must keep working."""
    Custom = _prod_fallback_config()
    Custom.USED_SQLITE_FALLBACK = False
    app = create_app(Custom)
    assert app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite")
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def seed_app(tmp_path):
    class SeedConfig:
        SECRET_KEY = "seed-test-key"
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'seed.sqlite3'}"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        WTF_CSRF_ENABLED = False
        _used_sqlite_fallback = False
        ALLOW_SQLITE_FALLBACK = True

    app = create_app(SeedConfig)
    app.config.update(TESTING=True)
    with app.app_context():
        db.create_all()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


def _find_admin(username):
    return db.session.scalar(db.select(User).where(User.username == username))


USER_ENV = {
    "ADMIN_USERNAME": "bootadmin",
    "ADMIN_EMAIL": "bootadmin@example.test",
    "ADMIN_FULL_NAME": "Boot Administrator",
}


def test_no_admin_created_without_admin_password(seed_app, monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", USER_ENV["ADMIN_USERNAME"])
    monkeypatch.setenv("ADMIN_EMAIL", USER_ENV["ADMIN_EMAIL"])
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)

    _seed_default_departments_and_admin(seed_app)
    with seed_app.app_context():
        assert _find_admin("bootadmin") is None
        admin = db.session.scalar(db.select(User).where(User.email == USER_ENV["ADMIN_EMAIL"]))
        assert admin is None


def test_weak_admin_password_rejected_at_auto_seed(seed_app, monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", USER_ENV["ADMIN_USERNAME"])
    monkeypatch.setenv("ADMIN_EMAIL", USER_ENV["ADMIN_EMAIL"])
    monkeypatch.setenv("ADMIN_PASSWORD", "short1!")

    _seed_default_departments_and_admin(seed_app)
    with seed_app.app_context():
        user = _find_admin("bootadmin")
        assert user is None


def test_admin_created_when_password_meets_policy(seed_app, monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", USER_ENV["ADMIN_USERNAME"])
    monkeypatch.setenv("ADMIN_EMAIL", USER_ENV["ADMIN_EMAIL"])
    monkeypatch.setenv("ADMIN_PASSWORD", "Boot2-Str0ng-Pass!")

    _seed_default_departments_and_admin(seed_app)
    with seed_app.app_context():
        user = _find_admin("bootadmin")
        assert user is not None
        assert user.role == "admin"
        assert user.status == "active"
        assert user.check_password("Boot2-Str0ng-Pass!")


def test_default_departments_created_once(seed_app):
    from app.models import Department

    _seed_default_departments_and_admin(seed_app)
    with seed_app.app_context():
        names = {name for (name,) in db.session.execute(db.select(Department.name))}
        assert {"HR", "Finance", "Sales", "Purchase", "Operations"} <= names
        _seed_default_departments_and_admin(seed_app)
        assert db.session.scalar(
            db.select(db.func.count(Department.id)).where(Department.name == "HR")
        ) == 1
