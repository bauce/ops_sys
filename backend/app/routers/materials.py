"""物资（特资）管理：台账、分类编号、入库、出库、流水、模板导入。"""
import base64
import csv
import math
import io
import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response

from ..db import get_db, next_material_code, now
from ..schemas import ImportIn, MaterialIn, MaterialUpdate, StockAdjustIn, StockIn
from ..spreadsheet import excel_rows, export_sheet
from ..security import current_staff, require_permissions

router = APIRouter(prefix="/api/staff", tags=["materials"])

MANAGER_ROLES = ("admin", "dispatcher")

CSV_HEADERS = ["名称", "分类", "规格", "单位", "初始库存", "预警库存", "存放位置", "单价", "备注", "计量方式"]
EXAMPLE = ["示例-六类网线", "线材", "超六类 305米/箱", "箱", "10", "3", "机房A柜", "680", "示例行，导入前请删除", "数量"]


@router.get("/categories")
def list_categories(
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    rows = conn.execute(
        "SELECT c.*, (SELECT COUNT(*) FROM materials m WHERE m.category_id = c.id AND m.active = 1)"
        " AS material_count FROM material_categories c ORDER BY c.sort, c.id"
    ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/categories")
def create_category(
    payload: dict,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("material.manage", "material.approve")),
):
    name = (payload.get("name") or "").strip()
    prefix = (payload.get("prefix") or "").strip().upper()
    if not name or not prefix:
        raise HTTPException(status_code=400, detail="分类名称和编号前缀不能为空")
    if not prefix.isalnum() or len(prefix) > 4:
        raise HTTPException(status_code=400, detail="编号前缀请用 1-4 位字母或数字")
    if conn.execute(
        "SELECT 1 FROM material_categories WHERE name = ? OR prefix = ?", (name, prefix)
    ).fetchone():
        raise HTTPException(status_code=400, detail="分类名称或前缀已存在")
    sort = conn.execute("SELECT COALESCE(MAX(sort),0)+1 FROM material_categories").fetchone()[0]
    cur = conn.execute(
        "INSERT INTO material_categories(name,prefix,sort,active) VALUES(?,?,?,1)",
        (name, prefix, sort),
    )
    conn.commit()
    return {"ok": True, "id": cur.lastrowid}


@router.put("/categories/{category_id}")
def update_category(
    category_id: int,
    payload: dict,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("material.manage", "material.approve")),
):
    row = conn.execute(
        "SELECT * FROM material_categories WHERE id = ?", (category_id,)
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="分类不存在")
    name = (payload.get("name") or row["name"]).strip()
    prefix = (payload.get("prefix") or row["prefix"]).strip().upper()
    if not prefix.isalnum() or len(prefix) > 4:
        raise HTTPException(status_code=400, detail="编号前缀请用 1-4 位字母或数字")
    if conn.execute(
        "SELECT 1 FROM material_categories WHERE (name = ? OR prefix = ?) AND id != ?",
        (name, prefix, category_id),
    ).fetchone():
        raise HTTPException(status_code=400, detail="分类名称或前缀已存在")
    conn.execute(
        "UPDATE material_categories SET name = ?, prefix = ? WHERE id = ?",
        (name, prefix, category_id),
    )
    # 分类改名后同步物资上的分类名称（编号保持不变）
    if name != row["name"]:
        conn.execute(
            "UPDATE materials SET category = ? WHERE category_id = ?", (name, category_id)
        )
    conn.commit()
    return {"ok": True}


@router.delete("/categories/{category_id}")
def delete_category(
    category_id: int,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("material.manage", "material.approve")),
):
    used = conn.execute(
        "SELECT COUNT(*) FROM materials WHERE category_id = ? AND active = 1", (category_id,)
    ).fetchone()[0]
    if used:
        raise HTTPException(status_code=400, detail="该分类下还有物资，无法删除")
    conn.execute(
        "UPDATE materials SET category_id = NULL WHERE category_id = ? AND active = 0",
        (category_id,),
    )
    conn.execute("DELETE FROM material_categories WHERE id = ?", (category_id,))
    conn.commit()
    return {"ok": True}


def _filters(keyword, category, category_id, low_only):
    where, params = ["active = 1"], []
    if keyword:
        kw = f"%{keyword.strip()}%"
        where.append("(name LIKE ? OR code LIKE ? OR spec LIKE ?)")
        params += [kw] * 3
    if category:
        where.append("category = ?")
        params.append(category)
    if category_id:
        where.append("category_id = ?")
        params.append(category_id)
    if low_only:
        where.append("stock <= warn_stock")
    return where, params


@router.get("/materials/export.xlsx")
def export_materials(
    keyword: str = "",
    category: str = "",
    category_id: int = 0,
    low_only: int = 0,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("material.manage", "material.approve")),
):
    where, params = _filters(keyword, category, category_id, low_only)
    columns = {"编号": "code", "名称": "name", "分类": "category", "规格": "spec", "单位": "unit",
               "计量方式": "mode_label", "当前库存": "stock", "预警库存": "warn_stock",
               "存放位置": "location", "单价": "unit_price", "备注": "remark"}
    rows = conn.execute(
        "SELECT *, CASE WHEN measure_mode='usage' THEN '次数' ELSE '数量' END AS mode_label "
        "FROM materials WHERE " + " AND ".join(where) + " ORDER BY category_id, code", params)
    return export_sheet("物资台账", columns, rows)


@router.get("/materials")
def list_materials(
    keyword: str = "",
    category: str = "",
    category_id: int = 0,
    low_only: int = 0,
    page: int = 1,
    page_size: int = 50,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("material.view", "material.manage", "material.approve")),
):
    where, params = _filters(keyword, category, category_id, low_only)
    total = conn.execute(
        "SELECT COUNT(*) FROM materials WHERE " + " AND ".join(where), params
    ).fetchone()[0]
    low_count = conn.execute(
        "SELECT COUNT(*) FROM materials WHERE active = 1 AND stock <= warn_stock"
    ).fetchone()[0]
    page = max(1, page)
    page_size = min(200, max(1, page_size))
    rows = conn.execute(
        "SELECT * FROM materials WHERE " + " AND ".join(where)
        + " ORDER BY category_id, code LIMIT ? OFFSET ?",
        params + [page_size, (page - 1) * page_size],
    ).fetchall()
    return {
        "items": [dict(r) for r in rows],
        "total": total,
        "low_count": low_count,
        "page": page,
        "page_size": page_size,
        "categories": [
            r["name"]
            for r in conn.execute(
                "SELECT name FROM material_categories ORDER BY sort, id"
            )
        ],
    }


@router.get("/materials/options")
def material_options(
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(
        require_permissions(
            "material.view", "material.manage", "material.approve",
            "ticket.handle", "ticket.dispatch",
        )
    ),
):
    rows = conn.execute(
        "SELECT id, code, name, spec, unit, measure_mode, stock FROM materials WHERE active = 1"
        " ORDER BY category_id, code"
    ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.get("/materials/template.xlsx")
def material_excel_template(staff: dict = Depends(current_staff)):
    return export_sheet("物资导入模板", {h: h for h in CSV_HEADERS}, [dict(zip(CSV_HEADERS, EXAMPLE))])


@router.get("/materials/template.csv")
def download_template(
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_HEADERS)
    writer.writerow(EXAMPLE)
    content = "\ufeff" + buf.getvalue()
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="materials_template.csv"',
        },
    )


@router.post("/materials/import")
def import_materials(
    payload: ImportIn,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("material.manage", "material.approve")),
):
    text = (payload.content or "").lstrip("\ufeff")
    if not text.strip():
        raise HTTPException(status_code=400, detail="文件内容为空")
    if payload.filename.lower().endswith(".xlsx"):
        try:
            raw = base64.b64decode(text.split(",")[-1], validate=True)
        except ValueError as exc:
            raise HTTPException(400, "Excel 文件编码错误") from exc
        rows = excel_rows(raw)
    else:
        rows = list(csv.reader(io.StringIO(text)))
    if len(rows) > 501:
        raise HTTPException(400, "单次最多导入 500 行")
    if not rows:
        raise HTTPException(status_code=400, detail="文件内容为空")

    header = [h.strip() for h in rows[0]]
    index = {}
    for i, h in enumerate(header):
        if h in CSV_HEADERS:
            index[h] = i
    for required in ("名称", "分类"):
        if required not in index:
            raise HTTPException(
                status_code=400,
                detail=f"模板缺少「{required}」列，请下载最新模板",
            )

    cats = {
        r["name"]: r
        for r in conn.execute("SELECT * FROM material_categories")
    }
    created, errors = 0, []
    ts = now()
    for line_no, row in enumerate(rows[1:], start=2):
        if not row or not any(cell.strip() for cell in row):
            continue

        def cell(name):
            i = index.get(name)
            return (row[i].strip() if i is not None and i < len(row) else "")

        name = cell("名称")
        category_name = cell("分类")
        if not name:
            errors.append({"line": line_no, "message": "名称不能为空"})
            continue
        if name.startswith("示例-"):
            continue
        cat = cats.get(category_name)
        if not cat:
            errors.append(
                {"line": line_no, "message": f"分类「{category_name}」不存在，请先在分类管理中新增"}
            )
            continue
        try:
            stock = float(cell("初始库存") or 0)
            warn = float(cell("预警库存") or 0)
            price = float(cell("单价") or 0)
        except ValueError:
            errors.append({"line": line_no, "message": "库存 / 预警 / 单价必须是数字"})
            continue

        if not all(math.isfinite(n) and n >= 0 for n in (stock, warn, price)):
            errors.append({"line": line_no, "message": "库存、预警和单价须为非负有限数字"})
            continue
        mode = cell("计量方式") or "数量"
        if mode not in ("数量", "用量", "次数"):
            errors.append({"line": line_no, "message": "计量方式请填数量或次数"})
            continue
        usage = mode != "数量"
        if usage and not (stock.is_integer() and warn.is_integer()):
            errors.append({"line": line_no, "message": "按次数计量时库存和预警须为整数"})
            continue
        code = next_material_code(conn, cat["prefix"])
        cur = conn.execute(
            """INSERT INTO materials(code,name,category,category_id,spec,unit,measure_mode,stock,
                   warn_stock,location,unit_price,remark,active,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)""",
            (
                code, name, cat["name"], cat["id"], cell("规格"),
                "次" if usage else (cell("单位") or "个"), "usage" if usage else "quantity",
                stock, warn, cell("存放位置"), price, cell("备注"), ts, ts,
            ),
        )
        if stock > 0:
            conn.execute(
                "INSERT INTO stock_logs(material_id,kind,qty,before_stock,after_stock,"
                "operator,note,created_at) VALUES(?,'in',?,0,?,?,?,?)",
                (cur.lastrowid, stock, stock, staff["name"], "模板导入初始库存", ts),
            )
        created += 1
    conn.commit()
    return {"ok": True, "created": created, "errors": errors}


@router.post("/materials")
def create_material(
    payload: MaterialIn,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("material.manage", "material.approve")),
):
    cat = None
    if payload.category_id:
        cat = conn.execute(
            "SELECT * FROM material_categories WHERE id = ?", (payload.category_id,)
        ).fetchone()
    elif payload.category:
        cat = conn.execute(
            "SELECT * FROM material_categories WHERE name = ?", (payload.category.strip(),)
        ).fetchone()
    if not cat:
        raise HTTPException(status_code=400, detail="请选择物资分类")

    code = (payload.code or "").strip() or next_material_code(conn, cat["prefix"])
    if conn.execute("SELECT 1 FROM materials WHERE code = ?", (code,)).fetchone():
        raise HTTPException(status_code=400, detail="物资编号已存在")

    ts = now()
    measure_mode = payload.measure_mode if payload.measure_mode in ("quantity", "usage") else "quantity"
    unit = "次" if measure_mode == "usage" else (payload.unit.strip() or "个")
    cur = conn.execute(
        """INSERT INTO materials(code,name,category,category_id,spec,unit,measure_mode,stock,warn_stock,
               location,unit_price,remark,active,created_at,updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)""",
        (
            code, payload.name.strip(), cat["name"], cat["id"], payload.spec.strip(),
            unit, measure_mode, payload.stock, payload.warn_stock,
            payload.location.strip(), payload.unit_price, payload.remark.strip(), ts, ts,
        ),
    )
    if payload.stock > 0:
        conn.execute(
            "INSERT INTO stock_logs(material_id,kind,qty,before_stock,after_stock,"
            "operator,note,created_at) VALUES(?,'in',?,0,?,?,?,?)",
            (cur.lastrowid, payload.stock, payload.stock, staff["name"], "新建物资初始入库", ts),
        )
    conn.commit()
    return {"ok": True, "id": cur.lastrowid, "code": code}


@router.put("/materials/{material_id}")
def update_material(
    material_id: int,
    payload: MaterialUpdate,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("material.manage", "material.approve")),
):
    row = conn.execute(
        "SELECT * FROM materials WHERE id = ?", (material_id,)
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="物资不存在")
    data = payload.model_dump(exclude_none=True)
    if data.get("measure_mode") not in (None, "quantity", "usage"):
        data.pop("measure_mode", None)
    if data.get("measure_mode") == "usage":
        data["unit"] = "次"

    if "category_id" in data or "category" in data:
        cat = None
        if data.get("category_id"):
            cat = conn.execute(
                "SELECT * FROM material_categories WHERE id = ?", (data["category_id"],)
            ).fetchone()
        elif data.get("category"):
            cat = conn.execute(
                "SELECT * FROM material_categories WHERE name = ?", (data["category"],)
            ).fetchone()
        if not cat:
            raise HTTPException(status_code=400, detail="物资分类不存在")
        data["category"] = cat["name"]
        data["category_id"] = cat["id"]

    if "warn_stock" in data and (not math.isfinite(data["warn_stock"]) or data["warn_stock"] < 0):
        raise HTTPException(status_code=400, detail="预警库存须为非负有限数字")
    if "unit_price" in data and (not math.isfinite(data["unit_price"]) or data["unit_price"] < 0):
        raise HTTPException(status_code=400, detail="单价须为非负有限数字")

    if not data:
        return {"ok": True}
    data["updated_at"] = now()
    sets = ", ".join(f"{k} = ?" for k in data)
    conn.execute(
        f"UPDATE materials SET {sets} WHERE id = ?", list(data.values()) + [material_id]
    )
    conn.commit()
    return {"ok": True}


@router.delete("/materials/{material_id}")
def delete_material(
    material_id: int,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("material.manage", "material.approve")),
):
    row = conn.execute(
        "SELECT id FROM materials WHERE id = ? AND active = 1", (material_id,)
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="物资不存在")
    conn.execute(
        "UPDATE materials SET active = 0, updated_at = ? WHERE id = ?",
        (now(), material_id),
    )
    conn.commit()
    return {"ok": True}


@router.post("/materials/{material_id}/inbound")
def inbound(
    material_id: int,
    payload: StockIn,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("material.manage", "material.approve")),
):
    if not math.isfinite(payload.qty) or payload.qty <= 0:
        raise HTTPException(status_code=400, detail="入库数量必须为大于 0 的有限数字")
    mat = conn.execute(
        "SELECT * FROM materials WHERE id = ? AND active = 1", (material_id,)
    ).fetchone()
    if not mat:
        raise HTTPException(status_code=404, detail="物资不存在")
    if mat["measure_mode"] == "usage" and not float(payload.qty).is_integer():
        raise HTTPException(status_code=400, detail="按次数计量的物资入库须为整数")
    ts = now()
    result = conn.execute(
        "UPDATE materials SET stock = stock + ?, updated_at = ? WHERE id = ? AND active = 1",
        (payload.qty, ts, material_id),
    )
    if result.rowcount != 1:
        conn.rollback()
        raise HTTPException(status_code=404, detail="物资不存在或已停用")
    after = conn.execute(
        "SELECT stock FROM materials WHERE id = ?", (material_id,)
    ).fetchone()["stock"]
    before = round(float(after) - float(payload.qty), 6)
    conn.execute(
        "INSERT INTO stock_logs(material_id,kind,qty,before_stock,after_stock,ticket_id,"
        "operator,note,created_at) VALUES(?,'in',?,?,?,?,?,?,?)",
        (
            material_id, payload.qty, before, after, payload.ticket_id,
            staff["name"], payload.note.strip(), ts,
        ),
    )
    conn.commit()
    return {"ok": True, "stock": after}


@router.post("/materials/{material_id}/outbound")
def outbound(
    material_id: int,
    payload: StockIn,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("material.manage", "material.approve")),
):
    if not math.isfinite(payload.qty) or payload.qty <= 0:
        raise HTTPException(status_code=400, detail="出库数量必须为大于 0 的有限数字")
    mat = conn.execute(
        "SELECT * FROM materials WHERE id = ? AND active = 1", (material_id,)
    ).fetchone()
    if not mat:
        raise HTTPException(status_code=404, detail="物资不存在")
    if mat["measure_mode"] == "usage" and not float(payload.qty).is_integer():
        raise HTTPException(status_code=400, detail="按次数计量的物资出库须为整数")
    ts = now()
    result = conn.execute(
        "UPDATE materials SET stock = stock - ?, updated_at = ?"
        " WHERE id = ? AND active = 1 AND stock >= ?",
        (payload.qty, ts, material_id, payload.qty),
    )
    if result.rowcount != 1:
        conn.rollback()
        raise HTTPException(status_code=400, detail="库存不足")
    after = conn.execute(
        "SELECT stock FROM materials WHERE id = ?", (material_id,)
    ).fetchone()["stock"]
    before = round(float(after) + float(payload.qty), 6)
    conn.execute(
        "INSERT INTO stock_logs(material_id,kind,qty,before_stock,after_stock,ticket_id,"
        "operator,note,created_at) VALUES(?,'out',?,?,?,?,?,?,?)",
        (
            material_id, payload.qty, before, after, payload.ticket_id,
            staff["name"], payload.note.strip(), ts,
        ),
    )
    conn.commit()
    return {"ok": True, "stock": after}


@router.post("/materials/{material_id}/adjust")
def adjust_stock(
    material_id: int,
    payload: StockAdjustIn,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("material.manage", "material.approve")),
):
    if not math.isfinite(payload.target_stock) or payload.target_stock < 0:
        raise HTTPException(status_code=400, detail="盘点库存须为非负有限数字")
    mat = conn.execute(
        "SELECT * FROM materials WHERE id = ? AND active = 1", (material_id,)
    ).fetchone()
    if not mat:
        raise HTTPException(status_code=404, detail="物资不存在")
    if mat["measure_mode"] == "usage" and not float(payload.target_stock).is_integer():
        raise HTTPException(status_code=400, detail="按次数计量的物资库存须为整数")
    before = float(mat["stock"])
    after = float(payload.target_stock)
    diff = round(after - before, 4)
    ts = now()
    result = conn.execute(
        "UPDATE materials SET stock = ?, updated_at = ? WHERE id = ? AND active = 1 AND stock = ?",
        (after, ts, material_id, mat["stock"]),
    )
    if result.rowcount != 1:
        conn.rollback()
        raise HTTPException(status_code=409, detail="库存已变更，请刷新后重试")
    conn.execute(
        "INSERT INTO stock_logs(material_id,kind,qty,before_stock,after_stock,ticket_id,"
        "operator,note,created_at) VALUES(?,'adjust',?,?,?,NULL,?,?,?)",
        (
            material_id, diff, before, after,
            staff["name"], payload.note.strip() or "库存盘点调整", ts,
        ),
    )
    conn.commit()
    return {"ok": True, "stock": after, "diff": diff}


@router.get("/stock-logs")
def stock_logs(
    material_id: Optional[int] = None,
    kind: str = "",
    page: int = 1,
    page_size: int = 30,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("material.view", "material.manage", "material.approve")),
):
    where, params = ["1=1"], []
    if material_id:
        where.append("l.material_id = ?")
        params.append(material_id)
    if kind in ("in", "out", "adjust"):
        where.append("l.kind = ?")
        params.append(kind)
    total = conn.execute(
        "SELECT COUNT(*) FROM stock_logs l WHERE " + " AND ".join(where), params
    ).fetchone()[0]
    page = max(1, page)
    page_size = min(200, max(1, page_size))
    rows = conn.execute(
        "SELECT l.*, m.name AS material_name, m.code AS material_code, m.unit, m.measure_mode,"
        " t.code AS ticket_code FROM stock_logs l"
        " JOIN materials m ON m.id = l.material_id"
        " LEFT JOIN tickets t ON t.id = l.ticket_id"
        " WHERE " + " AND ".join(where)
        + " ORDER BY l.id DESC LIMIT ? OFFSET ?",
        params + [page_size, (page - 1) * page_size],
    ).fetchall()
    return {"items": [dict(r) for r in rows], "total": total}
