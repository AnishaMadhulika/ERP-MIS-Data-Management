"""Regression tests for the end-to-end health-check fixes.

Covers:
- bounded attendance export date range (366-day cap, matching operations reports)
- idempotent demo seeding that never silently rewrites existing demo accounts
- configurable Flask-Limiter storage (RATELIMIT_STORAGE_URI)
"""
import os
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models import User
from seed_demo import seed_demo_data
from tests.test_attendance_module import add_attendance, add_employee, add_user, authenticate_as, setup_module_data


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_attendance_export_rejects_ranges_over_one_year(client, app):
    _dept, _manager, staff_id, employee_id = setup_module_data(app)
    add_attendance(app, employee_id, date.today(), created_by=staff_id)
    authenticate_as(client, app, "att_manager")

    too_long = client.get(
        "/attendance/export/csv",
        query_string={
            "start_date": (date.today() - timedelta(days=400)).isoformat(),
            "end_date": date.today().isoformat(),
        },
    )
    assert too_long.status_code == 400
    assert "one year" in too_long.get_data(as_text=True)


def test_attendance_export_allows_ranges_up_to_one_year(client, app):
    _dept, _manager, staff_id, employee_id = setup_module_data(app)
    add_attendance(app, employee_id, date.today(), created_by=staff_id)
    authenticate_as(client, app, "att_manager")

    response = client.get(
        "/attendance/export/csv",
        query_string={
            "start_date": (date.today() - timedelta(days=366)).isoformat(),
            "end_date": date.today().isoformat(),
        },
    )
    assert response.status_code == 200
    assert response.headers["Content-Type"] == "text/csv"


def _demo_credentials(full_name="Demo Manager", password="Demo-Manager-2026!"):
    return {
        "manager": {
            "username": "demo_manager",
            "email": "demo-manager@example.com",
            "full_name": full_name,
            "password": password,
        },
        "staff": {
            "username": "demo_staff",
            "email": "demo-staff@example.com",
            "full_name": "Demo Staff",
            "password": "Demo-Staff-2026!",
        },
    }


def test_demo_seed_rerun_does_not_overwrite_existing_accounts(app):
    with app.app_context():
        first = seed_demo_data(db.session, today=date(2026, 10, 3), demo_credentials=_demo_credentials())
        assert first["demo_accounts"] == 2
        original_hash = db.session.scalar(
            select(User.password_hash).where(User.username == "demo_manager")
        )

        # Second run with different configured credentials must not rewrite.
        rerun = seed_demo_data(
            db.session,
            today=date(2026, 10, 3),
            demo_credentials=_demo_credentials(
                full_name="Overwritten Manager", password="Different-Password-9!"
            ),
        )
        assert rerun["demo_accounts"] == 2
        user = db.session.scalar(select(User).where(User.username == "demo_manager"))
        assert user.password_hash == original_hash
        assert user.full_name == "Demo Manager"
        assert user.check_password("Demo-Manager-2026!")
        db.session.rollback()


def test_demo_seed_reports_existing_non_active_demo_account(app):
    with app.app_context():
        seed_demo_data(db.session, today=date(2026, 10, 3), demo_credentials=_demo_credentials())
        manager = db.session.scalar(select(User).where(User.username == "demo_manager"))
        manager.status = "disabled"
        db.session.add(manager)
        db.session.commit()

        with pytest.raises(ValueError) as excinfo:
            seed_demo_data(db.session, today=date(2026, 10, 3), demo_credentials=_demo_credentials())
        assert "already exists" in str(excinfo.value)
        assert excinfo.value.args and "disabled" in excinfo.value.args[0]
        db.session.rollback()


def test_limiter_storage_uri_is_configurable():
    """The Limiter must honour RATELIMIT_STORAGE_URI without warning."""

    def _probe(storage_uri_env):
        env = dict(os.environ)
        if storage_uri_env:
            env["RATELIMIT_STORAGE_URI"] = storage_uri_env
        env.pop("RATELIMIT_STORAGE_URI", None) if not storage_uri_env else None
        env["DATABASE_URL"] = env.get("DATABASE_URL") or "sqlite:///:memory:"
        env["APP_ENV"] = "development"
        code = (
            "from flask import Flask; from app.extensions import limiter; "
            "app = Flask(__name__); app.config.update(SECRET_KEY='x', TESTING=True); "
            "limiter.init_app(app); print(limiter._storage_uri)"
        )
        return subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            cwd=PROJECT_ROOT,
            env=env,
        )

    default = _probe("")
    assert default.returncode == 0
    assert default.stdout.strip() == "None"

    configured = _probe("memory://health-check-test")
    assert configured.returncode == 0
    assert configured.stdout.strip() == "memory://health-check-test"
