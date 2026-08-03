"""
Configuration constants for the refactored diary app.
"""

from datetime import timedelta

DB_PATH = "diary.db"
BCRYPT_ROUNDS = 12  # passlib will honor this work factor via bcrypt
SESSION_TIMEOUT = timedelta(hours=2)
PASSWORD_RESET_TIMEOUT = timedelta(hours=1)

# Rate limiting: max attempts in window
RATE_LIMIT_WINDOW_SECONDS = 300  # 5 minutes
RATE_LIMIT_MAX_ATTEMPTS = 5

# Admin user (created on initialization if not present)
DEFAULT_ADMIN = {
    "username": "admin",
    "password": "ChangeMe123!",  # will be hashed on first init; instruct user to change
}

# Logging configuration
LOG_LEVEL = "INFO"
