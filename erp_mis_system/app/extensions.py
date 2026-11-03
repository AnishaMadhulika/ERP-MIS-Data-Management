import os

from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()
# In-memory rate-limit storage is fine for a single dev process but resets on
# restart and is per-worker in production. Set RATELIMIT_STORAGE_URI
# (e.g. redis://host:6379/0) for multi-process deployments.
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[],
    storage_uri=os.getenv("RATELIMIT_STORAGE_URI") or None,
)
