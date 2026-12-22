"""后台可配置字典：故障类型、常用设备。"""
import json
import re
import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from ..db import get_db
from ..security import current_staff, require_permissions

router = APIRouter(prefix="/api/staff/dicts", tags=["dicts"])

TABLES = {"fault_types": "故障类型", "devices": "常用设备"}


def _parse_common_faults(value) -> list:
    if value is None:
        return []
    raw_items = []
    if isinstance(value, list):
        raw_items = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                raw_items = parsed
            else:
                raw_items = re.split(r"[\r\n,，]+", text)
        except (TypeError, ValueError):
            raw_items = re.split(r"[\r\n,，]+", text)
    out = []
    seen = set()
    for item in raw_items:
        s = str(item or "").strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _table(kind: str) -> str:
    if kind not in TABLES:
        raise HTTPException(status_code=404, detail="未知的字典类型")
    return kind


@router.get("/{kind}")
def list_items(
    kind: str,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    table = _table(kind)
    rows = conn.execute(
        f"SELECT * FROM {table} ORDER BY active DESC, sort, id"
    ).fetchall()
    items = []
    for r in rows:
        item = dict(r)
        if table == "devices":
            item["common_faults"] = _parse_common_faults(item.get("common_faults"))
            item["default_fault_type"] = item.get("default_fault_type") or ""
            ft_list = _parse_common_faults(item.get("fault_types"))
            if not ft_list and item["default_fault_type"]:
                ft_list = [item["default_fault_type"]]
            item["fault_types"] = ft_list
        items.append(item)
    return {"items": items}


@router.post("/{kind}")
def create_item(
    kind: str,
    payload: dict,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("user.manage")),
):
    table = _table(kind)
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="名称不能为空")
    if conn.execute(f"SELECT 1 FROM {table} WHERE name = ?", (name,)).fetchone():
        raise HTTPException(status_code=400, detail="名称已存在")
    sort = conn.execute(f"SELECT COALESCE(MAX(sort),0)+1 FROM {table}").fetchone()[0]
    if table == "devices":
        faults = _parse_common_faults(payload.get("common_faults"))
        if "fault_types" in payload:
            ft_list = _parse_common_faults(payload.get("fault_types"))
            default_type = ft_list[0] if ft_list else ""
        else:
            default_type = (payload.get("default_fault_type") or "").strip()
            ft_list = [default_type] if default_type else []
        conn.execute(
            "INSERT INTO devices(name,sort,active,common_faults,default_fault_type,fault_types) VALUES(?,?,1,?,?,?)",
            (
                name,
                sort,
                json.dumps(faults, ensure_ascii=False),
                default_type,
                json.dumps(ft_list, ensure_ascii=False),
            ),
        )
    else:
        conn.execute(
            f"INSERT INTO {table}(name,sort,active) VALUES(?,?,1)", (name, sort)
        )
    conn.commit()
    return {"ok": True}


@router.put("/{kind}/{item_id}")
def update_item(
    kind: str,
    item_id: int,
    payload: dict,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("user.manage")),
):
    table = _table(kind)
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (item_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="记录不存在")
    name = (payload.get("name") or row["name"]).strip()
    if name != row["name"] and conn.execute(
        f"SELECT 1 FROM {table} WHERE name = ? AND id != ?", (name, item_id)
    ).fetchone():
        raise HTTPException(status_code=400, detail="名称已存在")
    active = payload.get("active", row["active"])
    sort = payload.get("sort", row["sort"])
    if table == "devices":
        faults = (
            _parse_common_faults(payload.get("common_faults"))
            if "common_faults" in payload
            else _parse_common_faults(row["common_faults"])
        )
        if "fault_types" in payload:
            ft_list = _parse_common_faults(payload.get("fault_types"))
            default_type = ft_list[0] if ft_list else ""
        elif "default_fault_type" in payload:
            default_type = (payload.get("default_fault_type") or "").strip()
            ft_list = [default_type] if default_type else []
        else:
            default_type = row["default_fault_type"] or ""
            ft_list = _parse_common_faults(row["fault_types"])
            if not ft_list and default_type:
                ft_list = [default_type]
        conn.execute(
            "UPDATE devices SET name = ?, active = ?, sort = ?, common_faults = ?, default_fault_type = ?, fault_types = ? WHERE id = ?",
            (
                name,
                active,
                sort,
                json.dumps(faults, ensure_ascii=False),
                default_type,
                json.dumps(ft_list, ensure_ascii=False),
                item_id,
            ),
        )
    else:
        old_name = row["name"]
        conn.execute(
            f"UPDATE {table} SET name = ?, active = ?, sort = ? WHERE id = ?",
            (name, active, sort, item_id),
        )
        if table == "fault_types" and name != old_name:
            dev_rows = conn.execute(
                "SELECT id, fault_types, default_fault_type FROM devices"
            ).fetchall()
            for dev in dev_rows:
                cur_list = _parse_common_faults(dev["fault_types"])
                changed = False
                new_list = []
                for ft in cur_list:
                    repl = name if ft == old_name else ft
                    if repl != ft:
                        changed = True
                    if repl not in new_list:
                        new_list.append(repl)
                new_default = dev["default_fault_type"] or ""
                if new_default == old_name:
                    new_default = name
                    changed = True
                if changed:
                    conn.execute(
                        "UPDATE devices SET fault_types = ?, default_fault_type = ? WHERE id = ?",
                        (json.dumps(new_list, ensure_ascii=False), new_default, dev["id"]),
                    )
    conn.commit()
    return {"ok": True}


@router.delete("/{kind}/{item_id}")
def delete_item(
    kind: str,
    item_id: int,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("user.manage")),
):
    table = _table(kind)
    conn.execute(f"DELETE FROM {table} WHERE id = ?", (item_id,))
    conn.commit()
    return {"ok": True}
