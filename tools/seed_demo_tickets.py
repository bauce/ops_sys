"""重新生成测试数据：先清理脚本生成的演示工单与测试设备，再按当前时间生成一批新数据。

用法：.venv/bin/python tools/seed_demo_tickets.py
"""
import base64
import io
import json
import math
import random
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "backend"))

from app.crypto import encrypt  # noqa: E402

DB = BASE / "backend" / "data" / "ops.db"
MONTH = datetime.now().strftime("%Y%m")
UPLOAD = BASE / "backend" / "data" / "uploads" / MONTH
UPLOAD.mkdir(parents=True, exist_ok=True)

ROLE_NAMES = {"admin": "系统管理员", "dispatcher": "报障受理员", "engineer": "运维工程师"}

DEVICES = {
    "网络无法访问": ["房间网口", "无线路由器", "网络交换机", "笔记本网卡"],
    "电脑/终端故障": ["台式电脑", "笔记本电脑", "一体机", "瘦客户机"],
    "打印机/复印机故障": ["激光打印机", "喷墨打印机", "复印机", "扫描仪"],
    "电话故障": ["办公电话", "电话交换机", "IP 话机"],
    "服务器/系统故障": ["业务服务器", "文件服务器", "数据库服务器"],
    "投影/会议设备故障": ["投影仪", "会议平板", "无线投屏器", "音响系统"],
    "门禁/监控故障": ["门禁读卡器", "监控摄像头", "录像机"],
    "软件使用问题": ["办公软件", "业务系统", "浏览器", "杀毒软件"],
    "其他": ["机房空调", "UPS 电源", "机柜", "其他设备"],
}

DESCRIPTIONS = {
    "网络无法访问": [
        "电脑连不上内网，网页打不开，网口灯不亮",
        "无线信号满格但无法上网，重启路由器无效",
    ],
    "电脑/终端故障": [
        "开机后黑屏，风扇转动但无显示",
        "开机蓝屏，提示内存故障，无法进入系统",
    ],
    "打印机/复印机故障": [
        "打印卡纸，提示缺纸但纸盒有纸",
        "打印出来有黑色条纹，复印同样有",
    ],
    "电话故障": ["电话无拨号音，外线打不进来", "通话有杂音，声音断断续续"],
    "服务器/系统故障": [
        "业务系统访问缓慢，偶发 502 错误",
        "文件服务器共享目录无法打开，提示无权限",
    ],
    "投影/会议设备故障": [
        "投影仪无信号，切换 HDMI 后仍黑屏",
        "会议平板触控失灵，无法投屏",
    ],
    "门禁/监控故障": ["门禁刷卡无反应，监控画面黑屏", "监控录像回放打不开，提示硬盘异常"],
    "软件使用问题": ["办公软件打开报错，无法保存文件", "业务系统登录后闪退，重装无效"],
    "其他": ["机房空调告警，UPS 电池指示灯异常", "机柜门锁损坏，无法关闭"],
}

CAUSES = {
    "网络无法访问": "网线水晶头松动，重新压接后恢复",
    "电脑/终端故障": "内存条接触不良，重新插拔并清灰",
    "打印机/复印机故障": "进纸轮老化，清理卡纸并更换配件",
    "电话故障": "话机接线松动，重新插拔后恢复",
    "服务器/系统故障": "服务进程异常退出，重启服务并调整内存参数",
    "投影/会议设备故障": "HDMI 线接触不良，更换线缆后正常",
    "门禁/监控故障": "读卡器供电不足，更换电源适配器",
    "软件使用问题": "配置文件损坏，重置配置后恢复",
    "其他": "滤网积灰导致高温告警，清洗滤网后恢复",
}

CONTACTS = [
    ("王小明", "13911001001"), ("李静", "13911001002"), ("赵强", "13911001003"),
    ("陈晨", "13911001004"), ("周涛", "13911001005"), ("吴敏", "13911001006"),
    ("郑伟", "13911001007"), ("孙丽", "13911001008"), ("胡军", "13911001009"),
    ("高远", "13911001010"), ("刘洋", "13911001011"), ("何芳", "13911001012"),
    ("马超", "13911001013"), ("许晴", "13911001014"), ("冯磊", "13911001015"),
    ("曹颖", "13911001016"),
]

COMMENTS = ["处理及时，谢谢", "师傅很专业", "问题已解决", "响应很快", "现场讲解很耐心"]
EXPECTS = ["立即上门", "今天 09:00-12:00", "今天 14:00-18:00", "明天上午", "立即上门"]

# (状态, 距今分钟数)
PLAN = [
    ("pending", [3, 7, 12, 19, 28, 43]),
    ("accepted", [38, 52, 71, 96]),
    ("processing", [70, 105, 160, 235, 315]),
    ("pending_confirm", [120, 240, 420, 1320, 1800]),
    ("confirmed", [1440, 2000, 2880, 4300, 5900, 7200, 9000, 10800, 12900, 15840]),
    ("cancelled", [700, 1500, 3200]),
]

ASSETS = [
    ("TEST-0001", "测试核心交换机", "网络设备", "H3C S5560X-30C", "核心机柜 A01"),
    ("TEST-0002", "测试文件服务器", "服务器", "Dell R740", "机柜 B03"),
    ("TEST-0003", "测试防火墙", "安全设备", "H3C SecPath F1000", "核心机柜 A02"),
    ("TEST-0004", "测试激光打印机", "办公设备", "HP LaserJet M404", ""),
    ("TEST-0005", "测试会议平板", "会议设备", "MAXHUB V6 65寸", ""),
    ("TEST-0006", "测试网络存储", "存储设备", "群晖 RS1221+", "机柜 B05"),
]


def fmt(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def location_of(room):
    loc = f"{room['building']}{room['floor']}层 {room['room_no']}室"
    if room["name"]:
        loc += f"（{room['name']}）"
    return loc


def actor_of(staff):
    roles = [r for r in (staff["roles"] or staff["role"]).split(",") if r]
    names = "、".join(ROLE_NAMES.get(r, r) for r in roles)
    return f"{staff['name']}（{names}）"


def make_signature(rng):
    from PIL import Image, ImageDraw

    w, h = 420, 150
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ink = (31, 41, 55, 255)
    amp = rng.uniform(26, 40)
    freq = rng.uniform(0.045, 0.07)
    phase = rng.uniform(0, math.pi)
    pts = []
    x = 24.0
    while x < w - 30:
        y = h / 2 + amp * math.sin(x * freq + phase) * (0.55 + 0.45 * math.sin(x * 0.013 + phase))
        pts.append((x, y))
        x += 3
    for i in range(1, len(pts)):
        d.line([pts[i - 1], pts[i]], fill=ink, width=rng.choice([3, 4, 4, 5]))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def make_photo(name, tint):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (800, 560), tint)
    d = ImageDraw.Draw(img)
    d.rectangle([40, 40, 760, 520], outline=(120, 145, 185), width=4)
    d.rectangle([90, 90, 380, 300], fill=(210, 222, 240))
    d.text((110, 120), "DEMO PHOTO", fill=(60, 80, 110))
    d.ellipse([520, 160, 680, 320], fill=(240, 150, 110))
    path = UPLOAD / f"{name}.jpg"
    img.save(path, quality=85)
    return f"/uploads/{MONTH}/{name}.jpg"


def clear_generated(conn):
    ids = [r["id"] for r in conn.execute("SELECT id FROM tickets WHERE code LIKE 'WO%'")]
    assets = conn.execute("SELECT COUNT(*) FROM assets WHERE code LIKE 'TEST-%'").fetchone()[0]
    if ids:
        marks = ",".join("?" * len(ids))
        logs = conn.execute(
            f"SELECT material_id, before_stock, after_stock FROM stock_logs WHERE ticket_id IN ({marks})",
            ids,
        ).fetchall()
        for row in logs:
            delta = row["after_stock"] - row["before_stock"]
            conn.execute(
                "UPDATE materials SET stock = ROUND(stock - ?, 3) WHERE id = ?",
                (delta, row["material_id"]),
            )
        for table in ("stock_logs", "ticket_materials", "ticket_logs", "transfers"):
            conn.execute(f"DELETE FROM {table} WHERE ticket_id IN ({marks})", ids)
        conn.execute(f"DELETE FROM tickets WHERE id IN ({marks})", ids)
    conn.execute("DELETE FROM assets WHERE code LIKE 'TEST-%'")
    return len(ids), assets


def seed_assets(conn, rooms, rng, now):
    ts = fmt(now)
    for idx, (code, name, category, model, rack) in enumerate(ASSETS):
        room = rooms[(idx * 3 + 1) % len(rooms)]
        install = now - timedelta(days=rng.randint(180, 900))
        warranty = install + timedelta(days=365 * 3)
        conn.execute(
            """INSERT INTO assets(code, name, category, brand_model, serial_no, room_id, location,
                   rack_position, install_date, status, network, mgmt_address, mgmt_user,
                   mgmt_password, mgmt_port, owner, vendor, warranty_until, note, active,
                   created_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)""",
            (
                code, name, category, model, f"SN{rng.randint(100000, 999999)}", room["id"],
                location_of(room), rack, install.strftime("%Y-%m-%d"), "在用", "内网",
                f"10.10.0.{20 + idx}", "admin", encrypt(conn, "Test@123"), "22", "信息科",
                "测试供应商", warranty.strftime("%Y-%m-%d"), "测试数据，可随时删除", ts, ts,
            ),
        )
    return len(ASSETS)


def build_times(created, status, rng, now):
    steps = []
    if status in ("accepted", "processing", "pending_confirm", "confirmed"):
        steps.append(("accepted", rng.randint(8, 35)))
    if status in ("processing", "pending_confirm", "confirmed"):
        steps.append(("started", rng.randint(5, 25)))
    if status in ("pending_confirm", "confirmed"):
        steps.append(("finished", rng.randint(40, 160)))
    if status == "confirmed":
        steps.append(("confirmed", rng.randint(20, 90)))
    total = sum(m for _, m in steps)
    limit = (now - created).total_seconds() / 60 - 3
    if total > limit > 0:
        k = limit / total
        steps = [(n, max(1, int(m * k))) for n, m in steps]
    out = {}
    cursor = created
    for name, minutes in steps:
        cursor = cursor + timedelta(minutes=minutes)
        out[name] = cursor
    return out


def main():
    rng = random.Random(20261210)
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    conn.execute("UPDATE rooms SET floor = rtrim(floor, '层') WHERE floor LIKE '%层'")
    removed_tickets, removed_assets = clear_generated(conn)

    fault_types = [r["name"] for r in conn.execute(
        "SELECT name FROM fault_types WHERE active=1 ORDER BY sort, id")]
    rooms = [dict(r) for r in conn.execute("SELECT * FROM rooms WHERE active=1 ORDER BY id")]
    staff = [dict(r) for r in conn.execute("SELECT * FROM staff WHERE active=1 ORDER BY id")]
    engineers = [s for s in staff if "engineer" in (s["roles"] or s["role"]).split(",")
                 and s["role"] != "admin"]
    dispatchers = [s for s in staff if s["role"] in ("admin", "dispatcher")]
    materials = [dict(r) for r in conn.execute(
        "SELECT * FROM materials WHERE active=1 AND stock >= 1 ORDER BY id")]

    now = datetime.now()
    asset_count = seed_assets(conn, rooms, rng, now)
    signatures = [make_signature(rng) for _ in range(6)]
    photos = [
        make_photo("demo-photo-a", (235, 241, 250)),
        make_photo("demo-photo-b", (240, 238, 228)),
        make_photo("demo-photo-c", (228, 242, 236)),
    ]

    seq = Counter()
    total = 0
    mat_idx = 0
    for status, ages in PLAN:
        for age in ages:
            idx = total
            fault_type = fault_types[idx % len(fault_types)]
            room = rooms[(idx * 5 + 2) % len(rooms)]
            contact_name, contact_phone = CONTACTS[idx % len(CONTACTS)]
            created = now - timedelta(minutes=age)
            day = created.strftime("%Y%m%d")
            seq[day] += 1
            code = f"WO{day}{seq[day]:03d}"

            device_list = DEVICES.get(fault_type, ["设备"])
            device = device_list[(idx // len(fault_types)) % len(device_list)]
            desc_list = DESCRIPTIONS.get(fault_type, ["设备异常"])
            description = desc_list[(idx // len(fault_types)) % len(desc_list)]
            expect_time = EXPECTS[idx % len(EXPECTS)]
            source = "phone" if idx % 7 == 0 else "qr"

            times = build_times(created, status, rng, now)
            accepted = times.get("accepted")
            started = times.get("started")
            finished = times.get("finished")
            confirmed = times.get("confirmed")

            assignee = engineers[idx % len(engineers)] if accepted else None
            dispatcher = dispatchers[idx % len(dispatchers)] if assignee else None

            cause = CAUSES.get(fault_type, "已排查定位") if finished else ""
            note = f"{cause}，测试正常" if finished else ""
            signature = signatures[idx % len(signatures)] if status == "confirmed" else ""
            rating = rng.choice([4, 5, 5, 5]) if status == "confirmed" else None
            comment = rng.choice(COMMENTS) if status == "confirmed" else ""
            photo_list = []
            if idx % 4 == 0:
                photo_list.append(photos[(idx // 4) % len(photos)])
            if idx % 11 == 0:
                photo_list.append(photos[(idx // 4 + 1) % len(photos)])
            if status == "cancelled":
                note = "报障人电话撤销：问题自行恢复"

            last_ts = confirmed or finished or started or accepted or created
            cur = conn.execute(
                """INSERT INTO tickets(code, room_id, location, device, fault_type, description,
                       contact_name, contact_phone, expect_time, source, photos, status,
                       dispatcher_id, assignee_id, accepted_at, started_at, finished_at,
                       confirm_at, rating, confirm_comment, signature, fault_cause, solve_note,
                       created_at, updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    code, room["id"], location_of(room), device, fault_type, description,
                    contact_name, contact_phone, expect_time, source, json.dumps(photo_list),
                    status, dispatcher["id"] if dispatcher else None,
                    assignee["id"] if assignee else None,
                    fmt(accepted) if accepted else None,
                    fmt(started) if started else None,
                    fmt(finished) if finished else None,
                    fmt(confirmed) if confirmed else None,
                    rating, comment, signature, cause, note,
                    fmt(created), fmt(last_ts),
                ),
            )
            tid = cur.lastrowid

            logs = [(f"报障人 {contact_name}", "提交报障", description, created)]
            if dispatcher and accepted:
                actor = actor_of(dispatcher)
                logs.append((actor, "受理工单", "", accepted))
                logs.append((actor, "指派处理人", assignee["name"], accepted))
            if assignee and started:
                logs.append((actor_of(assignee), "开始上门处理", "", started))
            if assignee and finished:
                logs.append((actor_of(assignee), "提交处理结果", note, finished))
            if confirmed:
                logs.append((f"报障人 {contact_name}", "签字确认完成", f"满意度 {rating} 星", confirmed))
            if status == "cancelled":
                logs.append((f"报障人 {contact_name}", "撤销报障", note, created + timedelta(minutes=12)))
            for actor, action, log_note, ts in logs:
                conn.execute(
                    "INSERT INTO ticket_logs(ticket_id, actor, action, note, created_at)"
                    " VALUES(?,?,?,?,?)",
                    (tid, actor, action, log_note, fmt(ts)),
                )

            if finished and materials and idx % 3 == 0:
                mat = materials[mat_idx % len(materials)]
                mat_idx += 1
                qty = 1
                before = mat["stock"]
                after = round(before - qty, 3)
                if after >= 0:
                    mat["stock"] = after
                    conn.execute("UPDATE materials SET stock=? WHERE id=?", (after, mat["id"]))
                    conn.execute(
                        "INSERT INTO stock_logs(material_id, kind, qty, before_stock, after_stock,"
                        " ticket_id, operator, note, created_at) VALUES(?,'out',?,?,?,?,?,?,?)",
                        (mat["id"], qty, before, after, tid, assignee["name"],
                         f"工单 {code} 维修领用", fmt(finished)),
                    )
                    conn.execute(
                        "INSERT INTO ticket_materials(ticket_id, material_id, material_name, spec,"
                        " unit, qty, created_at) VALUES(?,?,?,?,?,?,?)",
                        (tid, mat["id"], mat["name"], mat["spec"], mat["unit"], qty, fmt(finished)),
                    )
            total += 1

    conn.commit()

    status_count = dict(Counter(r["status"] for r in conn.execute("SELECT status FROM tickets")))
    type_count = dict(Counter(r["fault_type"] for r in conn.execute("SELECT fault_type FROM tickets")))
    hours = [
        (datetime.strptime(r["finished_at"], "%Y-%m-%d %H:%M:%S")
         - datetime.strptime(r["created_at"], "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600
        for r in conn.execute(
            "SELECT created_at, finished_at FROM tickets WHERE finished_at IS NOT NULL")
    ]
    print(f"已清理：{removed_tickets} 条旧工单、{removed_assets} 台测试设备")
    print(f"已生成：{total} 条工单、{asset_count} 台测试设备")
    print("按状态：", status_count)
    print("按类型：", type_count)
    if hours:
        print(f"平均处理时长：{sum(hours) / len(hours):.1f} 小时（{len(hours)} 单）")
    print("待确认工单（用手机号后四位查询即可签字确认）：")
    for r in conn.execute(
        "SELECT code, device, contact_name, contact_phone FROM tickets"
        " WHERE status='pending_confirm' ORDER BY id"
    ):
        print(f"  {r['code']}  {r['device']}  {r['contact_name']}  后四位 {r['contact_phone'][-4:]}")
    print("运维人员手机号：", ", ".join(f"{s['name']} {s['phone']}" for s in staff))
    conn.close()


if __name__ == "__main__":
    sys.exit(main())
