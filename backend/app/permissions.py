"""角色权限：内置角色 + 可自由配置的自定义角色。"""

PERMISSION_CATALOG = [
    ("工单", [
        ("ticket.view", "查看工单"),
        ("ticket.dispatch", "受理 / 派单 / 改派"),
        ("ticket.handle", "上门处理"),
    ]),
    ("物资", [
        ("material.view", "查看物资"),
        ("material.manage", "出入库 / 台账维护"),
        ("material.approve", "物资核审"),
    ]),
    ("设备", [
        ("asset.view", "查看设备"),
        ("asset.manage", "维护设备台账"),
        ("asset.password", "查看设备密码"),
    ]),
    ("管理", [
        ("room.manage", "房间与二维码"),
        ("duty.manage", "值班排班"),
        ("report.view", "运维报表"),
        ("user.manage", "账号与角色管理"),
    ]),
]

ALL_PERMISSIONS = {key for _, items in PERMISSION_CATALOG for key, _ in items}

BUILTIN_PERMISSIONS = {
    "admin": set(ALL_PERMISSIONS),
    "dispatcher": {
        "ticket.view", "ticket.dispatch",
        "material.view", "material.manage", "material.approve",
        "asset.view", "asset.manage",
        "room.manage", "duty.manage", "report.view", "user.manage",
    },
    "engineer": {"ticket.view", "ticket.handle", "material.view", "asset.view"},
    "duty": {"ticket.view", "ticket.dispatch"},
}

PERMISSION_NAMES = {key: name for _, items in PERMISSION_CATALOG for key, name in items}

EDITABLE_BUILTIN_ROLES = ("dispatcher", "engineer")
BUILTIN_PERM_KEY_PREFIX = "builtin_role_perms:"


def get_builtin_permissions(conn, role: str) -> set:
    if role == "admin":
        return set(ALL_PERMISSIONS)
    if role in EDITABLE_BUILTIN_ROLES and conn is not None:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?",
            (f"{BUILTIN_PERM_KEY_PREFIX}{role}",),
        ).fetchone()
        if row is not None:
            return set(split_perms(row["value"]))
    return set(BUILTIN_PERMISSIONS.get(role, set()))


def has_custom_builtin_permissions(conn, role: str) -> bool:
    if role not in EDITABLE_BUILTIN_ROLES or conn is None:
        return False
    return (
        conn.execute(
            "SELECT 1 FROM settings WHERE key = ?",
            (f"{BUILTIN_PERM_KEY_PREFIX}{role}",),
        ).fetchone()
        is not None
    )


def save_builtin_permissions(conn, role: str, permissions) -> list:
    if role not in EDITABLE_BUILTIN_ROLES:
        raise ValueError("仅支持自定义报障受理员和运维工程师的权限")
    perms = sorted({p for p in (permissions or []) if p in ALL_PERMISSIONS})
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (f"{BUILTIN_PERM_KEY_PREFIX}{role}", ",".join(perms)),
    )
    return perms


def reset_builtin_permissions(conn, role: str) -> list:
    if role not in EDITABLE_BUILTIN_ROLES:
        raise ValueError("仅支持重置报障受理员和运维工程师的权限")
    conn.execute(
        "DELETE FROM settings WHERE key = ?",
        (f"{BUILTIN_PERM_KEY_PREFIX}{role}",),
    )
    return sorted(BUILTIN_PERMISSIONS.get(role, set()))


def parse_ids(value) -> list:
    out = []
    for part in str(value or "").replace("，", ",").split(","):
        part = part.strip()
        if part.isdigit():
            out.append(int(part))
    return list(dict.fromkeys(out))


def split_perms(value) -> list:
    return [p.strip() for p in str(value or "").split(",") if p.strip() in ALL_PERMISSIONS]


def custom_roles_for(conn, ids):
    ids = [int(i) for i in ids if str(i).isdigit()]
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    rows = conn.execute(
        f"SELECT id, name, permissions FROM custom_roles WHERE id IN ({marks}) AND active = 1",
        ids,
    ).fetchall()
    by_id = {r["id"]: dict(r) for r in rows}
    result = []
    for rid in ids:
        row = by_id.get(rid)
        if row:
            row["permissions"] = split_perms(row["permissions"])
            result.append(row)
    return result


def resolve_permissions(conn, builtin_roles, custom_role_ids, on_duty=False):
    perms = set()
    for role in builtin_roles or []:
        perms |= get_builtin_permissions(conn, role)
    custom = custom_roles_for(conn, parse_ids(custom_role_ids))
    for role in custom:
        perms |= set(role["permissions"])
    if on_duty:
        perms |= {"ticket.view", "ticket.dispatch"}
    return sorted(perms), custom
