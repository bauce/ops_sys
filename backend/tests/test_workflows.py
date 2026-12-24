import base64
import io
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import auto_confirm, db
from app.main import app


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, clear=True, OPS_DB=tmp.name + "/test.db",
                         OPS_DB_CONFIG=tmp.name + "/config.json", OPS_TEST_MODE="1")
        env.start()
        self.addCleanup(env.stop)
        db.init_db()
        self.conn = db.connect()
        self.addCleanup(self.conn.close)
        self.browser = self.client()
        self.qr = self.conn.execute("SELECT qr_code FROM rooms LIMIT 1").fetchone()[0]

    def client(self, username=None):
        client = TestClient(app)
        self.addCleanup(client.close)
        if username:
            response = client.post("/api/staff/login", json={"username": username})
            self.assertEqual(response.status_code, 200, response.text)
        return client

    def ticket(self, source="qr"):
        res = self.browser.post("/api/public/tickets", json={
            "qr": self.qr, "device": "打印机", "fault_type": "卡纸",
            "contact_name": "测试", "contact_phone": "13900000001"})
        self.assertEqual(res.status_code, 200, res.text)
        t = res.json()
        if source != "qr":
            self.conn.execute("UPDATE tickets SET source=?, reporter_id=NULL, status='pending_confirm' WHERE id=?",
                              (source, t["id"]))
            self.conn.commit()
        return t

    def test_rescan(self):
        url = "/api/public/room/" + self.qr
        self.assertEqual(self.browser.get(url).json()["history_count"], 0)
        t = self.ticket()
        self.assertEqual(self.browser.get(url).json()["history_count"], 1)
        self.assertEqual(self.browser.get("/api/public/my-tickets").json()["items"][0]["code"], t["code"])
        self.assertEqual(self.client().get(url).json()["history_count"], 0)

    def test_auto_confirm(self):
        admin = self.client("admin")
        url = "/api/staff/settings"
        self.assertEqual(admin.get(url).json()["auto_confirm_hours"], 72)
        self.assertEqual(self.client("lisi").put(url, json={"auto_confirm_hours": 2}).status_code, 403)
        for bad in (-1, 1.5, True, 8761):
            self.assertEqual(admin.put(url, json={"auto_confirm_hours": bad}).status_code, 400)
        admin.put(url, json={"public_base_url": "https://ops.example"})
        response = admin.put(url, json={"auto_confirm_hours": 0})
        self.assertEqual(response.json()["public_base_url"], "https://ops.example")
        ticket = self.ticket()
        self.ticket("self")
        self.ticket("phone")
        finished = datetime(2026, 12, 20, 10)
        self.conn.execute("UPDATE tickets SET status='pending_confirm', finished_at=?, solve_note='更换网线'",
                          (str(finished),))
        self.conn.commit()
        due = finished + timedelta(hours=2)
        self.assertEqual(auto_confirm.confirm_due(due), 0)
        admin.put(url, json={"auto_confirm_hours": 2})
        self.assertEqual(auto_confirm.confirm_due(due - timedelta(seconds=1)), 0)
        self.assertEqual(auto_confirm.confirm_due(due), 1)
        self.assertEqual(auto_confirm.confirm_due(due), 0)
        row = self.conn.execute("SELECT * FROM tickets WHERE id=?", (ticket["id"],)).fetchone()
        self.assertEqual(row["status"], "confirmed")
        self.assertEqual(row["confirm_at"], str(due))
        self.assertEqual(row["solve_note"], "更换网线\n报障人员未及时确认，已由系统自动确认完成")
        self.assertIsNone(row["rating"])
        self.assertFalse(row["signature"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM ticket_logs WHERE actor='系统'").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM tickets WHERE status='pending_confirm'").fetchone()[0], 2)

    def test_auto_confirm_during_manual_confirmation(self):
        ticket = self.ticket()
        self.conn.execute("UPDATE tickets SET status='pending_confirm', finished_at='2020-01-01 00:00:00'")
        self.conn.commit()

        def finish_first():
            self.assertEqual(auto_confirm.confirm_due(), 1)
            return db.now()

        with patch("app.routers.public.now", side_effect=finish_first):
            result = self.browser.post("/api/public/ticket/" + ticket["code"] + "/confirm",
                                       json={"signature": "data:image/png;base64,AAAA", "rating": 5})
        self.assertEqual(result.status_code, 409)
        self.assertIsNone(self.conn.execute("SELECT rating FROM tickets").fetchone()[0])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM ticket_logs").fetchone()[0], 2)

    def test_qr_confirmation(self):
        t = self.ticket()
        self.conn.execute("UPDATE tickets SET status='pending_confirm' WHERE id=?", (t["id"],))
        self.conn.commit()
        url = "/api/public/ticket/" + t["code"]
        self.assertTrue(self.browser.get(url).json()["can_confirm"])
        admin = self.client("admin")
        staff_url = "/api/staff/tickets/" + str(t["id"])
        self.assertEqual(admin.post(staff_url + "/confirm", json={}).status_code, 403)
        payload = {"signature": "data:image/png;base64,AAAA", "comment": "个人评价"}
        self.assertEqual(self.browser.post(url + "/confirm", json=payload).status_code, 200)
        self.assertEqual(self.browser.get(url).json()["signature"], payload["signature"])
        self.assertNotIn("signature", self.client().get(url, params={"phone": "13900000001"}).json())
        self.assertIn("signature", admin.get(staff_url).json())

    def test_upgrade(self):
        self.conn.execute("UPDATE custom_roles SET permissions='ticket.view,material.manage'")
        db.delete_setting(self.conn, "migration:lead_confirmation_v1")
        self.conn.commit()
        db.init_db()
        permissions = self.conn.execute("SELECT permissions FROM custom_roles WHERE name='运维组长'").fetchone()[0]
        self.assertEqual(set(permissions.split(",")), {
            "ticket.view", "material.manage", "ticket.phone_confirm", "ticket.self_confirm", "ticket.confirm_result"})

    def test_permissions(self):
        lead = self.conn.execute("SELECT * FROM custom_roles WHERE name='运维组长'").fetchone()
        self.assertTrue({"ticket.self_confirm", "ticket.phone_confirm", "ticket.confirm_result"}
                        <= set(lead["permissions"].split(",")))
        self.conn.execute("UPDATE staff SET custom_role_ids=? WHERE username='zhangsan'", (str(lead["id"]),))
        self.conn.commit()
        leader, dispatcher = self.client("zhangsan"), self.client("dispatcher")
        phone, own = self.ticket("phone"), self.ticket("self")
        base = "/api/staff/tickets"
        phone_url = base + "/" + str(phone["id"])
        own_url = base + "/" + str(own["id"])
        payload = {"rating": 4, "comment": "私密评价"}
        for url in (phone_url, own_url):
            self.assertEqual(dispatcher.post(url + "/confirm", json=payload).status_code, 403)
        public_url = "/api/public/ticket/" + phone["code"]
        params = {"phone": "13900000001"}
        self.assertEqual(self.browser.post(public_url + "/confirm", params=params, json=payload).status_code, 403)
        self.assertEqual(leader.post(phone_url + "/confirm", json=payload).status_code, 200)
        self.assertEqual(leader.get(phone_url).json()["confirm_comment"], payload["comment"])
        for res in (dispatcher.get(phone_url), self.browser.get(public_url, params=params)):
            self.assertEqual(res.status_code, 200)
            self.assertNotIn("rating", res.json())
            self.assertNotIn("signature", res.json())
            self.assertNotIn(payload["comment"], res.text)
        notices = dispatcher.get(base + "/notifications").json()["items"]
        self.assertEqual(notices[0]["status"], "confirmed")
        self.assertNotIn("note", notices[0])
        self.assertIsNone(dispatcher.get(base + "/stats/overview").json()["avg_rating"])
        self.conn.execute("UPDATE custom_roles SET permissions='ticket.view,ticket.phone_confirm'")
        self.conn.commit()
        db.init_db()
        self.assertEqual(leader.post(own_url + "/confirm", json=payload).status_code, 403)
        self.conn.execute("UPDATE custom_roles SET permissions='ticket.view,ticket.self_confirm'")
        self.conn.commit()
        self.assertEqual(leader.post(own_url + "/confirm", json=payload).status_code, 200)
        self.assertNotIn("rating", leader.get(own_url).json())

    def test_ledgers(self):
        admin, engineer = self.client("admin"), self.client("lisi")
        assets, materials = "/api/staff/assets", "/api/staff/materials"
        for base in (assets, materials):
            self.assertEqual(engineer.get(base + "/export.xlsx").status_code, 403)
        book = load_workbook(io.BytesIO(admin.get(assets + "/template.xlsx").content))
        book.active.append(["TEST-999", "导入测试", "其他", "=1+2"])
        book.active["D3"].data_type = "s"
        buf = io.BytesIO()
        book.save(buf)
        res = admin.post(assets + "/import", json={"filename": "assets.xlsx",
                         "content_base64": base64.b64encode(buf.getvalue()).decode()})
        self.assertEqual(res.json()["created"], 1, res.text)
        header = admin.get(materials + "/template.csv").text.splitlines()[0]
        cat = self.conn.execute("SELECT name FROM material_categories LIMIT 1").fetchone()[0]
        res = admin.post(materials + "/import", json={"content": header + f"\n导入测试,{cat},规格,件,8,1,A,2,备注"})
        self.assertEqual(res.json()["created"], 1, res.text)
        book = load_workbook(io.BytesIO(admin.get(materials + "/template.xlsx").content))
        book.active.append(["测试用量", cat, "", "次", 12, 1, "", 3, "", "用量"])
        buf = io.BytesIO()
        book.save(buf)
        res = admin.post(materials + "/import", json={"filename": "materials.xlsx",
                         "content": base64.b64encode(buf.getvalue()).decode()})
        self.assertEqual(res.json()["created"], 1, res.text)
        self.assertEqual(self.conn.execute("SELECT measure_mode FROM materials WHERE name='测试用量'").fetchone()[0], "usage")
        for base in (assets, materials):
            res = admin.get(base + "/export.xlsx", params={"keyword": "导入测试"})
            self.assertEqual(res.status_code, 200)
            sheet = load_workbook(io.BytesIO(res.content)).active
            self.assertEqual(sheet.max_row, 2)
            self.assertNotIn("管理密码", list(sheet.values)[0])
            if base == assets:
                self.assertEqual(sheet["D2"].data_type, "s")
