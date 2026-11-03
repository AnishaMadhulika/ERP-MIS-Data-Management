"""Performance benchmark for key pages (dev tooling, not part of the suite)."""
import statistics
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app
from app.extensions import db
from app.models import AttendanceRecord, Department, Employee, OperationRecord, User


class BenchConfig:
    SECRET_KEY = "bench-key"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False
    TESTING = True
    RATELIMIT_LOGIN = "10000 per minute"
    RATELIMIT_REGISTER = "10000 per minute"


def seed(app):
    with app.app_context():
        db.create_all()
        dept = Department(name="BenchDept")
        db.session.add(dept)
        db.session.flush()
        for username, role in (("bench_admin", "admin"), ("bench_mgr", "manager"), ("bench_de", "data_entry")):
            u = User(full_name=username, username=username, email=f"{username}@x.test",
                     department_id=dept.id, role=role, status="active")
            u.set_password("Bench-Pass-123!")
            db.session.add(u)
        db.session.flush()
        for i in range(300):
            emp = Employee(
                employee_code=f"BENCH-{i:04d}", full_name=f"Bench Employee {i}",
                email=f"bench{i}@x.test", designation="Analyst", department_id=dept.id,
                joining_date=date.today() - timedelta(days=400), status="active",
            )
            db.session.add(emp)
            db.session.flush()
            for d in range(30):
                db.session.add(AttendanceRecord(
                    employee_id=emp.id, attendance_date=date.today() - timedelta(days=d),
                    status="present" if d % 5 else "late", verification_status="verified",
                ))
            for t in range(3):
                db.session.add(OperationRecord(
                    record_date=date.today() - timedelta(days=t), employee_id=emp.id,
                    department_id=dept.id, task_operation="Task", total_records=10,
                    completed=6, pending=4, status="verified",
                    submitted_by=db.session.scalar(db.select(User.id).limit(1)),
                ))
        db.session.commit()


def login(client, app, username):
    app.logger.info("")  # no-op
    resp = client.post("/login", data={"username": username, "password": "Bench-Pass-123!"})
    assert resp.status_code in (200, 302), resp.status_code


def time_path(client, path, repeats=3):
    times = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        resp = client.get(path)
        dt = time.perf_counter() - t0
        assert resp.status_code == 200, f"{path} -> {resp.status_code}"
        times.append(dt)
    return min(times), statistics.median(times)


def main():
    stamp = sys.argv[1] if len(sys.argv) > 1 else "measure"
    tmp = tempfile.mkdtemp()
    Path(tmp, "instance").mkdir(exist_ok=True)
    app = create_app(BenchConfig)
    seed(app)
    client = app.test_client()
    from sqlalchemy import select

    with app.app_context():
        admin_id = str(db.session.scalar(select(User.id).where(User.username == "bench_admin")))
    with client.session_transaction() as s:
        s["_user_id"] = admin_id
        s["_fresh"] = True
    results = {}
    pages = ["/dashboard", "/employees/", "/employees/personal-data",
             "/attendance/", "/attendance/monthly", "/reports/operations",
             "/reports/", "/admin/users/audit-logs", "/data-quality/"]
    for path in pages:
        best, median = time_path(client, path)
        results[path] = best
        print(f"{path:30s} best={best*1000:7.1f}ms")
    print(f"== {stamp} == total best {sum(results.values())*1000:.1f}ms")


if __name__ == "__main__":
    main()
