import io
import os
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import db, mailer, media
from app.main import app
from app.routers import staff_auth


class OptimizationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_dir = Path(tmp.name)
        env = patch.dict(
            os.environ,
            clear=True,
            OPS_DB=str(self.tmp_dir / "test.db"),
            OPS_DB_CONFIG=str(self.tmp_dir / "config.json"),
            OPS_TEST_MODE="1",
        )
        env.start()
        self.addCleanup(env.stop)
        staff_auth._LOGIN_FAILS.clear()
        db.init_db()
        self.conn = db.connect()
        self.addCleanup(self.conn.close)
        self.browser = self.client()
        self.qr = self.conn.execute("SELECT qr_code FROM rooms LIMIT 1").fetchone()[0]

    def client(self, username=None):
        client = TestClient(app)
        self.addCleanup(client.close)
        if username:
            res = client.post("/api/staff/login", json={"username": username})
            self.assertEqual(res.status_code, 200, res.text)
        return client

    def create_qr_ticket(self, fault_type="电脑/终端故障", photos=None):
        payload = {
            "qr": self.qr,
            "device": "台式电脑",
            "fault_type": fault_type,
            "contact_name": "报障测试",
            "contact_phone": "13900001234",
            "photos": photos or [],
        }
        res = self.browser.post("/api/public/tickets", json=payload)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_material_category_update_and_adjust_and_pagination(self):
        admin = self.client("admin")
        cats = admin.get("/api/staff/categories").json()["items"]
        self.assertGreaterEqual(len(cats), 2)
        c1, c2 = cats[0], cats[1]

        res = admin.post(
            "/api/staff/materials",
            json={
                "name": "分类变更物资",
                "category_id": c1["id"],
                "spec": "测试规格",
                "unit": "个",
                "stock": 10,
                "warn_stock": 5,
                "unit_price": 12.5,
                "remark": "初始备注",
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        mat_id = res.json()["id"]

        # 编辑修改分类，验证 category 与 category_id 同步更新
        upd = admin.put(f"/api/staff/materials/{mat_id}", json={"category_id": c2["id"], "remark": "新备注"})
        self.assertEqual(upd.status_code, 200, upd.text)
        found = admin.get("/api/staff/materials", params={"category": c2["name"], "keyword": "分类变更物资"}).json()
        self.assertEqual(found["total"], 1)
        self.assertEqual(found["items"][0]["category"], c2["name"])
        self.assertEqual(found["items"][0]["category_id"], c2["id"])
        self.assertEqual(found["items"][0]["remark"], "新备注")

        # 盘点调整到低于预警库存
        adj = admin.post(f"/api/staff/materials/{mat_id}/adjust", json={"target_stock": 2, "note": "月度盘点"})
        self.assertEqual(adj.status_code, 200, adj.text)
        self.assertEqual(adj.json()["stock"], 2.0)
        self.assertEqual(adj.json()["diff"], -8.0)

        low_list = admin.get("/api/staff/materials", params={"low_only": 1, "page": 1, "page_size": 1}).json()
        self.assertGreaterEqual(low_list["low_count"], 1)
        self.assertEqual(low_list["page_size"], 1)
        self.assertEqual(len(low_list["items"]), 1)

        logs = admin.get("/api/staff/stock-logs", params={"material_id": mat_id, "kind": "adjust"}).json()["items"]
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["qty"], -8.0)
        self.assertEqual(logs[0]["after_stock"], 2.0)

        # 超量出库被原子拦截
        bad_out = admin.post(f"/api/staff/materials/{mat_id}/outbound", json={"qty": 5, "note": "超扣"})
        self.assertEqual(bad_out.status_code, 400)
        cur_stock = self.conn.execute("SELECT stock FROM materials WHERE id=?", (mat_id,)).fetchone()[0]
        self.assertEqual(cur_stock, 2.0)

    def test_finish_optimistic_lock_and_close_refund_and_reject(self):
        admin = self.client("admin")
        eng = self.client("zhangsan")
        mat = self.conn.execute("SELECT * FROM materials WHERE active=1 AND stock >= 5 LIMIT 1").fetchone()
        initial_stock = float(mat["stock"])
        t = self.create_qr_ticket()
        tid = t["id"]

        zhang_id = self.conn.execute("SELECT id FROM staff WHERE username='zhangsan'").fetchone()[0]
        self.assertEqual(admin.post(f"/api/staff/tickets/{tid}/accept", json={"assignee_id": zhang_id}).status_code, 200)
        self.assertEqual(eng.post(f"/api/staff/tickets/{tid}/start").status_code, 200)

        # 第一次提交处理结果并扣库存
        fin_payload = {
            "solve_note": "已更换配件",
            "materials": [{"material_id": mat["id"], "qty": 2}],
            "extra_materials": [{"name": "临时螺丝", "spec": "M3", "unit": "颗", "qty": 4}],
        }
        self.assertEqual(eng.post(f"/api/staff/tickets/{tid}/finish", json=fin_payload).status_code, 200)
        self.assertEqual(
            self.conn.execute("SELECT stock FROM materials WHERE id=?", (mat["id"],)).fetchone()[0],
            initial_stock - 2,
        )

        # 重复提交（串行）返回 400 且不双倍扣库
        dup = eng.post(f"/api/staff/tickets/{tid}/finish", json=fin_payload)
        self.assertEqual(dup.status_code, 400)
        self.assertEqual(
            self.conn.execute("SELECT stock FROM materials WHERE id=?", (mat["id"],)).fetchone()[0],
            initial_stock - 2,
        )

        # 模拟并发竞争：在校验通过后、原子更新前工单状态被抢先切换，应返回 409 且不扣库
        t2 = self.create_qr_ticket()
        tid2 = t2["id"]
        self.assertEqual(admin.post(f"/api/staff/tickets/{tid2}/accept", json={"assignee_id": zhang_id}).status_code, 200)
        self.assertEqual(eng.post(f"/api/staff/tickets/{tid2}/start").status_code, 200)

        def race_finish():
            self.conn.execute("UPDATE tickets SET status='pending_confirm' WHERE id=?", (tid2,))
            self.conn.commit()
            return db.now()

        with patch("app.routers.staff_tickets.now", side_effect=race_finish):
            raced = eng.post(f"/api/staff/tickets/{tid2}/finish", json=fin_payload)
        self.assertEqual(raced.status_code, 409)
        self.assertEqual(
            self.conn.execute("SELECT stock FROM materials WHERE id=?", (mat["id"],)).fetchone()[0],
            initial_stock - 2,
        )

        # 报障人退回重修
        rej = self.browser.post(f"/api/public/ticket/{t['code']}/reject", json={"reason": "重启后复现"})
        self.assertEqual(rej.status_code, 200, rej.text)
        self.assertEqual(rej.json()["status"], "processing")

        # 重修再次提交（不重复传库内物资，新增一条库外物资应合并保留）
        re_fin = eng.post(
            f"/api/staff/tickets/{tid}/finish",
            json={
                "solve_note": "重新加固并测试稳定",
                "materials": [],
                "extra_materials": [{"name": "扎带", "unit": "根", "qty": 2}],
            },
        )
        self.assertEqual(re_fin.status_code, 200, re_fin.text)
        detail = admin.get(f"/api/staff/tickets/{tid}").json()
        self.assertEqual(len(detail["extra_materials"]), 2)

        # 员工端也可退回重修
        srej = admin.post(f"/api/staff/tickets/{tid}/reject", json={"reason": "再检查一次"})
        self.assertEqual(srej.status_code, 200, srej.text)
        self.assertEqual(srej.json()["status"], "processing")

        # 再次提交后关闭 pending_confirm 工单，验证退库并保留原 solve_note
        self.assertEqual(
            eng.post(f"/api/staff/tickets/{tid}/finish", json={"solve_note": "最终说明", "materials": []}).status_code,
            200,
        )
        closed = admin.post(f"/api/staff/tickets/{tid}/close", json={"reason": "报障人取消"})
        self.assertEqual(closed.status_code, 200, closed.text)
        self.assertEqual(len(closed.json()["refunded"]), 1)
        self.assertEqual(
            self.conn.execute("SELECT stock FROM materials WHERE id=?", (mat["id"],)).fetchone()[0],
            initial_stock,
        )
        row = self.conn.execute("SELECT solve_note, status FROM tickets WHERE id=?", (tid,)).fetchone()
        self.assertEqual(row["status"], "cancelled")
        self.assertIn("最终说明", row["solve_note"])
        self.assertIn("报障人取消", row["solve_note"])
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM ticket_materials WHERE ticket_id=?", (tid,)).fetchone()[0],
            0,
        )

    def test_dispatcher_edit_engineer_without_403(self):
        dispatcher = self.client("dispatcher")
        lisi_id = self.conn.execute("SELECT id FROM staff WHERE username='lisi'").fetchone()[0]
        # 携带未变更的 role_ids=[] 不应报 403
        res = dispatcher.put(
            f"/api/staff/users/{lisi_id}",
            json={"name": "李工改名", "phone": "13811112222", "email": "li@example.com", "role_ids": []},
        )
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(
            self.conn.execute("SELECT name FROM staff WHERE id=?", (lisi_id,)).fetchone()[0],
            "李工改名",
        )
        # 试图变更自定义角色必须 403
        lead_id = self.conn.execute("SELECT id FROM custom_roles WHERE name='运维组长'").fetchone()[0]
        bad = dispatcher.put(f"/api/staff/users/{lisi_id}", json={"name": "李工", "role_ids": [lead_id]})
        self.assertEqual(bad.status_code, 403)

    def test_change_password_and_login_rate_limit(self):
        with patch.dict(os.environ, OPS_TEST_MODE="0"):
            staff_auth._LOGIN_FAILS.clear()
            c1 = TestClient(app)
            self.addCleanup(c1.close)
            c2 = TestClient(app)
            self.addCleanup(c2.close)

            # 正常登录两个会话
            self.assertEqual(c1.post("/api/staff/login", json={"username": "lisi", "password": "eng123"}).status_code, 200)
            self.assertEqual(c2.post("/api/staff/login", json={"username": "lisi", "password": "eng123"}).status_code, 200)

            # 原密码错误
            self.assertEqual(
                c1.post("/api/staff/me/password", json={"old_password": "wrong", "new_password": "newpass123"}).status_code,
                400,
            )
            # 成功修改密码，保留当前会话 c1，踢出 c2
            self.assertEqual(
                c1.post("/api/staff/me/password", json={"old_password": "eng123", "new_password": "newpass123"}).status_code,
                200,
            )
            self.assertEqual(c1.get("/api/staff/me").status_code, 200)
            self.assertEqual(c2.get("/api/staff/me").status_code, 401)

            # 用新密码登录成功
            c3 = TestClient(app)
            self.addCleanup(c3.close)
            self.assertEqual(c3.post("/api/staff/login", json={"username": "lisi", "password": "newpass123"}).status_code, 200)

            # 连续失败 10 次触发 429
            for _ in range(10):
                r = c3.post("/api/staff/login", json={"username": "lisi", "password": "bad"})
                self.assertEqual(r.status_code, 400)
            limited = c3.post("/api/staff/login", json={"username": "lisi", "password": "newpass123"})
            self.assertEqual(limited.status_code, 429)

    def test_print_rooms_rejects_expired_and_inactive_staff(self):
        c = self.client("lisi")
        self.assertEqual(c.get("/print/rooms").status_code, 200)
        # 过期会话
        self.conn.execute("UPDATE sessions SET expires_at='2020-01-01 00:00:00'")
        self.conn.commit()
        self.assertEqual(c.get("/print/rooms").status_code, 401)

        # 停用账号
        c2 = self.client("lisi")
        self.assertEqual(c2.get("/print/rooms").status_code, 200)
        self.conn.execute("UPDATE staff SET active=0 WHERE username='lisi'")
        self.conn.commit()
        self.assertEqual(c2.get("/print/rooms").status_code, 401)

    def test_protected_uploads_and_orphan_cleanup(self):
        uploads_dir = db.DATA_DIR / "uploads"
        with patch.object(media, "UPLOAD_DIR", uploads_dir):
            # 1x1 PNG
            png_b64 = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
            t = self.create_qr_ticket(photos=[png_b64])
            mine = self.browser.get("/api/public/my-tickets").json()["items"]
            signed_url = mine[0]["photos"][0]
            self.assertIn("?sig=", signed_url)
            raw_path = signed_url.split("?", 1)[0]
            rel_file = uploads_dir / raw_path[len("/uploads/"):]
            self.addCleanup(lambda: rel_file.unlink(missing_ok=True))

            # 匿名直链 403，篡改签名 403，合法签名 200，本人 Cookie 200，登录员工 200
            anon = self.client()
            self.assertEqual(anon.get(raw_path).status_code, 403)
            self.assertEqual(anon.get(raw_path + "?sig=9999999999.deadbeef").status_code, 403)
            self.assertEqual(anon.get(signed_url).status_code, 200)
            self.assertEqual(self.browser.get(raw_path).status_code, 200)
            admin = self.client("admin")
            self.assertEqual(admin.get(raw_path).status_code, 200)

            # 孤儿文件清理
            orphan_old = uploads_dir / "202001" / "orphan_old.png"
            orphan_old.parent.mkdir(parents=True, exist_ok=True)
            orphan_old.write_bytes(b"old")
            old_ts = time.time() - 48 * 3600
            os.utime(orphan_old, (old_ts, old_ts))

            orphan_new = uploads_dir / "202001" / "orphan_new.png"
            orphan_new.write_bytes(b"new")
            self.addCleanup(lambda: orphan_new.unlink(missing_ok=True))

            removed = media.cleanup_orphan_uploads(self.conn, min_age_hours=24, upload_dir=uploads_dir)
            self.assertGreaterEqual(removed, 1)
            self.assertFalse(orphan_old.exists())
            self.assertTrue(orphan_new.exists())
            self.assertTrue(rel_file.exists())

    def test_smtp_password_encrypted(self):
        admin = self.client("admin")
        res = admin.put(
            "/api/staff/settings/email",
            json={
                "smtp_host": "smtp.example.com",
                "smtp_port": "587",
                "smtp_secure": "starttls",
                "smtp_user": "bot@example.com",
                "smtp_password": "secret-auth-code",
                "mail_from": "bot@example.com",
                "mail_from_name": "运维",
                "mail_enabled": 1,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        raw = db.get_setting(self.conn, "smtp_password")
        self.assertTrue(raw.startswith("enc:v1:"))
        self.assertNotIn("secret-auth-code", raw)
        cfg = mailer.get_config(self.conn)
        self.assertEqual(cfg["smtp_password"], "secret-auth-code")

    def test_sla_config_and_report_and_exports(self):
        admin = self.client("admin")
        dispatcher = self.client("dispatcher")

        # SLA 阈值配置读写
        res = admin.put(
            "/api/staff/settings",
            json={"sla_pending_minutes": 30, "sla_accept_minutes": 90, "sla_processing_hours": 6.5},
        )
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["sla_pending_minutes"], 30)
        self.assertEqual(res.json()["sla_accept_minutes"], 90)
        self.assertEqual(res.json()["sla_processing_hours"], 6.5)

        t = self.create_qr_ticket(fault_type="网络无法访问")
        old_time = (datetime.now() - timedelta(minutes=20)).strftime("%Y-%m-%d %H:%M:%S")
        self.conn.execute("UPDATE tickets SET created_at=? WHERE id=?", (old_time, t["id"]))
        self.conn.commit()

        # 20 分钟未超过 30 分钟 SLA
        rep = admin.get("/api/staff/reports/summary", params={"period": "week"}).json()
        self.assertEqual(rep["summary"]["sla_pending_minutes"], 30)
        self.assertEqual(rep["summary"]["overdue_pending"], 0)

        # 调整 SLA 为 10 分钟后计入超时
        admin.put("/api/staff/settings", json={"sla_pending_minutes": 10})
        rep2 = admin.get("/api/staff/reports/summary", params={"period": "week"}).json()
        self.assertEqual(rep2["summary"]["overdue_pending"], 1)

        # 工单筛选与导出
        filtered = admin.get(
            "/api/staff/tickets",
            params={"source": "qr", "fault_type": "网络无法访问", "date_from": old_time[:10], "date_to": old_time[:10]},
        ).json()
        self.assertEqual(filtered["total"], 1)

        admin_xlsx = admin.get("/api/staff/tickets/export.xlsx", params={"source": "qr"})
        self.assertEqual(admin_xlsx.status_code, 200)
        admin_cols = list(load_workbook(io.BytesIO(admin_xlsx.content)).active.values)[0]
        self.assertIn("满意度评分", admin_cols)

        disp_xlsx = dispatcher.get("/api/staff/tickets/export.xlsx", params={"source": "qr"})
        self.assertEqual(disp_xlsx.status_code, 200)
        disp_cols = list(load_workbook(io.BytesIO(disp_xlsx.content)).active.values)[0]
        self.assertNotIn("满意度评分", disp_cols)

        rep_xlsx = admin.get("/api/staff/reports/export.xlsx", params={"period": "week"})
        self.assertEqual(rep_xlsx.status_code, 200)
        wb = load_workbook(io.BytesIO(rep_xlsx.content))
        self.assertEqual(wb.sheetnames, ["概览与趋势", "故障与房间", "工程师工作量", "物资领用与成本"])

    def test_backend_read_permissions_enforced(self):
        # 将工程师角色权限缩减为仅 ticket.handle
        db.set_setting(self.conn, "builtin_role_perms:engineer", "ticket.handle")
        self.conn.commit()
        eng = self.client("lisi")
        self.assertEqual(eng.get("/api/staff/materials").status_code, 403)
        self.assertEqual(eng.get("/api/staff/stock-logs").status_code, 403)
        self.assertEqual(eng.get("/api/staff/assets").status_code, 403)
        self.assertEqual(eng.get("/api/staff/assets/meta").status_code, 403)
        self.assertEqual(eng.get("/api/staff/duty").status_code, 403)
        self.assertEqual(eng.get("/api/staff/tickets/board").status_code, 403)
        self.assertEqual(eng.get("/api/staff/tickets/export.xlsx").status_code, 403)

        # 未指派给自己的工单详情返回 403，列表不返回
        t = self.create_qr_ticket()
        self.assertEqual(eng.get(f"/api/staff/tickets/{t['id']}").status_code, 403)
        self.assertEqual(eng.get("/api/staff/tickets").json()["total"], 0)
