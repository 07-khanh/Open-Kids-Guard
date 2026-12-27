"""Existing import-time initialization, isolated until the clean-DB milestone."""

import logging
import os
import sys
from . import database, models, security
from .settings import AGENT_DIR

def auto_migrate_db():
    """Bổ sung các cột còn thiếu trong SQLite mà không làm mất dữ liệu."""
    import sqlite3

    conn = sqlite3.connect(database.DB_PATH)

    try:
        cursor = conn.cursor()

        # Migration cho bảng devices.
        cursor.execute("PRAGMA table_info(devices)")
        existing_device_cols = {row[1] for row in cursor.fetchall()}

        if existing_device_cols:
            device_columns = {
                "user_id": "VARCHAR(50)",
                "device_hwid": "VARCHAR(100)",
                "pairing_code": "VARCHAR(20)",
                "pairing_expires_at": "DATETIME",
                "pairing_token": "VARCHAR(100)",
                "is_paired": "BOOLEAN DEFAULT 0",
                "child_profile_id": "INTEGER",
                "platform": "VARCHAR(50) DEFAULT 'Linux'",
                "ip_address": "VARCHAR(50)",
                "anti_tamper_active": "BOOLEAN DEFAULT 1",
                "content_filter_active": "BOOLEAN DEFAULT 1",
                "last_seen": "DATETIME",
                "created_at": "DATETIME DEFAULT CURRENT_TIMESTAMP",
            }

            for column_name, column_type in device_columns.items():
                if column_name not in existing_device_cols:
                    cursor.execute(
                        f"ALTER TABLE devices ADD COLUMN {column_name} {column_type}"
                    )
                    logging.info(
                        "Database migration: added devices.%s",
                        column_name,
                    )

        # Migration cho bảng alert_logs (nếu bảng đã tồn tại).
        cursor.execute("PRAGMA table_info(alert_logs)")
        existing_alert_cols = {row[1] for row in cursor.fetchall()}

        if existing_alert_cols and "category" not in existing_alert_cols:
            cursor.execute(
                "ALTER TABLE alert_logs "
                "ADD COLUMN category VARCHAR(50) "
                "DEFAULT 'UNAPPROVED_ACCESS'"
            )
            logging.info("Database migration: added alert_logs.category")

        if "device_id" not in existing_alert_cols:
            cursor.execute("ALTER TABLE alert_logs ADD COLUMN device_id VARCHAR REFERENCES devices(id)")
        if "attempt_count" not in existing_alert_cols:
            cursor.execute("ALTER TABLE alert_logs ADD COLUMN attempt_count INTEGER NOT NULL DEFAULT 1")

        for table in ("minimal_telemetry_logs", "child_requests"):
            columns = {row[1] for row in cursor.execute(f"PRAGMA table_info({table})")}
            if "device_id" not in columns:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN device_id VARCHAR REFERENCES devices(id)")
            cursor.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_device_id ON {table}(device_id)")

        # Keep the paired device first when upgrading a database with duplicate assignments.
        cursor.execute("""
            UPDATE devices
            SET child_profile_id = NULL, is_paired = 0, status = 'OFFLINE',
                pairing_code = NULL, pairing_expires_at = NULL, pairing_token = NULL,
                device_hwid = NULL
            WHERE id IN (
                SELECT id FROM (
                    SELECT id, ROW_NUMBER() OVER (
                        PARTITION BY child_profile_id
                        ORDER BY is_paired DESC, last_seen DESC, created_at DESC, id
                    ) AS position FROM devices WHERE child_profile_id IS NOT NULL
                ) WHERE position > 1
            )
        """)
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_devices_child_profile ON devices(child_profile_id)")
        for child_id, pin in cursor.execute("SELECT id, pin FROM child_profiles").fetchall():
            if pin and not security.is_pin_hash(pin):
                cursor.execute("UPDATE child_profiles SET pin = ? WHERE id = ?", (security.hash_pin(pin), child_id))

        conn.commit()

    except sqlite3.Error:
        conn.rollback()
        logging.exception(
            "Database migration failed for %s",
            database.DB_PATH,
        )
        raise

    finally:
        conn.close()



def initialize_backend():
    models.Base.metadata.create_all(bind=database.engine)
    provisioned = security.core_provisioned()
    if not provisioned:
        auto_migrate_db()
    # Legacy UDP port 8889 discovery is retired on provisioned v1 HTTPS servers
    # unless explicitly opted in for legacy development tests.
    if not provisioned or os.getenv("MMT_ENABLE_LEGACY_DISCOVERY") == "1":
        try:
            if AGENT_DIR not in sys.path:
                sys.path.insert(0, AGENT_DIR)
            from lan_discovery import start_discovery_responder
            start_discovery_responder(http_port=8008)
        except Exception:
            pass
    # Provisioned v1 servers advertise address-only HTTPS hints on UDP 8890
    # (never installs trust or transmits credentials; disable via MMT_DISABLE_V1_DISCOVERY=1).
    if provisioned and os.getenv("MMT_DISABLE_V1_DISCOVERY") != "1":
        try:
            from shared.lan_discovery_v1 import start_v1_discovery_responder
            v1_port = int(os.getenv("MMT_HTTPS_PORT") or "8008")
            start_v1_discovery_responder(https_port=v1_port)
        except Exception:
            pass
