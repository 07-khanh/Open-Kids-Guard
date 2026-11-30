"""Run the same atomic retention pass as the hourly server worker.

Usage: python -m backend.scripts.retention
Requires the existing MMT_DB_PATH; never creates/resets a database or asks for passwords.
"""
from backend.app.services.retention import run_once

if __name__ == '__main__':
    print(run_once())
