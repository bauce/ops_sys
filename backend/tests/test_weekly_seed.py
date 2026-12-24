import os
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from unittest.mock import patch

from app import db, test_seed


class WeeklySeedTest(unittest.TestCase):
    def test_redeploy(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            os.environ, clear=True, OPS_DB=folder + "/ops.db", OPS_DB_CONFIG=folder + "/config.json"
        ):
            os.environ["OPS_TEST_MODE"] = "1"
            db.init_db()
            with closing(db.connect()) as conn:
                for mode, seed in (("0", "0"), ("1", "0"), ("0", "1")):
                    os.environ.update(OPS_TEST_MODE=mode, OPS_SEED_TEST_DATA=seed)
                    test_seed.maybe_seed_test_data()
                    self.assertEqual(conn.execute("SELECT count(*) FROM tickets").fetchone()[0], 0)
                os.environ.update(OPS_TEST_MODE="1", OPS_SEED_TEST_DATA="1")
                test_seed.maybe_seed_test_data()

                def snapshot():
                    return {table: conn.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
                            for table in ("rooms", "materials", "assets")}

                original = snapshot()
                conn.execute("UPDATE tickets SET code='WO-manual' WHERE code LIKE 'WOT%001'")
                conn.commit()
                manual = conn.execute("SELECT * FROM tickets WHERE code='WO-manual'").fetchone()
                for current in (datetime(2030, 1, 1), datetime(2030, 1, 14, 16, 30)):
                    with patch.object(test_seed, "datetime", wraps=datetime) as clock:
                        clock.now.return_value = current
                        db.init_db()
                        test_seed.maybe_seed_test_data()
                    self.assertEqual(snapshot(), original)
                    self.assertEqual(conn.execute("SELECT * FROM tickets WHERE code='WO-manual'").fetchone(), manual)
                    tickets = conn.execute("SELECT * FROM tickets WHERE code LIKE 'WOT%'").fetchall()
                    self.assertEqual(len(tickets), 24)
                    self.assertEqual(len({row["created_at"][:10] for row in tickets}), 7)
                    for row in tickets:
                        self.assertEqual(row["code"][3:11], row["created_at"][:10].replace("-", ""))
                        times = [row[k] for k in ("created_at", "accepted_at", "started_at",
                                                  "finished_at", "confirm_at", "updated_at") if row[k]]
                        self.assertEqual(times, sorted(times))
                        for table in ("ticket_logs", "ticket_materials", "stock_logs"):
                            times.extend(r[0] for r in conn.execute(
                                f"SELECT created_at FROM {table} WHERE ticket_id=?", (row["id"],)))
                        self.assertGreaterEqual(datetime.fromisoformat(min(times)), current - timedelta(days=7))
                        self.assertLessEqual(datetime.fromisoformat(max(times)), current)
