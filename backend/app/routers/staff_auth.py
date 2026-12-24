"""运维人员登录、账号管理与系统设置（含邮件配置）。"""
import json
import math
import os
import sqlite3
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from .. import auto_confirm, mailer
from ..crypto import encrypt
from ..db import (
    available_drivers,
    db_env_managed,
    get_db,
    get_setting,
    init_db,
    load_db_config,
    normalize_db_config,
    now,
    public_db_config,
    reset_db_config,
    save_db_config,
    set_setting,
    test_connection,
)
from ..schemas import ChangePasswordIn, EmailConfigIn, EmailTestIn, LoginIn, StaffIn
from ..test_mode import is_test_mode
from ..permissions import (
    ALL_PERMISSIONS,
    BUILTIN_PERMISSIONS,
    EDITABLE_BUILTIN_ROLES,
    PERMISSION_CATALOG,
    PERMISSION_NAMES,
    custom_roles_for,
    get_builtin_permissions,
    has_custom_builtin_permissions,
    parse_ids,
    reset_builtin_permissions,
    save_builtin_permissions,
    split_perms,
)
from ..security import (
    COOKIE_STAFF,
    apply_duty_role,
    ROLE_NAMES,
    create_session,
    current_staff,
    has_perm,
    has_role,
    hash_password,
    parse_roles,
    require_permissions,
    require_roles,
    sha256,
    verify_password,
)

router = APIRouter(prefix="/api/staff", tags=["staff"])

MANAGER_ROLES = ("admin", "dispatcher")

# 简单的登录失败限流：10 分钟内同一 IP 或 (IP, username) 最多失败 10 次
_LOGIN_FAILS: dict = {}
_LOGIN_WINDOW = 600
_LOGIN_MAX_FAILS = 10


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",", 1)[0].strip()
    return request.client.host if request.client else "unknown"


def _prune_fails(key: str, now_ts: float) -> list:
    hits = [t for t in _LOGIN_FAILS.get(key, []) if now_ts - t < _LOGIN_WINDOW]
    if hits:
        _LOGIN_FAILS[key] = hits
    else:
        _LOGIN_FAILS.pop(key, None)
    return hits


def _is_login_limited(ip: str, username: str) -> bool:
    now_ts = time.time()
    return (
        len(_prune_fails(f"ip:{ip}", now_ts)) >= _LOGIN_MAX_FAILS
        or len(_prune_fails(f"user:{ip}:{username}", now_ts)) >= _LOGIN_MAX_FAILS
    )


def _record_login_fail(ip: str, username: str) -> None:
    now_ts = time.time()
    for key in (f"ip:{ip}", f"user:{ip}:{username}"):
        hits = _prune_fails(key, now_ts)
        hits.append(now_ts)
        _LOGIN_FAILS[key] = hits


def _clear_login_fail(ip: str, username: str) -> None:
    _LOGIN_FAILS.pop(f"user:{ip}:{username}", None)


@router.post("/login")
def login(
    payload: LoginIn,
    request: Request,
    response: Response,
    conn: sqlite3.Connection = Depends(get_db),
):
    username = payload.username.strip()
    ip = _client_ip(request)
    if not is_test_mode() and _is_login_limited(ip, username):
        raise HTTPException(status_code=429, detail="登录失败次数过多，请稍后再试")
    row = conn.execute(
        "SELECT * FROM staff WHERE username = ?", (username,)
    ).fetchone()
    if not row:
        if not is_test_mode():
            _record_login_fail(ip, username)
        raise HTTPException(status_code=400, detail="账号或密码错误")
    if not row["active"]:
        raise HTTPException(status_code=403, detail="账号已停用")
    # 测试环境：跳过密码校验，便于快速切换角色
    if not is_test_mode() and not verify_password(payload.password, row["pwd_salt"], row["pwd_hash"]):
        _record_login_fail(ip, username)
        raise HTTPException(status_code=400, detail="账号或密码错误")
    _clear_login_fail(ip, username)
    create_session(conn, row["id"], response, request)
    data = dict(row)
    data["roles"] = parse_roles(data["roles"], data["role"])
    apply_duty_role(conn, data)
    return {
        "id": data["id"],
        "username": data["username"],
        "name": data["name"],
        "role": data["role"],
        "roles": data["roles"],
        "on_duty": data["on_duty"],
        "role_text": "、".join(
            [ROLE_NAMES.get(r, r) for r in data["roles"]]
            + [c["name"] for c in data.get("custom_roles", [])]
        ),
        "email": data["email"] or "",
        "permissions": data["permissions"],
        "custom_roles": data["custom_roles"],
    }


@router.get("/login-options")
def login_options(conn: sqlite3.Connection = Depends(get_db)):
    """测试环境返回可免密登录的账号列表；正式环境始终为空。"""
    if not is_test_mode():
        return {"test_mode": False, "accounts": []}
    rows = conn.execute(
        "SELECT id, username, name, role, roles, custom_role_ids FROM staff WHERE active = 1"
        " ORDER BY CASE role WHEN 'admin' THEN 0 WHEN 'dispatcher' THEN 1 ELSE 2 END, id"
    ).fetchall()
    accounts = []
    for row in rows:
        roles = parse_roles(row["roles"], row["role"])
        custom = custom_roles_for(conn, parse_ids(row["custom_role_ids"]))
        accounts.append({
            "username": row["username"],
            "name": row["name"],
            "roles": roles,
            "role_text": "、".join(
                [ROLE_NAMES.get(r, r) for r in roles] + [c["name"] for c in custom]
            ),
        })
    return {"test_mode": True, "accounts": accounts}


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    token = request.cookies.get(COOKIE_STAFF)
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (sha256(token),))
        conn.commit()
    response.delete_cookie(COOKIE_STAFF, path="/")
    return {"ok": True}


@router.get("/me")
def me(staff: dict = Depends(current_staff)):
    roles = staff.get("roles") or parse_roles("", staff["role"])
    return {
        "id": staff["id"],
        "username": staff["username"],
        "name": staff["name"],
        "role": staff["role"],
        "roles": roles,
        "on_duty": staff.get("on_duty", False),
        "role_text": "、".join(
            [ROLE_NAMES.get(r, r) for r in roles]
            + [c["name"] for c in staff.get("custom_roles", [])]
        ),
        "phone": staff["phone"],
        "email": staff["email"] or "",
        "permissions": staff.get("permissions", []),
        "custom_roles": staff.get("custom_roles", []),
    }


@router.post("/me/password")
def change_password(
    payload: ChangePasswordIn,
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    row = conn.execute("SELECT * FROM staff WHERE id = ?", (staff["id"],)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="账号不存在")
    if not is_test_mode():
        if not verify_password(payload.old_password, row["pwd_salt"], row["pwd_hash"]):
            raise HTTPException(status_code=400, detail="原密码错误")
    if verify_password(payload.new_password, row["pwd_salt"], row["pwd_hash"]):
        raise HTTPException(status_code=400, detail="新密码不能与原密码相同")
    salt = os.urandom(16).hex()
    conn.execute(
        "UPDATE staff SET pwd_hash = ?, pwd_salt = ? WHERE id = ?",
        (hash_password(payload.new_password, salt), salt, staff["id"]),
    )
    current_token = request.cookies.get(COOKIE_STAFF)
    if current_token:
        conn.execute(
            "DELETE FROM sessions WHERE staff_id = ? AND token_hash != ?",
            (staff["id"], sha256(current_token)),
        )
    else:
        conn.execute("DELETE FROM sessions WHERE staff_id = ?", (staff["id"],))
    conn.commit()
    return {"ok": True}


@router.get("/users")
def list_users(
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("user.manage", "ticket.dispatch", "ticket.handle", "ticket.view")),
):
    rows = conn.execute(
        "SELECT id, username, name, role, roles, custom_role_ids, phone, email, active, created_at FROM staff"
        " ORDER BY CASE role WHEN 'admin' THEN 0 WHEN 'dispatcher' THEN 1 ELSE 2 END, id"
    ).fetchall()
    items = []
    for r in rows:
        roles = parse_roles(r["roles"], r["role"])
        custom = custom_roles_for(conn, parse_ids(r["custom_role_ids"]))
        items.append({
            **dict(r),
            "roles": roles,
            "role_ids": [c["id"] for c in custom],
            "custom_roles": custom,
            "role_text": "、".join(
                [ROLE_NAMES.get(x, x) for x in roles] + [c["name"] for c in custom]
            ),
        })
    return {"items": items}


@router.post("/users")
def create_user(
    payload: StaffIn,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("user.manage")),
):
    roles = payload.roles or [payload.role]
    roles = [r for r in dict.fromkeys(roles) if r in ("admin", "dispatcher", "engineer")]
    if not roles:
        raise HTTPException(status_code=400, detail="请至少选择一个角色")
    if not has_role(staff, "admin") and set(roles) - {"engineer"}:
        raise HTTPException(status_code=403, detail="非管理员只能添加运维工程师账号")
    if conn.execute(
        "SELECT 1 FROM staff WHERE username = ?", (payload.username.strip(),)
    ).fetchone():
        raise HTTPException(status_code=400, detail="登录名已存在")
    primary = "admin" if "admin" in roles else ("dispatcher" if "dispatcher" in roles else "engineer")
    salt = os.urandom(16).hex()
    role_ids = []
    if payload.role_ids:
        if not has_role(staff, "admin"):
            raise HTTPException(status_code=403, detail="只有管理员可以分配自定义角色")
        role_ids = [r["id"] for r in custom_roles_for(conn, payload.role_ids)]
    conn.execute(
        "INSERT INTO staff(username,name,role,roles,custom_role_ids,phone,email,pwd_hash,pwd_salt,active,created_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,1,?)",
        (
            payload.username.strip(), payload.name.strip(), primary, ",".join(roles),
            ",".join(str(x) for x in role_ids),
            payload.phone.strip(), (payload.email or "").strip(),
            hash_password(payload.password, salt), salt, now(),
        ),
    )
    conn.commit()
    return {"ok": True}


def _check_manage_permission(staff: dict, target) -> None:
    if has_role(staff, "admin"):
        return
    if has_perm(staff, "user.manage"):
        target_roles = parse_roles(target["roles"], target["role"])
        if set(target_roles) - {"engineer"} or parse_ids(target["custom_role_ids"]):
            raise HTTPException(status_code=403, detail="只能维护普通运维工程师账号")
        return
    raise HTTPException(status_code=403, detail="没有操作权限")


@router.put("/users/{user_id}")
def update_user(
    user_id: int,
    payload: dict,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("user.manage")),
):
    row = conn.execute("SELECT * FROM staff WHERE id = ?", (user_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="用户不存在")
    _check_manage_permission(staff, row)

    if user_id == staff["id"]:
        if payload.get("active") in (0, False):
            raise HTTPException(status_code=400, detail="不能停用当前登录账号")
        if "roles" in payload or "role" in payload:
            raw = payload.get("roles") or [payload.get("role")]
            if "admin" not in raw:
                raise HTTPException(status_code=400, detail="不能移除自己的管理员角色")

    if "roles" in payload or "role" in payload:
        raw = payload.get("roles") or [payload.get("role")]
        roles = [r for r in dict.fromkeys(raw) if r in ("admin", "dispatcher", "engineer")]
        if not roles:
            raise HTTPException(status_code=400, detail="请至少选择一个角色")
        if not has_role(staff, "admin") and set(roles) - {"engineer"}:
            raise HTTPException(status_code=403, detail="非管理员不能修改账号角色")
        primary = "admin" if "admin" in roles else ("dispatcher" if "dispatcher" in roles else "engineer")
        payload = {**payload, "role": primary, "roles": ",".join(roles)}

    fields, values = [], []
    if "role_ids" in payload:
        existing_role_ids = parse_ids(row["custom_role_ids"])
        requested_role_ids = parse_ids(payload.get("role_ids") or [])
        if has_role(staff, "admin"):
            role_ids = [r["id"] for r in custom_roles_for(conn, payload.get("role_ids") or [])]
            payload["custom_role_ids"] = ",".join(str(x) for x in role_ids)
        elif requested_role_ids != existing_role_ids:
            raise HTTPException(status_code=403, detail="只有管理员可以分配自定义角色")
        else:
            payload.pop("role_ids", None)
    for key in ("name", "role", "roles", "custom_role_ids", "phone", "email", "active"):
        if key in payload:
            fields.append(f"{key} = ?")
            values.append(payload[key])
    if payload.get("password"):
        salt = os.urandom(16).hex()
        fields += ["pwd_hash = ?", "pwd_salt = ?"]
        values += [hash_password(payload["password"], salt), salt]
        conn.execute("DELETE FROM sessions WHERE staff_id = ?", (user_id,))
    if not fields:
        return {"ok": True}
    values.append(user_id)
    conn.execute(f"UPDATE staff SET {', '.join(fields)} WHERE id = ?", values)
    conn.commit()
    return {"ok": True}


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("user.manage")),
):
    row = conn.execute("SELECT * FROM staff WHERE id = ?", (user_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="用户不存在")
    _check_manage_permission(staff, row)
    if not has_role(staff, "admin") and parse_ids(row["custom_role_ids"]):
        raise HTTPException(status_code=403, detail="非管理员不能删除带有自定义角色的账号")
    if user_id == staff["id"]:
        raise HTTPException(status_code=400, detail="不能删除当前登录账号")
    if row["username"] == "admin":
        raise HTTPException(status_code=400, detail="不能删除系统默认管理员账号")

    target_roles = parse_roles(row["roles"], row["role"])
    if "admin" in target_roles and row["active"]:
        other_admins = [
            r for r in conn.execute("SELECT id, role, roles FROM staff WHERE active = 1 AND id != ?", (user_id,))
            if "admin" in parse_roles(r["roles"], r["role"])
        ]
        if not other_admins:
            raise HTTPException(status_code=400, detail="至少需要保留一个启用的系统管理员账号")

    # 归档该账号在工单中的历史处理人/受理人记录，避免外键冲突并保留报表统计
    conn.execute(
        "UPDATE tickets SET assignee_id = NULL, archived_assignee = ?, archived_assignee_id = ?"
        " WHERE assignee_id = ?",
        (row["name"], user_id, user_id),
    )
    conn.execute(
        "UPDATE tickets SET dispatcher_id = NULL, archived_dispatcher = ?"
        " WHERE dispatcher_id = ?",
        (row["name"], user_id),
    )

    # 归档该账号相关的转派记录到工单日志，再删除转派外键行
    transfers = conn.execute(
        """SELECT tr.*, f.name AS sender, d.name AS recipient
           FROM transfers tr
           JOIN staff f ON f.id = tr.from_staff_id
           JOIN staff d ON d.id = tr.to_staff_id
           WHERE tr.from_staff_id = ? OR tr.to_staff_id = ?""",
        (user_id, user_id),
    ).fetchall()
    for tr in transfers:
        note = f"{tr['recipient']} · {tr['status']} · {tr['note'] or ''} · {tr['resolved_at'] or ''}"
        conn.execute(
            "INSERT INTO ticket_logs(ticket_id, actor, action, note, created_at) VALUES(?,?,?,?,?)",
            (tr["ticket_id"], tr["sender"], "历史转派", note, tr["created_at"]),
        )
    conn.execute(
        "DELETE FROM transfers WHERE from_staff_id = ? OR to_staff_id = ?",
        (user_id, user_id),
    )

    # 清理值班排班中的引用
    for table in ("duty_weeks", "duty_adjustments"):
        conn.execute(f"UPDATE {table} SET created_by = NULL WHERE created_by = ?", (user_id,))
        for drow in conn.execute(f"SELECT id, staff_ids FROM {table}").fetchall():
            try:
                raw_ids = json.loads(drow["staff_ids"] or "[]")
            except (TypeError, ValueError):
                raw_ids = []
            kept = [i for i in raw_ids if str(i) != str(user_id)]
            if len(kept) != len(raw_ids):
                conn.execute(
                    f"UPDATE {table} SET staff_ids = ? WHERE id = ?",
                    (json.dumps(kept), drow["id"]),
                )

    conn.execute("DELETE FROM sessions WHERE staff_id = ?", (user_id,))
    conn.execute("DELETE FROM staff WHERE id = ?", (user_id,))
    conn.commit()
    return {"ok": True}


@router.get("/settings")
def get_settings(
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    try:
        sla_pending = int(get_setting(conn, "sla_pending_minutes", "15"))
    except ValueError:
        sla_pending = 15
    try:
        sla_accept = int(get_setting(conn, "sla_accept_minutes", "60"))
    except ValueError:
        sla_accept = 60
    try:
        sla_processing = float(get_setting(conn, "sla_processing_hours", "4"))
    except ValueError:
        sla_processing = 4.0
    return {
        "public_base_url": get_setting(conn, "public_base_url"),
        "auto_confirm_hours": auto_confirm.timeout_hours(conn),
        "sla_pending_minutes": sla_pending,
        "sla_accept_minutes": sla_accept,
        "sla_processing_hours": sla_processing,
    }


@router.put("/settings")
def update_settings(
    payload: dict,
    conn: sqlite3.Connection = Depends(get_db),
    admin: dict = Depends(require_roles("admin")),
):
    if auto_confirm.SETTING in payload:
        hours = payload[auto_confirm.SETTING]
        if type(hours) is not int or not 0 <= hours <= auto_confirm.MAX_HOURS:
            raise HTTPException(400, f"自动确认时限须为 0 至 {auto_confirm.MAX_HOURS} 的整数小时")
        set_setting(conn, auto_confirm.SETTING, str(hours))
    if "public_base_url" in payload:
        url = (payload.get("public_base_url") or "").strip().rstrip("/")
        set_setting(conn, "public_base_url", url)
    if "sla_pending_minutes" in payload:
        val = payload["sla_pending_minutes"]
        if type(val) is not int or not 1 <= val <= 1440:
            raise HTTPException(400, "待受理超时阈值须为 1 至 1440 的整数分钟")
        set_setting(conn, "sla_pending_minutes", str(val))
    if "sla_accept_minutes" in payload:
        val = payload["sla_accept_minutes"]
        if type(val) is not int or not 1 <= val <= 4320:
            raise HTTPException(400, "上门超时阈值须为 1 至 4320 的整数分钟")
        set_setting(conn, "sla_accept_minutes", str(val))
    if "sla_processing_hours" in payload:
        raw_val = payload["sla_processing_hours"]
        if isinstance(raw_val, bool):
            raise HTTPException(400, "处理超时阈值须为 0.5 至 720 的数字小时")
        try:
            fval = float(raw_val)
        except (TypeError, ValueError):
            raise HTTPException(400, "处理超时阈值须为 0.5 至 720 的数字小时")
        if not math.isfinite(fval) or not 0.5 <= fval <= 720:
            raise HTTPException(400, "处理超时阈值须为 0.5 至 720 的数字小时")
        set_setting(conn, "sla_processing_hours", str(fval))
    conn.commit()
    return {"ok": True, **get_settings(conn, admin)}


# ---------------- 数据库配置 ----------------

@router.get("/settings/database")
def get_database_settings(
    admin: dict = Depends(require_roles("admin")),
):
    cfg = load_db_config()
    return {
        "config": public_db_config(cfg),
        "drivers": available_drivers(),
    }


@router.post("/settings/database/test")
def test_database_settings(
    payload: dict,
    admin: dict = Depends(require_roles("admin")),
):
    existing = load_db_config()
    try:
        cfg = normalize_db_config(payload, existing=existing)
        result = test_connection(cfg)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"连接失败：{exc}")
    return {"ok": True, "engine": result["engine"], "version": result["version"]}


@router.put("/settings/database")
def update_database_settings(
    payload: dict,
    admin: dict = Depends(require_roles("admin")),
):
    if db_env_managed():
        raise HTTPException(409, "当前数据库由环境变量管理，请修改部署配置后重启")
    if payload.get("reset"):
        cfg = reset_db_config()
        try:
            init_db(cfg)
            info = test_connection(cfg)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"恢复默认数据库失败：{exc}")
        return {"ok": True, "config": public_db_config(cfg), "version": info["version"]}

    existing = load_db_config()
    try:
        cfg = normalize_db_config(payload, existing=existing)
        info = test_connection(cfg)
        init_db(cfg)
        saved = save_db_config(cfg)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"保存数据库配置失败：{exc}")
    return {"ok": True, "config": public_db_config(saved), "version": info["version"]}


# ---------------- 邮件配置 ----------------

@router.get("/settings/email")
def get_email_settings(
    conn: sqlite3.Connection = Depends(get_db),
    admin: dict = Depends(require_roles("admin")),
):
    cfg = mailer.get_config(conn)
    return {
        "smtp_host": cfg["smtp_host"],
        "smtp_port": cfg["smtp_port"],
        "smtp_secure": cfg["smtp_secure"],
        "smtp_user": cfg["smtp_user"],
        "mail_from": cfg["mail_from"],
        "mail_from_name": cfg["mail_from_name"],
        "mail_enabled": 1 if cfg["enabled"] else 0,
        "password_set": bool(cfg["smtp_password"]),
    }


@router.put("/settings/email")
def update_email_settings(
    payload: EmailConfigIn,
    conn: sqlite3.Connection = Depends(get_db),
    admin: dict = Depends(require_roles("admin")),
):
    if payload.smtp_secure not in ("ssl", "starttls", "none"):
        raise HTTPException(status_code=400, detail="加密方式不合法")
    if payload.mail_enabled and not payload.smtp_host:
        raise HTTPException(status_code=400, detail="启用邮件通知前请填写 SMTP 服务器")
    data = {
        "smtp_host": payload.smtp_host.strip(),
        "smtp_port": str(payload.smtp_port or "587").strip(),
        "smtp_secure": payload.smtp_secure,
        "smtp_user": payload.smtp_user.strip(),
        "mail_from": payload.mail_from.strip(),
        "mail_from_name": payload.mail_from_name.strip(),
        "mail_enabled": "1" if payload.mail_enabled else "0",
    }
    if payload.smtp_password:
        data["smtp_password"] = encrypt(conn, payload.smtp_password)
    for key, value in data.items():
        set_setting(conn, key, value)
    conn.commit()
    return {"ok": True}


@router.post("/settings/email/test")
def test_email(
    payload: EmailTestIn,
    conn: sqlite3.Connection = Depends(get_db),
    admin: dict = Depends(require_roles("admin")),
):
    to = (payload.to or "").strip()
    if not to:
        raise HTTPException(status_code=400, detail="请填写接收测试邮件的邮箱")
    cfg = mailer.get_config(conn)
    if not cfg["enabled"]:
        raise HTTPException(status_code=400, detail="请先启用邮件通知并保存配置")
    ok, err = mailer.send(
        to,
        "【测试】信息化运维系统邮件配置正常",
        "<p>这是一封测试邮件，说明 SMTP 配置可用。</p>",
        "这是一封测试邮件，说明 SMTP 配置可用。",
    )
    if not ok:
        raise HTTPException(status_code=400, detail=f"发送失败：{err}")
    return {"ok": True}


@router.get("/permissions")
def permission_catalog(
    staff: dict = Depends(require_permissions("user.manage")),
):
    groups = [
        {"group": group, "items": [{"key": k, "name": n} for k, n in items]}
        for group, items in PERMISSION_CATALOG
    ]
    return {"groups": groups}


@router.get("/custom-roles")
def list_custom_roles(
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("user.manage")),
):
    rows = conn.execute(
        "SELECT * FROM custom_roles ORDER BY id"
    ).fetchall()
    active_staff = conn.execute(
        "SELECT role, roles, custom_role_ids FROM staff WHERE active = 1"
    ).fetchall()
    custom_counts = {}
    builtin_counts = {"admin": 0, "dispatcher": 0, "engineer": 0}
    for s in active_staff:
        for cid in parse_ids(s["custom_role_ids"]):
            custom_counts[cid] = custom_counts.get(cid, 0) + 1
        for rk in parse_roles(s["roles"], s["role"]):
            if rk in builtin_counts:
                builtin_counts[rk] += 1

    items = []
    for row in rows:
        item = dict(row)
        item["permissions"] = split_perms(item["permissions"])
        item["permission_names"] = [PERMISSION_NAMES.get(p, p) for p in item["permissions"]]
        item["user_count"] = custom_counts.get(row["id"], 0)
        items.append(item)
    builtin_items = []
    for role_key in ("admin", "dispatcher", "engineer"):
        perms = sorted(get_builtin_permissions(conn, role_key))
        defaults = sorted(BUILTIN_PERMISSIONS.get(role_key, set()))
        builtin_items.append({
            "key": role_key,
            "name": ROLE_NAMES.get(role_key, role_key),
            "editable": role_key in EDITABLE_BUILTIN_ROLES,
            "is_customized": has_custom_builtin_permissions(conn, role_key),
            "permissions": perms,
            "permission_names": [PERMISSION_NAMES.get(p, p) for p in perms],
            "default_permissions": defaults,
            "user_count": builtin_counts.get(role_key, 0),
        })
    return {
        "builtin_roles": builtin_items,
        "items": items,
        "permissions": {
            "groups": [
                {"group": group, "items": [{"key": k, "name": n} for k, n in items]}
                for group, items in PERMISSION_CATALOG
            ]
        },
    }


@router.put("/builtin-roles/{role_key}")
def update_builtin_role(
    role_key: str,
    payload: dict,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_roles("admin")),
):
    if role_key not in EDITABLE_BUILTIN_ROLES:
        raise HTTPException(status_code=400, detail="仅支持自定义报障受理员和运维工程师的权限")
    if payload.get("reset"):
        perms = reset_builtin_permissions(conn, role_key)
    else:
        perms = save_builtin_permissions(conn, role_key, payload.get("permissions") or [])
    conn.commit()
    return {"ok": True, "permissions": perms}


@router.post("/custom-roles")
def create_custom_role(
    payload: dict,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_roles("admin")),
):
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="请填写角色名称")
    if conn.execute("SELECT 1 FROM custom_roles WHERE name = ?", (name,)).fetchone():
        raise HTTPException(status_code=400, detail="角色名称已存在")
    perms = [p for p in dict.fromkeys(payload.get("permissions") or []) if p in ALL_PERMISSIONS]
    cur = conn.execute(
        "INSERT INTO custom_roles(name,permissions,active,created_at) VALUES(?,?,1,?)",
        (name, ",".join(perms), now()),
    )
    conn.commit()
    return {"ok": True, "id": cur.lastrowid}


@router.put("/custom-roles/{role_id}")
def update_custom_role(
    role_id: int,
    payload: dict,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_roles("admin")),
):
    row = conn.execute("SELECT * FROM custom_roles WHERE id = ?", (role_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="角色不存在")
    name = (payload.get("name") or row["name"]).strip()
    if conn.execute(
        "SELECT 1 FROM custom_roles WHERE name = ? AND id != ?", (name, role_id)
    ).fetchone():
        raise HTTPException(status_code=400, detail="角色名称已存在")
    perms = [p for p in dict.fromkeys(payload.get("permissions") or []) if p in ALL_PERMISSIONS]
    conn.execute(
        "UPDATE custom_roles SET name = ?, permissions = ? WHERE id = ?",
        (name, ",".join(perms), role_id),
    )
    conn.commit()
    return {"ok": True}


@router.delete("/custom-roles/{role_id}")
def delete_custom_role(
    role_id: int,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_roles("admin")),
):
    active_staff = conn.execute(
        "SELECT custom_role_ids FROM staff WHERE active = 1"
    ).fetchall()
    used = sum(1 for s in active_staff if role_id in parse_ids(s["custom_role_ids"]))
    if used:
        raise HTTPException(status_code=400, detail="该角色仍分配给账号，无法删除")
    conn.execute("DELETE FROM custom_roles WHERE id = ?", (role_id,))
    conn.commit()
    return {"ok": True}
