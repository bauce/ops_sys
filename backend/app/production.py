"""正式环境的首次建库与显式、单次旧库清理。"""
import json
import os
import secrets
from contextlib import closing

from .db import connect, hash_password, init_setting, now, setting_exists
from .test_mode import is_test_mode

CLEANUP_KEY = "migration:production_cleanup_v1"


def _create_account(conn, username, name, role, password, custom_role=""):
    salt = os.urandom(16).hex()
    return conn.execute(
        "INSERT INTO staff(username,name,role,roles,custom_role_ids,phone,email,pwd_hash,pwd_salt,active,created_at)"
        " VALUES(?,?,?,?,?,'','',?,?,1,?)",
        (username, name, role, role, custom_role, hash_password(password, salt), salt, now()),
    ).lastrowid


def _leader_id(conn):
    role = conn.execute("SELECT id FROM custom_roles WHERE name='运维组长' AND active=1").fetchone()
    if not role:
        raise RuntimeError("未找到启用的运维组长角色，已停止初始化")
    role_id = str(role["id"])
    staff = conn.execute("SELECT * FROM staff ORDER BY id").fetchall()
    leaders = [r for r in staff if r["active"] and "admin" not in (r["roles"] or r["role"]).split(",")
               and role_id in (r["custom_role_ids"] or "").split(",")]
    if len(leaders) > 1:
        raise RuntimeError("有多个运维组长，请先明确唯一保留的组长账号")
    if leaders:
        return leaders[0]["id"]
    if any(r["username"] == "leader" for r in staff):
        raise RuntimeError("账号 leader 已存在，请先确认其身份并授予运维组长角色")
    # 使用工程师基础角色以便组长也能接单，管理与验收权限来自自定义角色。
    return _create_account(conn, "leader", "运维组长", "engineer",
                           os.getenv("OPS_LEADER_PASSWORD") or secrets.token_urlsafe(32), role_id)


def initialize_accounts(conn):
    if conn.execute("SELECT 1 FROM staff LIMIT 1").fetchone():
        return
    _create_account(conn, "admin", "系统管理员", "admin", os.getenv("OPS_ADMIN_PASSWORD") or "admin123")
    _leader_id(conn)


def _archive_tickets(conn, keep):
    # 保存工单展示所需字段，不复制设备口令、管理地址和账号。
    rows = conn.execute(
        """SELECT t.id, t.asset_id, t.assignee_id, t.dispatcher_id,
                  a.name AS assignee, d.name AS dispatcher, x.code, x.name, x.category,
                  x.brand_model, x.location, x.rack_position, x.status
           FROM tickets t LEFT JOIN staff a ON a.id=t.assignee_id
           LEFT JOIN staff d ON d.id=t.dispatcher_id LEFT JOIN assets x ON x.id=t.asset_id
           WHERE t.asset_id IS NOT NULL OR t.assignee_id NOT IN (?,?) OR t.dispatcher_id NOT IN (?,?)""",
        keep + keep,
    ).fetchall()
    for row in rows:
        asset = None
        if row["asset_id"] is not None:
            asset = json.dumps({k: row[k] for k in ("code", "name", "category", "brand_model",
                                                    "location", "rack_position", "status")}, ensure_ascii=False)
        conn.execute(
            """UPDATE tickets SET asset_id=NULL, archived_asset=?, assignee_id=?, dispatcher_id=?,
               archived_assignee=?, archived_dispatcher=?, archived_assignee_id=? WHERE id=?""",
            (asset, row["assignee_id"] if row["assignee_id"] in keep else None,
             row["dispatcher_id"] if row["dispatcher_id"] in keep else None,
             row["assignee"], row["dispatcher"], row["assignee_id"], row["id"]),
        )
    conn.execute(
        "INSERT INTO archived_ticket_materials(ticket_id,material_name,spec,unit,qty,unit_price,created_at) "
        "SELECT tm.ticket_id,tm.material_name,tm.spec,tm.unit,tm.qty,COALESCE(m.unit_price,0),tm.created_at "
        "FROM ticket_materials tm LEFT JOIN materials m ON m.id=tm.material_id"
    )
    conn.execute("DELETE FROM ticket_materials")
    transfers = conn.execute(
        """SELECT tr.*, f.name AS sender, d.name AS recipient FROM transfers tr
           JOIN staff f ON f.id=tr.from_staff_id JOIN staff d ON d.id=tr.to_staff_id
           WHERE tr.from_staff_id NOT IN (?,?) OR tr.to_staff_id NOT IN (?,?)""", keep + keep,
    ).fetchall()
    for tr in transfers:
        note = f"{tr['recipient']} · {tr['status']} · {tr['note'] or ''} · {tr['resolved_at'] or ''}"
        conn.execute(
            "INSERT INTO ticket_logs(ticket_id, actor, action, note, created_at) VALUES(?,?,?,?,?)",
            (tr["ticket_id"], tr["sender"], "历史转派", note, tr["created_at"]),
        )
    conn.execute("DELETE FROM transfers WHERE from_staff_id NOT IN (?,?) OR to_staff_id NOT IN (?,?)", keep + keep)


def _clean_duty(conn, keep):
    for table in ("duty_weeks", "duty_adjustments"):
        conn.execute(f"UPDATE {table} SET created_by=NULL WHERE created_by NOT IN (?,?)", keep)
        for row in conn.execute(f"SELECT id, staff_ids FROM {table}").fetchall():
            ids = [int(i) for i in json.loads(row["staff_ids"] or "[]") if int(i) in keep]
            conn.execute(f"UPDATE {table} SET staff_ids=? WHERE id=?", (json.dumps(ids), row["id"]))


def cleanup_if_requested():
    if is_test_mode() or os.getenv("OPS_PRODUCTION_CLEANUP", "").strip() != "1":
        return
    with closing(connect()) as conn:
        if setting_exists(conn, CLEANUP_KEY):
            return
        try:
            admins = [r for r in conn.execute("SELECT * FROM staff WHERE active=1")
                      if "admin" in (r["roles"] or r["role"]).split(",")]
            admin = next((r for r in admins if r["username"] == "admin"), None)
            if not admin and len(admins) != 1:
                raise RuntimeError("无法唯一确定保留的管理员，已停止正式库清理")
            keep = ((admin or admins[0])["id"], _leader_id(conn))
            _archive_tickets(conn, keep)
            _clean_duty(conn, keep)
            conn.execute("DELETE FROM stock_logs")
            conn.execute("DELETE FROM materials")
            conn.execute("DELETE FROM assets")
            conn.execute("DELETE FROM sessions WHERE staff_id NOT IN (?,?)", keep)
            conn.execute("DELETE FROM staff WHERE id NOT IN (?,?)", keep)
            init_setting(conn, CLEANUP_KEY, now())
            conn.commit()
            print("[production] 正式库一次性清理完成，已保留工单、房间、管理员和运维组长")
        except Exception:
            conn.rollback()
            raise
