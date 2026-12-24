import json
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import db, production, test_seed
from app.main import app
from app.routers.reports import summary
from app.routers.public import public_ticket, PUBLIC_FIELDS
from app.tickets_common import ticket_detail


class ProductionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, clear=True, OPS_DB=tmp.name + "/ops.db",
                         OPS_DB_CONFIG=tmp.name + "/config.json",
                         OPS_ADMIN_PASSWORD="strong-admin", OPS_LEADER_PASSWORD="strong-leader")
        env.start()
        self.addCleanup(env.stop)

    def test_new_database(self):
        db.init_db()
        db.init_db()
        with closing(db.connect()) as conn:
            self.assertEqual({r[0] for r in conn.execute("SELECT username FROM staff")}, {"admin", "leader"})
            for table in ("tickets", "rooms", "assets", "materials", "stock_logs"):
                self.assertEqual(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
            for table in ("devices", "fault_types", "material_categories"):
                self.assertGreater(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
        with TestClient(app) as client:
            for name in ("admin", "leader"):
                login = client.post("/api/staff/login", json={"username": name, "password": "strong-" + name})
                self.assertEqual(login.status_code, 200)
                self.assertIn("ticket.phone_confirm", login.json()["permissions"])
            self.assertNotIn("admin", login.json()["roles"])
            self.assertIn("ticket.self_confirm", login.json()["permissions"])

    def legacy(self):
        os.environ.update(OPS_TEST_MODE="1", OPS_SEED_TEST_DATA="1", OPS_PRODUCTION_CLEANUP="1")
        db.init_db()
        test_seed.maybe_seed_test_data()
        production.cleanup_if_requested()
        os.environ.update(OPS_TEST_MODE="0", OPS_SEED_TEST_DATA="0")
        db.init_db()

    def test_cleanup(self):
        self.legacy()
        with closing(db.connect()) as conn:
            ticket = conn.execute("SELECT ticket_id FROM ticket_materials LIMIT 1").fetchone()[0]
            conn.execute("UPDATE tickets SET asset_id=1 WHERE id=?", (ticket,))
            conn.execute("INSERT INTO duty_weeks(week_start,staff_ids,created_by,created_at) VALUES(?,?,?,?)",
                         ("2026-01-01", "[1,2]", 2, db.now()))
            conn.execute("INSERT INTO transfers(ticket_id,from_staff_id,to_staff_id,created_at) VALUES(?,?,?,?)",
                         (ticket, 2, 3, db.now()))
            conn.commit()
            before = ticket_detail(conn, ticket)
            report = summary("month", before["created_at"][:10], conn, {})
            production.cleanup_if_requested()
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0], 24)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0], 8)
            self.assertEqual(conn.execute("SELECT staff_ids FROM duty_weeks").fetchone()[0], "[1]")
            self.assertEqual({r[0] for r in conn.execute("SELECT username FROM staff")}, {"admin", "leader"})
            for table in ("assets", "materials", "stock_logs", "ticket_materials"):
                self.assertEqual(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
            after = ticket_detail(conn, ticket)
            archived = summary("month", before["created_at"][:10], conn, {})
            self.assertEqual(report["engineers"], archived["engineers"])
            self.assertEqual(report["materials"], archived["materials"])
            for field in ("code", "status", "assignee_name", "dispatcher_name", "solve_note", "created_at"):
                self.assertEqual(before[field], after[field])
            self.assertEqual(before["asset"]["code"], after["asset"]["code"])
            self.assertNotIn("mgmt_password", after["asset"])
            row = conn.execute(f"SELECT {PUBLIC_FIELDS} FROM tickets WHERE id=?", (ticket,)).fetchone()
            for detail in (after, public_ticket(conn, row, False)):
                self.assertEqual(before["materials"][0]["material_name"], detail["materials"][0]["material_name"])
            conn.execute("INSERT INTO materials(code,name,created_at,updated_at) VALUES('NEW','新物资',?,?)",
                         (db.now(), db.now()))
            conn.commit()
            db.init_db()
            production.cleanup_if_requested()
            self.assertEqual(conn.execute("SELECT name FROM materials").fetchone()[0], "新物资")

    def test_cleanup_rollback_and_existing_lead(self):
        self.legacy()
        with closing(db.connect()) as conn:
            conn.execute("UPDATE staff SET custom_role_ids='1' WHERE username='lisi'")
            conn.commit()
            with patch("app.production._clean_duty", side_effect=RuntimeError("stop")):
                with self.assertRaises(RuntimeError):
                    production.cleanup_if_requested()
            self.assertFalse(db.setting_exists(conn, production.CLEANUP_KEY))
            self.assertEqual(conn.execute("SELECT count(*) FROM ticket_materials").fetchone()[0], 3)
            self.assertEqual(conn.execute("SELECT count(*) FROM archived_ticket_materials").fetchone()[0], 0)
            production.cleanup_if_requested()
            self.assertEqual({r[0] for r in conn.execute("SELECT username FROM staff")}, {"admin", "lisi"})

    def test_environment_priority(self):
        Path(os.environ["OPS_DB_CONFIG"]).write_text(json.dumps({"engine": "sqlite", "path": "old.db"}))
        self.assertEqual(db.load_db_config()["source"], "file")
        os.environ.update(OPS_DB_TYPE="mariadb", OPS_DB_HOST="db", OPS_DB_NAME="ops", OPS_DB_PASSWORD="private")
        self.assertEqual(db.load_db_config()["port"], 3306)
        self.assertNotIn("password", db.public_db_config(db.load_db_config()))
        os.environ["DATABASE_URL"] = "postgresql://app:p%40ss@postgres.example/ops"
        self.assertEqual(db.load_db_config()["password"], "p@ss")
        os.environ["OPS_DB_URL"] = "sqlite:////tmp/ops-override.db"
        self.assertEqual(db.load_db_config()["path"], "/tmp/ops-override.db")
        self.assertTrue(db.db_env_managed())
