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

    def test_delete_material_asset_and_user(self):
        admin = self.client("admin")
        dispatcher = self.client("dispatcher")
        engineer = self.client("lisi")

        # 1. 物资删除与分类联动
        cat_res = admin.post("/api/staff/categories", json={"name": "测试分类", "prefix": "CS"})
        self.assertEqual(cat_res.status_code, 200, cat_res.text)
        cat_id = cat_res.json()["id"]
        mat_res = admin.post("/api/staff/materials", json={
            "name": "待删物资", "category_id": cat_id, "spec": "1个", "unit": "个", "stock": 5, "warn_stock": 1,
        })
        self.assertEqual(mat_res.status_code, 200, mat_res.text)
        mat_id = mat_res.json()["id"]
        self.assertEqual(engineer.delete(f"/api/staff/materials/{mat_id}").status_code, 403)
        self.assertEqual(admin.delete(f"/api/staff/materials/{mat_id}").status_code, 200)
        self.assertEqual(admin.delete(f"/api/staff/materials/{mat_id}").status_code, 404)
        self.assertFalse(any(m["id"] == mat_id for m in admin.get("/api/staff/materials").json()["items"]))
        self.assertEqual(admin.delete(f"/api/staff/categories/{cat_id}").status_code, 200)

        # 2. 设备删除
        asset_res = admin.post("/api/staff/assets", json={"name": "待删设备", "category": "其他"})
        self.assertEqual(asset_res.status_code, 200, asset_res.text)
        asset_id = asset_res.json()["id"]
        self.assertEqual(engineer.delete(f"/api/staff/assets/{asset_id}").status_code, 403)
        self.assertEqual(admin.delete(f"/api/staff/assets/{asset_id}").status_code, 200)
        self.assertEqual(admin.delete(f"/api/staff/assets/{asset_id}").status_code, 404)
        self.assertFalse(any(a["id"] == asset_id for a in admin.get("/api/staff/assets").json()["items"]))

        # 3. 运维账号删除（权限校验 + 外键归档保护）
        admin_id = self.conn.execute("SELECT id FROM staff WHERE username='admin'").fetchone()[0]
        disp_id = self.conn.execute("SELECT id FROM staff WHERE username='dispatcher'").fetchone()[0]
        zhang_id = self.conn.execute("SELECT id FROM staff WHERE username='zhangsan'").fetchone()[0]
        lisi_id = self.conn.execute("SELECT id FROM staff WHERE username='lisi'").fetchone()[0]
        lead_id = self.conn.execute("SELECT id FROM custom_roles WHERE name='运维组长'").fetchone()[0]

        # 不能删自己和默认 admin
        self.assertEqual(admin.delete(f"/api/staff/users/{admin_id}").status_code, 400)
        self.assertEqual(dispatcher.delete(f"/api/staff/users/{admin_id}").status_code, 403)
        self.assertEqual(dispatcher.delete(f"/api/staff/users/{disp_id}").status_code, 403)

        # 非管理员不能删除带有自定义角色的工程师
        self.conn.execute("UPDATE staff SET custom_role_ids=? WHERE id=?", (str(lead_id), zhang_id))
        self.conn.commit()
        self.assertEqual(dispatcher.delete(f"/api/staff/users/{zhang_id}").status_code, 403)

        # 为 lisi 创建工单、转派和值班关联后由管理员删除，验证归档且无外键冲突
        t = self.ticket()
        self.conn.execute(
            "UPDATE tickets SET status='processing', dispatcher_id=?, assignee_id=? WHERE id=?",
            (lisi_id, lisi_id, t["id"]),
        )
        self.conn.execute(
            "INSERT INTO transfers(ticket_id, from_staff_id, to_staff_id, note, created_at) VALUES(?,?,?,?,?)",
            (t["id"], lisi_id, zhang_id, "交接测试", db.now()),
        )
        self.conn.execute(
            "INSERT INTO duty_weeks(week_start, staff_ids, created_by, created_at) VALUES(?,?,?,?)",
            ("2026-12-21", f"[{zhang_id}, {lisi_id}]", lisi_id, db.now()),
        )
        self.conn.commit()

        res = admin.delete(f"/api/staff/users/{lisi_id}")
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(self.conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertIsNone(self.conn.execute("SELECT 1 FROM staff WHERE id=?", (lisi_id,)).fetchone())
        detail = admin.get(f"/api/staff/tickets/{t['id']}").json()
        self.assertEqual(detail["assignee_name"], "李工")
        self.assertEqual(detail["dispatcher_name"], "李工")
        self.assertTrue(any(log["action"] == "历史转派" for log in detail["logs"]))
        self.assertEqual(
            self.conn.execute("SELECT staff_ids FROM duty_weeks WHERE week_start='2026-12-21'").fetchone()[0],
            f"[{zhang_id}]",
        )
