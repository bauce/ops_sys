"""数据库连接、多引擎兼容层与初始化（支持 SQLite / MySQL / MariaDB / PostgreSQL）。"""
import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, unquote, urlparse

from .test_mode import is_test_mode


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    ).hex()


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = os.environ.get("OPS_DB", str(DATA_DIR / "ops.db"))

DB_ENGINES = ("sqlite", "mysql", "mariadb", "postgresql")
ENGINE_ALIASES = {
    "sqlite": "sqlite",
    "sqlite3": "sqlite",
    "mysql": "mysql",
    "mariadb": "mariadb",
    "postgres": "postgresql",
    "postgresql": "postgresql",
    "pgsql": "postgresql",
    "pg": "postgresql",
}
DEFAULT_DB_PORTS = {"mysql": 3306, "mariadb": 3306, "postgresql": 5432}
AUTOINCREMENT_TABLES = {
    "staff", "reporters", "rooms", "tickets", "ticket_logs",
    "material_categories", "materials", "stock_logs", "ticket_materials",
    "fault_types", "devices", "transfers", "assets",
    "duty_weeks", "duty_adjustments", "custom_roles",
}

DEFAULT_FAULT_TYPES = [
    "网络无法访问",
    "电脑/终端故障",
    "打印机/复印机故障",
    "电话故障",
    "服务器/系统故障",
    "投影/会议设备故障",
    "门禁/监控故障",
    "软件使用问题",
    "其他",
]

DEFAULT_DEVICES = [
    "台式电脑",
    "笔记本电脑",
    "打印机",
    "复印机",
    "投影仪",
    "显示器",
    "网络交换机",
    "无线 AP",
    "路由器",
    "电话机",
    "门禁设备",
    "监控摄像头",
    "服务器",
    "UPS 电源",
]

DEFAULT_DEVICE_FAULTS = {
    "台式电脑": (
        "电脑/终端故障",
        ["开机无反应/无法开机", "开机黑屏/蓝屏", "系统卡顿/死机", "无法连接网络", "软件报错/无法打开", "键盘/鼠标无反应"],
    ),
    "笔记本电脑": (
        "电脑/终端故障",
        ["无法开机/充不进电", "屏幕黑屏/花屏", "Wi-Fi 无法连接", "系统卡顿/蓝屏", "外接显示器/投影无信号", "键盘/触控板失灵"],
    ),
    "打印机": (
        "打印机/复印机故障",
        ["卡纸", "无法打印/脱机", "打印模糊/有黑线", "缺粉/缺墨提示", "驱动异常/连不上电脑"],
    ),
    "复印机": (
        "打印机/复印机故障",
        ["卡纸", "无法复印/扫描", "复印字迹模糊/有黑道", "提示缺粉/故障代码", "无法连接网络打印"],
    ),
    "投影仪": (
        "投影/会议设备故障",
        ["无信号/投屏失败", "画面模糊/偏色", "无法开机/自动关机", "灯泡告警/亮度过低", "遥控器失灵"],
    ),
    "显示器": (
        "电脑/终端故障",
        ["无信号/黑屏", "花屏/闪屏", "电源灯不亮", "画面偏色/有亮线"],
    ),
    "网络交换机": (
        "网络无法访问",
        ["端口指示灯不亮", "所连区域断网", "设备掉电/告警红灯", "网速异常缓慢"],
    ),
    "无线 AP": (
        "网络无法访问",
        ["搜不到 Wi-Fi 信号", "连上 Wi-Fi 无法上网", "信号频繁掉线", "指示灯异常/离线"],
    ),
    "路由器": (
        "网络无法访问",
        ["外网中断/无法上网", "Wi-Fi 掉线/连不上", "设备死机/发热严重", "网口故障"],
    ),
    "电话机": (
        "电话故障",
        ["无拨号音/听不到声音", "外线打不进来/打不出去", "通话杂音/断断续续", "按键/屏幕失灵"],
    ),
    "门禁设备": (
        "门禁/监控故障",
        ["刷卡/人脸识别无反应", "门锁无法打开/无法锁闭", "出门按钮失灵", "设备断电/离线"],
    ),
    "监控摄像头": (
        "门禁/监控故障",
        ["画面黑屏/离线", "画面模糊/角度偏移", "录像无法回放", "夜视/红外异常"],
    ),
    "服务器": (
        "服务器/系统故障",
        ["业务系统无法访问/报错", "服务器死机/重启", "硬盘告警/指示灯红灯", "远程管理口无法登录"],
    ),
    "UPS 电源": (
        "其他",
        ["电池告警/蜂鸣异响", "市电切换异常/无法供电", "面板故障报错", "设备无法开机"],
    ),
}

DEFAULT_DEVICE_FAULT_TYPES = {
    "台式电脑": ["电脑/终端故障", "软件使用问题", "网络无法访问"],
    "笔记本电脑": ["电脑/终端故障", "网络无法访问", "软件使用问题"],
    "打印机": ["打印机/复印机故障", "网络无法访问"],
    "复印机": ["打印机/复印机故障", "网络无法访问"],
    "投影仪": ["投影/会议设备故障"],
    "显示器": ["电脑/终端故障"],
    "网络交换机": ["网络无法访问"],
    "无线 AP": ["网络无法访问"],
    "路由器": ["网络无法访问"],
    "电话机": ["电话故障"],
    "门禁设备": ["门禁/监控故障"],
    "监控摄像头": ["门禁/监控故障", "网络无法访问"],
    "服务器": ["服务器/系统故障", "网络无法访问", "软件使用问题"],
    "UPS 电源": ["其他"],
}

DEFAULT_CATEGORIES = [
    # (名称, 编号前缀, 排序)
    ("线材", "XC", 1),
    ("设备", "SB", 2),
    ("其它", "QT", 3),
]

_INSERT_RE = re.compile(r"^\s*INSERT\s+INTO\s+`?([a-zA-Z_][a-zA-Z0-9_]*)`?", re.I)


def config_file_path() -> Path:
    custom = os.environ.get("OPS_DB_CONFIG", "").strip()
    if custom:
        return Path(custom)
    return DATA_DIR / "db_config.json"


def _default_sqlite_path() -> str:
    return os.environ.get("OPS_DB", str(DATA_DIR / "ops.db"))


def _truthy(val: Any) -> bool:
    return str(val or "").strip().lower() in ("1", "true", "yes", "on", "require", "required")


def dialect_for(engine: str) -> str:
    eng = ENGINE_ALIASES.get(str(engine or "sqlite").strip().lower(), "sqlite")
    if eng in ("mysql", "mariadb"):
        return "mysql"
    if eng == "postgresql":
        return "postgresql"
    return "sqlite"


def parse_db_url(url: str) -> dict:
    raw = (url or "").strip()
    if not raw:
        raise ValueError("数据库连接地址不能为空")
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").split("+", 1)[0].lower()
    if scheme not in ENGINE_ALIASES:
        raise ValueError(f"不支持的数据库协议：{scheme}")
    engine = ENGINE_ALIASES[scheme]
    if engine == "sqlite":
        path = parsed.path or ""
        if raw.startswith("sqlite:////"):
            path = "/" + path.lstrip("/")
        elif raw.startswith("sqlite:///"):
            path = path[1:] if (len(path) >= 3 and path[2] == ":") else path
        if not path:
            path = _default_sqlite_path()
        return {
            "engine": "sqlite",
            "path": unquote(path),
            "host": "",
            "port": 0,
            "user": "",
            "password": "",
            "database": "",
            "ssl": False,
            "charset": "utf8mb4",
        }
    qs = parse_qs(parsed.query)
    ssl_flag = False
    for k in ("ssl", "sslmode"):
        if k in qs and qs[k]:
            v = qs[k][0].strip().lower()
            if v in ("1", "true", "yes", "require", "verify-ca", "verify-full"):
                ssl_flag = True
    charset = (qs.get("charset") or ["utf8mb4"])[0] or "utf8mb4"
    return {
        "engine": engine,
        "path": "",
        "host": parsed.hostname or "",
        "port": parsed.port or DEFAULT_DB_PORTS[engine],
        "user": unquote(parsed.username or ""),
        "password": unquote(parsed.password or ""),
        "database": unquote((parsed.path or "").lstrip("/")),
        "ssl": ssl_flag,
        "charset": charset,
    }


def load_db_config() -> dict:
    env_url = os.environ.get("OPS_DB_URL", "").strip() or os.environ.get("DATABASE_URL", "").strip()
    if env_url:
        cfg = parse_db_url(env_url)
        cfg["source"] = "env"
        return cfg

    env_type = os.environ.get("OPS_DB_TYPE", "").strip().lower()
    env_host = os.environ.get("OPS_DB_HOST", "").strip()
    if env_type and env_type not in ENGINE_ALIASES:
        raise ValueError("OPS_DB_TYPE 不支持该数据库类型")
    if (env_type and ENGINE_ALIASES[env_type] != "sqlite") or env_host:
        eng = ENGINE_ALIASES.get(env_type or "mysql", "mysql")
        if eng == "sqlite":
            eng = "mysql"
        port_raw = os.environ.get("OPS_DB_PORT", "").strip()
        if not env_host or not os.environ.get("OPS_DB_NAME", "").strip():
            raise ValueError("请配置 OPS_DB_HOST 和 OPS_DB_NAME")
        if port_raw and (not port_raw.isdigit() or not 1 <= int(port_raw) <= 65535):
            raise ValueError("OPS_DB_PORT 必须为 1 到 65535")
        return {
            "engine": eng,
            "path": "",
            "host": env_host,
            "port": int(port_raw) if port_raw.isdigit() else DEFAULT_DB_PORTS[eng],
            "user": os.environ.get("OPS_DB_USER", "").strip(),
            "password": os.environ.get("OPS_DB_PASSWORD", ""),
            "database": os.environ.get("OPS_DB_NAME", "").strip(),
            "ssl": _truthy(os.environ.get("OPS_DB_SSL", "")),
            "charset": "utf8mb4",
            "source": "env",
        }

    cfg_path = config_file_path()
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                eng = ENGINE_ALIASES.get(str(data.get("engine") or "sqlite").strip().lower(), "sqlite")
                if eng == "sqlite":
                    return {
                        "engine": "sqlite",
                        "path": str(data.get("path") or _default_sqlite_path()),
                        "host": "",
                        "port": 0,
                        "user": "",
                        "password": "",
                        "database": "",
                        "ssl": False,
                        "charset": "utf8mb4",
                        "source": "file",
                    }
                return {
                    "engine": eng,
                    "path": "",
                    "host": str(data.get("host") or ""),
                    "port": int(data.get("port") or DEFAULT_DB_PORTS[eng]),
                    "user": str(data.get("user") or ""),
                    "password": str(data.get("password") or ""),
                    "database": str(data.get("database") or ""),
                    "ssl": _truthy(data.get("ssl")),
                    "charset": str(data.get("charset") or "utf8mb4"),
                    "source": "file",
                }
        except Exception:
            pass

    return {
        "engine": "sqlite",
        "path": _default_sqlite_path(),
        "host": "",
        "port": 0,
        "user": "",
        "password": "",
        "database": "",
        "ssl": False,
        "charset": "utf8mb4",
        "source": "env" if os.environ.get("OPS_DB") else "default",
    }


def normalize_db_config(raw: dict, existing: Optional[dict] = None) -> dict:
    raw_eng = str(raw.get("engine") or "sqlite").strip().lower()
    if raw_eng not in ENGINE_ALIASES:
        raise ValueError("数据库类型不支持，仅支持 SQLite / MySQL / MariaDB / PostgreSQL")
    engine = ENGINE_ALIASES[raw_eng]
    if engine == "sqlite":
        path = str(raw.get("path") or "").strip() or _default_sqlite_path()
        return {
            "engine": "sqlite",
            "path": path,
            "host": "",
            "port": 0,
            "user": "",
            "password": "",
            "database": "",
            "ssl": False,
            "charset": "utf8mb4",
        }
    host = str(raw.get("host") or "").strip()
    user = str(raw.get("user") or "").strip()
    database = str(raw.get("database") or "").strip()
    if not host:
        raise ValueError("请填写数据库主机地址")
    if not database:
        raise ValueError("请填写数据库名称")
    if not user:
        raise ValueError("请填写数据库用户名")
    port_raw = raw.get("port")
    if port_raw in (None, ""):
        port = DEFAULT_DB_PORTS[engine]
    else:
        try:
            port = int(port_raw)
        except (TypeError, ValueError):
            raise ValueError("数据库端口必须是数字")
        if not (1 <= port <= 65535):
            raise ValueError("数据库端口范围应为 1 ~ 65535")
    password = str(raw.get("password") or "")
    if not password and existing and existing.get("engine") == engine:
        if existing.get("host") == host and existing.get("user") == user:
            password = str(existing.get("password") or "")
    charset = str(raw.get("charset") or "utf8mb4").strip() or "utf8mb4"
    return {
        "engine": engine,
        "path": "",
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "database": database,
        "ssl": _truthy(raw.get("ssl")),
        "charset": charset,
    }


def save_db_config(cfg: dict) -> dict:
    clean = {k: v for k, v in cfg.items() if k != "source"}
    path = config_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return load_db_config()


def reset_db_config() -> dict:
    path = config_file_path()
    if path.exists():
        path.unlink()
    return load_db_config()


def db_env_managed() -> bool:
    return any(os.environ.get(key, "").strip() for key in ("OPS_DB_URL", "DATABASE_URL", "OPS_DB_HOST"))


def public_db_config(cfg: dict) -> dict:
    eng = cfg.get("engine", "sqlite")
    if eng == "sqlite":
        summary = f"SQLite · {cfg.get('path') or _default_sqlite_path()}"
    else:
        label = {"mysql": "MySQL", "mariadb": "MariaDB", "postgresql": "PostgreSQL"}.get(eng, eng)
        summary = f"{label} · {cfg.get('host')}:{cfg.get('port')}/{cfg.get('database')}"
    return {
        "engine": eng,
        "path": cfg.get("path", ""),
        "host": cfg.get("host", ""),
        "port": cfg.get("port", 0) or DEFAULT_DB_PORTS.get(eng, 0),
        "user": cfg.get("user", ""),
        "database": cfg.get("database", ""),
        "ssl": bool(cfg.get("ssl", False)),
        "charset": cfg.get("charset", "utf8mb4"),
        "password_set": bool(cfg.get("password")),
        "env_managed": db_env_managed(),
        "source": cfg.get("source", "default"),
        "summary": summary,
    }


def available_drivers() -> dict:
    has_mysql = False
    has_pg = False
    try:
        import pymysql  # noqa: F401
        has_mysql = True
    except ImportError:
        pass
    try:
        import psycopg2  # noqa: F401
        has_pg = True
    except ImportError:
        pass
    return {
        "sqlite": True,
        "mysql": has_mysql,
        "mariadb": has_mysql,
        "postgresql": has_pg,
    }


class CompatRow(dict):
    """同时支持 row['col'] 与 row[0] 访问的行对象，兼容 sqlite3.Row。"""

    def __init__(self, columns, values):
        self._values = tuple(values)
        super().__init__(zip(columns, self._values))

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def translate_sql(sql: str, dialect: str, has_params: bool = True) -> str:
    """将 SQLite 风格占位符 `?` 转换为 MySQL/PostgreSQL `%s`，并正确转义字面 `%`。"""
    if dialect == "sqlite" or not has_params:
        return sql
    out = []
    in_single = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
        elif ch == "%":
            out.append("%%")
        elif ch == "?" and not in_single:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class CompatCursor:
    def __init__(self, raw_cursor, dialect: str, forced_lastrowid: Any = None):
        self._raw = raw_cursor
        self._dialect = dialect
        self._forced_lastrowid = forced_lastrowid
        self._cols = [d[0] for d in raw_cursor.description] if getattr(raw_cursor, "description", None) else None

    @property
    def lastrowid(self):
        if self._forced_lastrowid is not None:
            return self._forced_lastrowid
        return getattr(self._raw, "lastrowid", None)

    @property
    def rowcount(self):
        return getattr(self._raw, "rowcount", -1)

    def _wrap(self, row):
        if row is None:
            return None
        if self._dialect == "sqlite":
            return row
        if isinstance(row, CompatRow):
            return row
        return CompatRow(self._cols or [], row)

    def fetchone(self):
        if self._forced_lastrowid is not None:
            return None
        return self._wrap(self._raw.fetchone())

    def fetchall(self):
        if self._forced_lastrowid is not None:
            return []
        return [self._wrap(r) for r in self._raw.fetchall()]

    def __iter__(self):
        if self._forced_lastrowid is not None:
            return
        while True:
            row = self.fetchone()
            if row is None:
                break
            yield row


class CompatConnection:
    def __init__(self, raw_conn, engine: str, dialect: str):
        self._raw = raw_conn
        self.engine = engine
        self.dialect = dialect

    def execute(self, sql: str, params=()) -> CompatCursor:
        if self.dialect == "sqlite":
            return CompatCursor(self._raw.execute(sql, params), "sqlite")

        has_params = bool(params)
        q = translate_sql(sql, self.dialect, has_params=has_params)
        forced_id = None
        append_returning = False
        if self.dialect == "postgresql":
            m = _INSERT_RE.match(q)
            if m and m.group(1).lower() in AUTOINCREMENT_TABLES and "RETURNING" not in q.upper():
                q = q.rstrip().rstrip(";") + " RETURNING id"
                append_returning = True

        cur = self._raw.cursor()
        if has_params:
            cur.execute(q, tuple(params))
        else:
            cur.execute(q)
        if append_returning:
            row = cur.fetchone()
            forced_id = row[0] if row else None
        return CompatCursor(cur, self.dialect, forced_lastrowid=forced_id)

    def commit(self) -> None:
        self._raw.commit()

    def rollback(self) -> None:
        self._raw.rollback()

    def close(self) -> None:
        self._raw.close()


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def connect(cfg: Optional[dict] = None) -> CompatConnection:
    cfg = cfg or load_db_config()
    eng = ENGINE_ALIASES.get(str(cfg.get("engine") or "sqlite").strip().lower(), "sqlite")
    dialect = dialect_for(eng)

    if dialect == "sqlite":
        path = Path(cfg.get("path") or _default_sqlite_path())
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = sqlite3.connect(str(path), timeout=15, check_same_thread=False)
        raw.row_factory = sqlite3.Row
        raw.execute("PRAGMA foreign_keys = ON")
        raw.execute("PRAGMA journal_mode = WAL")
        return CompatConnection(raw, "sqlite", "sqlite")

    if dialect == "mysql":
        try:
            import pymysql
        except ImportError as exc:
            raise RuntimeError("未安装 MySQL/MariaDB 驱动 PyMySQL，请执行 pip install PyMySQL") from exc
        kwargs = {
            "host": cfg["host"],
            "port": int(cfg.get("port") or DEFAULT_DB_PORTS[eng]),
            "user": cfg["user"],
            "password": cfg.get("password") or "",
            "database": cfg["database"],
            "charset": cfg.get("charset") or "utf8mb4",
            "connect_timeout": 8,
            "autocommit": False,
        }
        if cfg.get("ssl"):
            kwargs["ssl"] = {}
        raw = pymysql.connect(**kwargs)
        return CompatConnection(raw, eng, "mysql")

    try:
        import psycopg2
    except ImportError as exc:
        raise RuntimeError("未安装 PostgreSQL 驱动 psycopg2-binary，请执行 pip install psycopg2-binary") from exc
    kwargs = {
        "host": cfg["host"],
        "port": int(cfg.get("port") or DEFAULT_DB_PORTS["postgresql"]),
        "user": cfg["user"],
        "password": cfg.get("password") or "",
        "dbname": cfg["database"],
        "connect_timeout": 8,
    }
    if cfg.get("ssl"):
        kwargs["sslmode"] = "require"
    raw = psycopg2.connect(**kwargs)
    return CompatConnection(raw, "postgresql", "postgresql")


def test_connection(cfg: dict) -> dict:
    conn = connect(cfg)
    try:
        conn.execute("SELECT 1")
        if conn.dialect == "sqlite":
            ver = conn.execute("SELECT sqlite_version()").fetchone()[0]
        elif conn.dialect == "mysql":
            ver = conn.execute("SELECT VERSION()").fetchone()[0]
        else:
            ver = conn.execute("SELECT version()").fetchone()[0]
        return {"ok": True, "engine": conn.engine, "version": str(ver)}
    finally:
        conn.close()


def get_db():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


# ---------------- 跨引擎 settings 读写助手 ----------------

def _key_col(conn: CompatConnection) -> str:
    return "`key`" if getattr(conn, "dialect", "sqlite") == "mysql" else "key"


def get_setting(conn: CompatConnection, key: str, default: str = "") -> str:
    kc = _key_col(conn)
    row = conn.execute(f"SELECT value FROM settings WHERE {kc} = ?", (key,)).fetchone()
    if row is None or row["value"] is None:
        return default
    return str(row["value"])


def setting_exists(conn: CompatConnection, key: str) -> bool:
    kc = _key_col(conn)
    return conn.execute(f"SELECT 1 FROM settings WHERE {kc} = ?", (key,)).fetchone() is not None


def set_setting(conn: CompatConnection, key: str, value: str) -> None:
    kc = _key_col(conn)
    if setting_exists(conn, key):
        conn.execute(f"UPDATE settings SET value = ? WHERE {kc} = ?", (str(value), key))
    else:
        conn.execute(f"INSERT INTO settings({kc}, value) VALUES(?, ?)", (key, str(value)))


def init_setting(conn: CompatConnection, key: str, value: str) -> None:
    kc = _key_col(conn)
    if not setting_exists(conn, key):
        conn.execute(f"INSERT INTO settings({kc}, value) VALUES(?, ?)", (key, str(value)))


def delete_setting(conn: CompatConnection, key: str) -> None:
    kc = _key_col(conn)
    conn.execute(f"DELETE FROM settings WHERE {kc} = ?", (key,))


def get_settings_by_prefix(conn: CompatConnection, prefixes) -> dict:
    kc = _key_col(conn)
    conds = " OR ".join(f"{kc} LIKE ?" for _ in prefixes)
    params = [f"{p}%" for p in prefixes]
    rows = conn.execute(f"SELECT {kc} AS k, value FROM settings WHERE {conds}", params).fetchall()
    return {r["k"]: r["value"] for r in rows}


# ---------------- 多引擎 DDL 与迁移 ----------------

def _schema_statements(dialect: str) -> list:
    if dialect == "mysql":
        return [
            """CREATE TABLE IF NOT EXISTS staff (
                id INT AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(191) NOT NULL UNIQUE,
                name VARCHAR(191) NOT NULL,
                role VARCHAR(32) NOT NULL,
                roles VARCHAR(255) DEFAULT '',
                custom_role_ids VARCHAR(255) DEFAULT '',
                phone VARCHAR(64) DEFAULT '',
                email VARCHAR(191) DEFAULT '',
                pwd_hash VARCHAR(255) NOT NULL,
                pwd_salt VARCHAR(255) NOT NULL,
                active INT NOT NULL DEFAULT 1,
                created_at VARCHAR(32) NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS sessions (
                token_hash VARCHAR(191) PRIMARY KEY,
                staff_id INT NOT NULL,
                created_at VARCHAR(32) NOT NULL,
                expires_at VARCHAR(32) NOT NULL,
                FOREIGN KEY (staff_id) REFERENCES staff(id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS reporters (
                id INT AUTO_INCREMENT PRIMARY KEY,
                token_hash VARCHAR(191) NOT NULL UNIQUE,
                name VARCHAR(191) DEFAULT '',
                phone VARCHAR(64) DEFAULT '',
                created_at VARCHAR(32) NOT NULL,
                last_seen VARCHAR(32) NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS rooms (
                id INT AUTO_INCREMENT PRIMARY KEY,
                building VARCHAR(100) NOT NULL,
                floor VARCHAR(50) NOT NULL,
                room_no VARCHAR(64) NOT NULL,
                name VARCHAR(191) DEFAULT '',
                qr_code VARCHAR(191) NOT NULL UNIQUE,
                note LONGTEXT,
                importance VARCHAR(32) DEFAULT '普通',
                active INT NOT NULL DEFAULT 1,
                created_at VARCHAR(32) NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS assets (
                id INT AUTO_INCREMENT PRIMARY KEY,
                code VARCHAR(191) NOT NULL UNIQUE,
                name VARCHAR(255) NOT NULL,
                category VARCHAR(100) DEFAULT '',
                brand_model VARCHAR(255) DEFAULT '',
                serial_no VARCHAR(191) DEFAULT '',
                room_id INT NULL,
                location VARCHAR(255) DEFAULT '',
                rack_position VARCHAR(191) DEFAULT '',
                install_date VARCHAR(32) DEFAULT '',
                status VARCHAR(32) DEFAULT '在用',
                network VARCHAR(255) DEFAULT '',
                mgmt_address VARCHAR(255) DEFAULT '',
                mgmt_user VARCHAR(191) DEFAULT '',
                mgmt_password LONGTEXT,
                mgmt_port VARCHAR(32) DEFAULT '',
                owner VARCHAR(100) DEFAULT '',
                vendor VARCHAR(191) DEFAULT '',
                warranty_until VARCHAR(32) DEFAULT '',
                note LONGTEXT,
                active INT NOT NULL DEFAULT 1,
                created_at VARCHAR(32) NOT NULL,
                updated_at VARCHAR(32) NOT NULL,
                INDEX idx_assets_category (category),
                INDEX idx_assets_room (room_id),
                FOREIGN KEY (room_id) REFERENCES rooms(id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS tickets (
                id INT AUTO_INCREMENT PRIMARY KEY,
                code VARCHAR(191) NOT NULL UNIQUE,
                room_id INT NULL,
                location VARCHAR(255) NOT NULL,
                device VARCHAR(255) NOT NULL,
                fault_type VARCHAR(100) NOT NULL,
                description LONGTEXT,
                contact_name VARCHAR(100) NOT NULL,
                contact_phone VARCHAR(64) NOT NULL,
                expect_time VARCHAR(100) DEFAULT '',
                source VARCHAR(32) DEFAULT 'qr',
                photos LONGTEXT,
                videos LONGTEXT,
                asset_id INT NULL,
                reporter_id INT NULL,
                status VARCHAR(32) NOT NULL DEFAULT 'pending',
                dispatcher_id INT NULL,
                assignee_id INT NULL,
                accepted_at VARCHAR(32) NULL,
                started_at VARCHAR(32) NULL,
                finished_at VARCHAR(32) NULL,
                confirm_at VARCHAR(32) NULL,
                rating INT NULL,
                confirm_comment LONGTEXT,
                signature LONGTEXT,
                fault_cause LONGTEXT,
                solve_note LONGTEXT,
                final_fault_type VARCHAR(100) DEFAULT '',
                solve_photos LONGTEXT,
                extra_materials LONGTEXT,
                created_at VARCHAR(32) NOT NULL,
                updated_at VARCHAR(32) NOT NULL,
                INDEX idx_tickets_status (status),
                INDEX idx_tickets_reporter (reporter_id),
                INDEX idx_tickets_room (room_id),
                INDEX idx_tickets_assignee (assignee_id),
                INDEX idx_tickets_phone (contact_phone),
                INDEX idx_tickets_asset (asset_id),
                FOREIGN KEY (room_id) REFERENCES rooms(id),
                FOREIGN KEY (reporter_id) REFERENCES reporters(id),
                FOREIGN KEY (dispatcher_id) REFERENCES staff(id),
                FOREIGN KEY (assignee_id) REFERENCES staff(id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS ticket_logs (
                id INT AUTO_INCREMENT PRIMARY KEY,
                ticket_id INT NOT NULL,
                actor VARCHAR(191) NOT NULL,
                action VARCHAR(191) NOT NULL,
                note LONGTEXT,
                created_at VARCHAR(32) NOT NULL,
                INDEX idx_logs_ticket (ticket_id),
                FOREIGN KEY (ticket_id) REFERENCES tickets(id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS material_categories (
                id INT AUTO_INCREMENT PRIMARY KEY,
                name VARCHAR(191) NOT NULL UNIQUE,
                prefix VARCHAR(32) NOT NULL UNIQUE,
                sort INT NOT NULL DEFAULT 0,
                active INT NOT NULL DEFAULT 1
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS materials (
                id INT AUTO_INCREMENT PRIMARY KEY,
                code VARCHAR(191) NOT NULL UNIQUE,
                name VARCHAR(255) NOT NULL,
                category VARCHAR(100) DEFAULT '',
                category_id INT NULL,
                spec VARCHAR(255) DEFAULT '',
                unit VARCHAR(32) DEFAULT '个',
                measure_mode VARCHAR(32) DEFAULT 'quantity',
                stock DOUBLE NOT NULL DEFAULT 0,
                warn_stock DOUBLE NOT NULL DEFAULT 0,
                location VARCHAR(255) DEFAULT '',
                unit_price DOUBLE DEFAULT 0,
                remark LONGTEXT,
                active INT NOT NULL DEFAULT 1,
                created_at VARCHAR(32) NOT NULL,
                updated_at VARCHAR(32) NOT NULL,
                FOREIGN KEY (category_id) REFERENCES material_categories(id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS stock_logs (
                id INT AUTO_INCREMENT PRIMARY KEY,
                material_id INT NOT NULL,
                kind VARCHAR(16) NOT NULL,
                qty DOUBLE NOT NULL,
                before_stock DOUBLE NOT NULL,
                after_stock DOUBLE NOT NULL,
                ticket_id INT NULL,
                operator VARCHAR(191) NOT NULL,
                note LONGTEXT,
                created_at VARCHAR(32) NOT NULL,
                INDEX idx_stock_material (material_id),
                FOREIGN KEY (material_id) REFERENCES materials(id),
                FOREIGN KEY (ticket_id) REFERENCES tickets(id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS ticket_materials (
                id INT AUTO_INCREMENT PRIMARY KEY,
                ticket_id INT NOT NULL,
                material_id INT NOT NULL,
                material_name VARCHAR(255) NOT NULL,
                spec VARCHAR(255) DEFAULT '',
                unit VARCHAR(32) DEFAULT '',
                qty DOUBLE NOT NULL,
                created_at VARCHAR(32) NOT NULL,
                INDEX idx_tm_ticket (ticket_id),
                FOREIGN KEY (ticket_id) REFERENCES tickets(id) ON DELETE CASCADE,
                FOREIGN KEY (material_id) REFERENCES materials(id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS fault_types (
                id INT AUTO_INCREMENT PRIMARY KEY,
                name VARCHAR(191) NOT NULL UNIQUE,
                sort INT NOT NULL DEFAULT 0,
                active INT NOT NULL DEFAULT 1
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS devices (
                id INT AUTO_INCREMENT PRIMARY KEY,
                name VARCHAR(191) NOT NULL UNIQUE,
                sort INT NOT NULL DEFAULT 0,
                active INT NOT NULL DEFAULT 1,
                common_faults LONGTEXT,
                default_fault_type VARCHAR(191) DEFAULT '',
                fault_types LONGTEXT
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS transfers (
                id INT AUTO_INCREMENT PRIMARY KEY,
                ticket_id INT NOT NULL,
                from_staff_id INT NOT NULL,
                to_staff_id INT NOT NULL,
                status VARCHAR(32) NOT NULL DEFAULT 'pending',
                note LONGTEXT,
                created_at VARCHAR(32) NOT NULL,
                resolved_at VARCHAR(32) NULL,
                INDEX idx_transfers_ticket (ticket_id),
                INDEX idx_transfers_to (to_staff_id, status),
                FOREIGN KEY (ticket_id) REFERENCES tickets(id) ON DELETE CASCADE,
                FOREIGN KEY (from_staff_id) REFERENCES staff(id),
                FOREIGN KEY (to_staff_id) REFERENCES staff(id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS duty_weeks (
                id INT AUTO_INCREMENT PRIMARY KEY,
                week_start VARCHAR(32) NOT NULL UNIQUE,
                staff_ids LONGTEXT,
                note LONGTEXT,
                created_by INT NULL,
                created_at VARCHAR(32) NOT NULL,
                FOREIGN KEY (created_by) REFERENCES staff(id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS duty_adjustments (
                id INT AUTO_INCREMENT PRIMARY KEY,
                week_start VARCHAR(32) NOT NULL,
                adjust_date VARCHAR(32) NOT NULL,
                start_time VARCHAR(16) NOT NULL,
                end_time VARCHAR(16) NOT NULL,
                staff_ids LONGTEXT,
                note LONGTEXT,
                created_by INT NULL,
                created_at VARCHAR(32) NOT NULL,
                INDEX idx_adjust_week (week_start),
                INDEX idx_adjust_date (adjust_date),
                FOREIGN KEY (created_by) REFERENCES staff(id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS custom_roles (
                id INT AUTO_INCREMENT PRIMARY KEY,
                name VARCHAR(191) NOT NULL UNIQUE,
                permissions LONGTEXT,
                active INT DEFAULT 1,
                created_at VARCHAR(32) NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS settings (
                `key` VARCHAR(120) PRIMARY KEY,
                `value` LONGTEXT
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
        ]

    if dialect == "postgresql":
        return [
            """CREATE TABLE IF NOT EXISTS staff (
                id SERIAL PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('admin', 'dispatcher', 'engineer')),
                roles TEXT DEFAULT '',
                custom_role_ids TEXT DEFAULT '',
                phone TEXT DEFAULT '',
                email TEXT DEFAULT '',
                pwd_hash TEXT NOT NULL,
                pwd_salt TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                staff_id INTEGER NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS reporters (
                id SERIAL PRIMARY KEY,
                token_hash TEXT NOT NULL UNIQUE,
                name TEXT DEFAULT '',
                phone TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                last_seen TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS rooms (
                id SERIAL PRIMARY KEY,
                building TEXT NOT NULL,
                floor TEXT NOT NULL,
                room_no TEXT NOT NULL,
                name TEXT DEFAULT '',
                qr_code TEXT NOT NULL UNIQUE,
                note TEXT DEFAULT '',
                importance TEXT DEFAULT '普通',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS assets (
                id SERIAL PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                category TEXT DEFAULT '',
                brand_model TEXT DEFAULT '',
                serial_no TEXT DEFAULT '',
                room_id INTEGER REFERENCES rooms(id),
                location TEXT DEFAULT '',
                rack_position TEXT DEFAULT '',
                install_date TEXT DEFAULT '',
                status TEXT DEFAULT '在用',
                network TEXT DEFAULT '',
                mgmt_address TEXT DEFAULT '',
                mgmt_user TEXT DEFAULT '',
                mgmt_password TEXT DEFAULT '',
                mgmt_port TEXT DEFAULT '',
                owner TEXT DEFAULT '',
                vendor TEXT DEFAULT '',
                warranty_until TEXT DEFAULT '',
                note TEXT DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_assets_category ON assets(category)",
            "CREATE INDEX IF NOT EXISTS idx_assets_room ON assets(room_id)",
            """CREATE TABLE IF NOT EXISTS tickets (
                id SERIAL PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                room_id INTEGER REFERENCES rooms(id),
                location TEXT NOT NULL,
                device TEXT NOT NULL,
                fault_type TEXT NOT NULL,
                description TEXT DEFAULT '',
                contact_name TEXT NOT NULL,
                contact_phone TEXT NOT NULL,
                expect_time TEXT DEFAULT '',
                source TEXT DEFAULT 'qr',
                photos TEXT DEFAULT '[]',
                videos TEXT DEFAULT '[]',
                asset_id INTEGER REFERENCES assets(id),
                reporter_id INTEGER REFERENCES reporters(id),
                status TEXT NOT NULL DEFAULT 'pending',
                dispatcher_id INTEGER REFERENCES staff(id),
                assignee_id INTEGER REFERENCES staff(id),
                accepted_at TEXT,
                started_at TEXT,
                finished_at TEXT,
                confirm_at TEXT,
                rating INTEGER,
                confirm_comment TEXT DEFAULT '',
                signature TEXT DEFAULT '',
                fault_cause TEXT DEFAULT '',
                solve_note TEXT DEFAULT '',
                final_fault_type TEXT DEFAULT '',
                solve_photos TEXT DEFAULT '[]',
                extra_materials TEXT DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status)",
            "CREATE INDEX IF NOT EXISTS idx_tickets_reporter ON tickets(reporter_id)",
            "CREATE INDEX IF NOT EXISTS idx_tickets_room ON tickets(room_id)",
            "CREATE INDEX IF NOT EXISTS idx_tickets_assignee ON tickets(assignee_id)",
            "CREATE INDEX IF NOT EXISTS idx_tickets_phone ON tickets(contact_phone)",
            """CREATE TABLE IF NOT EXISTS ticket_logs (
                id SERIAL PRIMARY KEY,
                ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                note TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_logs_ticket ON ticket_logs(ticket_id)",
            """CREATE TABLE IF NOT EXISTS material_categories (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                prefix TEXT NOT NULL UNIQUE,
                sort INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1
            )""",
            """CREATE TABLE IF NOT EXISTS materials (
                id SERIAL PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                category TEXT DEFAULT '',
                category_id INTEGER REFERENCES material_categories(id),
                spec TEXT DEFAULT '',
                unit TEXT DEFAULT '个',
                measure_mode TEXT DEFAULT 'quantity',
                stock DOUBLE PRECISION NOT NULL DEFAULT 0,
                warn_stock DOUBLE PRECISION NOT NULL DEFAULT 0,
                location TEXT DEFAULT '',
                unit_price DOUBLE PRECISION DEFAULT 0,
                remark TEXT DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS stock_logs (
                id SERIAL PRIMARY KEY,
                material_id INTEGER NOT NULL REFERENCES materials(id),
                kind TEXT NOT NULL CHECK (kind IN ('in', 'out', 'adjust')),
                qty DOUBLE PRECISION NOT NULL,
                before_stock DOUBLE PRECISION NOT NULL,
                after_stock DOUBLE PRECISION NOT NULL,
                ticket_id INTEGER REFERENCES tickets(id),
                operator TEXT NOT NULL,
                note TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_stock_material ON stock_logs(material_id)",
            """CREATE TABLE IF NOT EXISTS ticket_materials (
                id SERIAL PRIMARY KEY,
                ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
                material_id INTEGER NOT NULL REFERENCES materials(id),
                material_name TEXT NOT NULL,
                spec TEXT DEFAULT '',
                unit TEXT DEFAULT '',
                qty DOUBLE PRECISION NOT NULL,
                created_at TEXT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_tm_ticket ON ticket_materials(ticket_id)",
            """CREATE TABLE IF NOT EXISTS fault_types (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                sort INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1
            )""",
            """CREATE TABLE IF NOT EXISTS devices (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                sort INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1,
                common_faults TEXT DEFAULT '[]',
                default_fault_type TEXT DEFAULT '',
                fault_types TEXT DEFAULT '[]'
            )""",
            """CREATE TABLE IF NOT EXISTS transfers (
                id SERIAL PRIMARY KEY,
                ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
                from_staff_id INTEGER NOT NULL REFERENCES staff(id),
                to_staff_id INTEGER NOT NULL REFERENCES staff(id),
                status TEXT NOT NULL DEFAULT 'pending',
                note TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                resolved_at TEXT
            )""",
            "CREATE INDEX IF NOT EXISTS idx_transfers_ticket ON transfers(ticket_id)",
            "CREATE INDEX IF NOT EXISTS idx_transfers_to ON transfers(to_staff_id, status)",
            """CREATE TABLE IF NOT EXISTS duty_weeks (
                id SERIAL PRIMARY KEY,
                week_start TEXT NOT NULL UNIQUE,
                staff_ids TEXT NOT NULL DEFAULT '[]',
                note TEXT DEFAULT '',
                created_by INTEGER REFERENCES staff(id),
                created_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS duty_adjustments (
                id SERIAL PRIMARY KEY,
                week_start TEXT NOT NULL,
                adjust_date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                staff_ids TEXT NOT NULL DEFAULT '[]',
                note TEXT DEFAULT '',
                created_by INTEGER REFERENCES staff(id),
                created_at TEXT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_adjust_week ON duty_adjustments(week_start)",
            "CREATE INDEX IF NOT EXISTS idx_adjust_date ON duty_adjustments(adjust_date)",
            """CREATE TABLE IF NOT EXISTS custom_roles (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                permissions TEXT DEFAULT '',
                active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )""",
        ]

    # SQLite
    return [
        """CREATE TABLE IF NOT EXISTS staff (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin', 'dispatcher', 'engineer')),
            roles TEXT DEFAULT '',
            custom_role_ids TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            email TEXT DEFAULT '',
            pwd_hash TEXT NOT NULL,
            pwd_salt TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            staff_id INTEGER NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS reporters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            token_hash TEXT NOT NULL UNIQUE,
            name TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            last_seen TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS rooms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            building TEXT NOT NULL,
            floor TEXT NOT NULL,
            room_no TEXT NOT NULL,
            name TEXT DEFAULT '',
            qr_code TEXT NOT NULL UNIQUE,
            note TEXT DEFAULT '',
            importance TEXT DEFAULT '普通',
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS assets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            category TEXT DEFAULT '',
            brand_model TEXT DEFAULT '',
            serial_no TEXT DEFAULT '',
            room_id INTEGER REFERENCES rooms(id),
            location TEXT DEFAULT '',
            rack_position TEXT DEFAULT '',
            install_date TEXT DEFAULT '',
            status TEXT DEFAULT '在用',
            network TEXT DEFAULT '',
            mgmt_address TEXT DEFAULT '',
            mgmt_user TEXT DEFAULT '',
            mgmt_password TEXT DEFAULT '',
            mgmt_port TEXT DEFAULT '',
            owner TEXT DEFAULT '',
            vendor TEXT DEFAULT '',
            warranty_until TEXT DEFAULT '',
            note TEXT DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_assets_category ON assets(category)",
        "CREATE INDEX IF NOT EXISTS idx_assets_room ON assets(room_id)",
        """CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            room_id INTEGER REFERENCES rooms(id),
            location TEXT NOT NULL,
            device TEXT NOT NULL,
            fault_type TEXT NOT NULL,
            description TEXT DEFAULT '',
            contact_name TEXT NOT NULL,
            contact_phone TEXT NOT NULL,
            expect_time TEXT DEFAULT '',
            source TEXT DEFAULT 'qr',
            photos TEXT DEFAULT '[]',
            videos TEXT DEFAULT '[]',
            asset_id INTEGER REFERENCES assets(id),
            reporter_id INTEGER REFERENCES reporters(id),
            status TEXT NOT NULL DEFAULT 'pending',
            dispatcher_id INTEGER REFERENCES staff(id),
            assignee_id INTEGER REFERENCES staff(id),
            accepted_at TEXT,
            started_at TEXT,
            finished_at TEXT,
            confirm_at TEXT,
            rating INTEGER,
            confirm_comment TEXT DEFAULT '',
            signature TEXT DEFAULT '',
            fault_cause TEXT DEFAULT '',
            solve_note TEXT DEFAULT '',
            final_fault_type TEXT DEFAULT '',
            solve_photos TEXT DEFAULT '[]',
            extra_materials TEXT DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status)",
        "CREATE INDEX IF NOT EXISTS idx_tickets_reporter ON tickets(reporter_id)",
        "CREATE INDEX IF NOT EXISTS idx_tickets_room ON tickets(room_id)",
        "CREATE INDEX IF NOT EXISTS idx_tickets_assignee ON tickets(assignee_id)",
        "CREATE INDEX IF NOT EXISTS idx_tickets_phone ON tickets(contact_phone)",
        """CREATE TABLE IF NOT EXISTS ticket_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            note TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_logs_ticket ON ticket_logs(ticket_id)",
        """CREATE TABLE IF NOT EXISTS material_categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            prefix TEXT NOT NULL UNIQUE,
            sort INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1
        )""",
        """CREATE TABLE IF NOT EXISTS materials (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            category TEXT DEFAULT '',
            category_id INTEGER REFERENCES material_categories(id),
            spec TEXT DEFAULT '',
            unit TEXT DEFAULT '个',
            measure_mode TEXT DEFAULT 'quantity',
            stock REAL NOT NULL DEFAULT 0,
            warn_stock REAL NOT NULL DEFAULT 0,
            location TEXT DEFAULT '',
            unit_price REAL DEFAULT 0,
            remark TEXT DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS stock_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            material_id INTEGER NOT NULL REFERENCES materials(id),
            kind TEXT NOT NULL CHECK (kind IN ('in', 'out', 'adjust')),
            qty REAL NOT NULL,
            before_stock REAL NOT NULL,
            after_stock REAL NOT NULL,
            ticket_id INTEGER REFERENCES tickets(id),
            operator TEXT NOT NULL,
            note TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_stock_material ON stock_logs(material_id)",
        """CREATE TABLE IF NOT EXISTS ticket_materials (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
            material_id INTEGER NOT NULL REFERENCES materials(id),
            material_name TEXT NOT NULL,
            spec TEXT DEFAULT '',
            unit TEXT DEFAULT '',
            qty REAL NOT NULL,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_tm_ticket ON ticket_materials(ticket_id)",
        """CREATE TABLE IF NOT EXISTS fault_types (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            sort INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1
        )""",
        """CREATE TABLE IF NOT EXISTS devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            sort INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            common_faults TEXT DEFAULT '[]',
            default_fault_type TEXT DEFAULT '',
            fault_types TEXT DEFAULT '[]'
        )""",
        """CREATE TABLE IF NOT EXISTS transfers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
            from_staff_id INTEGER NOT NULL REFERENCES staff(id),
            to_staff_id INTEGER NOT NULL REFERENCES staff(id),
            status TEXT NOT NULL DEFAULT 'pending',
            note TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            resolved_at TEXT
        )""",
        "CREATE INDEX IF NOT EXISTS idx_transfers_ticket ON transfers(ticket_id)",
        "CREATE INDEX IF NOT EXISTS idx_transfers_to ON transfers(to_staff_id, status)",
        """CREATE TABLE IF NOT EXISTS duty_weeks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            week_start TEXT NOT NULL UNIQUE,
            staff_ids TEXT NOT NULL DEFAULT '[]',
            note TEXT DEFAULT '',
            created_by INTEGER REFERENCES staff(id),
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS duty_adjustments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            week_start TEXT NOT NULL,
            adjust_date TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            staff_ids TEXT NOT NULL DEFAULT '[]',
            note TEXT DEFAULT '',
            created_by INTEGER REFERENCES staff(id),
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_adjust_week ON duty_adjustments(week_start)",
        "CREATE INDEX IF NOT EXISTS idx_adjust_date ON duty_adjustments(adjust_date)",
        """CREATE TABLE IF NOT EXISTS custom_roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            permissions TEXT DEFAULT '',
            active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )""",
    ]


def next_material_code(conn: CompatConnection, prefix: str) -> str:
    """按分类前缀生成下一个物资编号，如 XC-007。"""
    rows = conn.execute(
        "SELECT code FROM materials WHERE code LIKE ?", (prefix + "-%",)
    ).fetchall()
    max_no = 0
    for row in rows:
        tail = row["code"].split("-", 1)[-1]
        if tail.isdigit():
            max_no = max(max_no, int(tail))
    return f"{prefix}-{max_no + 1:03d}"


def _table_columns(conn: CompatConnection, table: str) -> set:
    if conn.dialect == "sqlite":
        return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    if conn.dialect == "mysql":
        rows = conn.execute(
            "SELECT COLUMN_NAME AS name FROM information_schema.COLUMNS"
            " WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = ?",
            (table,),
        ).fetchall()
        return {r["name"] for r in rows}
    rows = conn.execute(
        "SELECT column_name AS name FROM information_schema.columns"
        " WHERE table_schema = current_schema() AND table_name = ?",
        (table,),
    ).fetchall()
    return {r["name"] for r in rows}


def _ensure_column(
    conn: CompatConnection,
    table: str,
    column: str,
    decl: str,
    mysql_decl: Optional[str] = None,
    pg_decl: Optional[str] = None,
) -> None:
    cols = _table_columns(conn, table)
    if column in cols:
        return
    col_decl = decl
    if conn.dialect == "mysql" and mysql_decl:
        col_decl = mysql_decl
    elif conn.dialect == "postgresql" and pg_decl:
        col_decl = pg_decl
    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_decl}")


def _seed_dict(conn: CompatConnection, table: str, names) -> None:
    if conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] > 0:
        return
    for i, name in enumerate(names, start=1):
        conn.execute(
            f"INSERT INTO {table}(name, sort, active) VALUES(?,?,1)", (name, i)
        )


def _seed_device_faults(conn: CompatConnection) -> None:
    """为默认常用设备补充常见故障现象与默认故障类型列表，不覆盖已有自定义内容。"""
    for name, (default_type, faults) in DEFAULT_DEVICE_FAULTS.items():
        row = conn.execute(
            "SELECT id, common_faults, default_fault_type FROM devices WHERE name = ?",
            (name,),
        ).fetchone()
        if not row:
            continue
        cur_faults = (row["common_faults"] or "").strip()
        cur_type = (row["default_fault_type"] or "").strip()
        if cur_faults in ("", "[]"):
            conn.execute(
                "UPDATE devices SET common_faults = ?, default_fault_type = ? WHERE id = ?",
                (
                    json.dumps(faults, ensure_ascii=False),
                    cur_type or default_type,
                    row["id"],
                ),
            )
        elif not cur_type:
            conn.execute(
                "UPDATE devices SET default_fault_type = ? WHERE id = ?",
                (default_type, row["id"]),
            )

    rows = conn.execute(
        "SELECT id, name, default_fault_type, fault_types FROM devices"
    ).fetchall()
    for row in rows:
        cur_types_raw = (row["fault_types"] or "").strip()
        if cur_types_raw not in ("", "[]"):
            continue
        cur_default = (row["default_fault_type"] or "").strip()
        if row["name"] in DEFAULT_DEVICE_FAULT_TYPES:
            types_list = list(DEFAULT_DEVICE_FAULT_TYPES[row["name"]])
            if cur_default and cur_default not in types_list:
                types_list.insert(0, cur_default)
        elif cur_default:
            types_list = [cur_default]
        else:
            continue
        conn.execute(
            "UPDATE devices SET fault_types = ?, default_fault_type = ? WHERE id = ?",
            (
                json.dumps(types_list, ensure_ascii=False),
                types_list[0] if types_list else "",
                row["id"],
            ),
        )


def _seed_categories(conn: CompatConnection) -> None:
    if conn.execute("SELECT COUNT(*) FROM material_categories").fetchone()[0] > 0:
        return
    for name, prefix, sort in DEFAULT_CATEGORIES:
        conn.execute(
            "INSERT INTO material_categories(name,prefix,sort,active) VALUES(?,?,?,1)",
            (name, prefix, sort),
        )


def _ensure_usage_material(conn: CompatConnection) -> None:
    """确保「散热硅脂」这类按次数计量的物资存在。"""
    if conn.execute("SELECT 1 FROM materials WHERE name = '散热硅脂'").fetchone():
        return
    cat = conn.execute(
        "SELECT * FROM material_categories WHERE name = '其它' ORDER BY id LIMIT 1"
    ).fetchone()
    if not cat:
        return
    code = next_material_code(conn, cat["prefix"])
    ts = now()
    conn.execute(
        """INSERT INTO materials(code,name,category,category_id,spec,unit,measure_mode,
               stock,warn_stock,location,unit_price,remark,active,created_at,updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)""",
        (code, "散热硅脂", cat["name"], cat["id"], "导热硅脂 1g/次", "次", "usage",
         20, 5, "机房A柜", 0, "按使用次数计量，不按支/盒", ts, ts),
    )
    conn.commit()


def migrate(conn: CompatConnection) -> None:
    """兼容旧数据库：补充字段、字典与分类，并迁移物资编号。"""
    _ensure_column(conn, "tickets", "expect_time", "TEXT DEFAULT ''", mysql_decl="VARCHAR(100) DEFAULT ''")
    _ensure_column(conn, "tickets", "signature", "TEXT DEFAULT ''", mysql_decl="LONGTEXT")
    _ensure_column(conn, "materials", "category_id", "INTEGER", mysql_decl="INT NULL")
    _ensure_column(conn, "staff", "email", "TEXT DEFAULT ''", mysql_decl="VARCHAR(191) DEFAULT ''")
    _ensure_column(conn, "staff", "roles", "TEXT DEFAULT ''", mysql_decl="VARCHAR(255) DEFAULT ''")
    _ensure_column(conn, "staff", "custom_role_ids", "TEXT DEFAULT ''", mysql_decl="VARCHAR(255) DEFAULT ''")
    _ensure_column(conn, "tickets", "source", "TEXT DEFAULT 'qr'", mysql_decl="VARCHAR(32) DEFAULT 'qr'")
    _ensure_column(conn, "tickets", "photos", "TEXT DEFAULT '[]'", mysql_decl="LONGTEXT")
    _ensure_column(conn, "tickets", "videos", "TEXT DEFAULT '[]'", mysql_decl="LONGTEXT")
    _ensure_column(conn, "tickets", "asset_id", "INTEGER", mysql_decl="INT NULL")
    _ensure_column(conn, "tickets", "final_fault_type", "TEXT DEFAULT ''", mysql_decl="VARCHAR(100) DEFAULT ''")
    _ensure_column(conn, "tickets", "solve_photos", "TEXT DEFAULT '[]'", mysql_decl="LONGTEXT")
    _ensure_column(conn, "tickets", "extra_materials", "TEXT DEFAULT '[]'", mysql_decl="LONGTEXT")
    _ensure_column(conn, "devices", "common_faults", "TEXT DEFAULT '[]'", mysql_decl="LONGTEXT")
    _ensure_column(conn, "devices", "default_fault_type", "TEXT DEFAULT ''", mysql_decl="VARCHAR(191) DEFAULT ''")
    _ensure_column(conn, "devices", "fault_types", "TEXT DEFAULT '[]'", mysql_decl="LONGTEXT")
    _ensure_column(conn, "rooms", "importance", "TEXT DEFAULT '普通'", mysql_decl="VARCHAR(32) DEFAULT '普通'")
    _ensure_column(conn, "materials", "measure_mode", "TEXT DEFAULT 'quantity'", mysql_decl="VARCHAR(32) DEFAULT 'quantity'")
    try:
        if conn.dialect == "mysql":
            conn.execute("CREATE INDEX idx_tickets_asset ON tickets(asset_id)")
        else:
            conn.execute("CREATE INDEX IF NOT EXISTS idx_tickets_asset ON tickets(asset_id)")
    except Exception:
        pass
    if is_test_mode():
        _ensure_usage_material(conn)
    _ensure_column(conn, "tickets", "archived_assignee_id", "INTEGER", mysql_decl="INT")
    for column in ("archived_assignee", "archived_dispatcher", "archived_asset"):
        _ensure_column(conn, "tickets", column, "TEXT", mysql_decl="LONGTEXT")
    conn.execute("""CREATE TABLE IF NOT EXISTS archived_ticket_materials (
        ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
        material_name TEXT NOT NULL, spec TEXT, unit TEXT,
        qty DOUBLE PRECISION NOT NULL, created_at VARCHAR(32) NOT NULL
    )""")
    _ensure_column(
        conn,
        "archived_ticket_materials",
        "unit_price",
        "REAL DEFAULT 0",
        mysql_decl="DOUBLE PRECISION DEFAULT 0",
        pg_decl="DOUBLE PRECISION DEFAULT 0",
    )
    if conn.execute("SELECT COUNT(*) FROM custom_roles").fetchone()[0] == 0:
        conn.execute(
            "INSERT INTO custom_roles(name,permissions,active,created_at) VALUES(?,?,1,?)",
            (
                "运维组长",
                "ticket.view,ticket.dispatch,ticket.self_confirm,ticket.phone_confirm,ticket.confirm_result,material.view,material.manage,material.approve,"
                "asset.view,asset.manage,asset.password,room.manage,duty.manage,report.view",
                now(),
            ),
        )
    # 仅升级一次，后续保留管理员对组长权限的调整。
    if not setting_exists(conn, "migration:lead_confirmation_v1"):
        lead = conn.execute("SELECT id, permissions FROM custom_roles WHERE name=?", ("运维组长",)).fetchone()
        if lead:
            permissions = set(filter(None, (lead["permissions"] or "").split(",")))
            permissions.update(("ticket.self_confirm", "ticket.phone_confirm", "ticket.confirm_result"))
            conn.execute("UPDATE custom_roles SET permissions=? WHERE id=?",
                         (",".join(sorted(permissions)), lead["id"]))
        init_setting(conn, "migration:lead_confirmation_v1", "1")
    conn.execute("UPDATE staff SET roles = role WHERE roles IS NULL OR roles = ''")
    for key, value in (("sla_pending_minutes", "15"), ("sla_accept_minutes", "60"),
                       ("sla_processing_hours", "4")):
        init_setting(conn, key, value)
    for key in ("smtp_host", "smtp_port", "smtp_secure", "smtp_user",
                "smtp_password", "mail_from", "mail_from_name"):
        init_setting(conn, key, "")
    init_setting(conn, "mail_enabled", "0")
    if get_setting(conn, "smtp_port") == "":
        set_setting(conn, "smtp_port", "587")
    if get_setting(conn, "smtp_secure") == "":
        set_setting(conn, "smtp_secure", "starttls")

    conn.execute("DROP TABLE IF EXISTS duty_shifts")
    _seed_categories(conn)
    _seed_dict(conn, "fault_types", DEFAULT_FAULT_TYPES)
    _seed_dict(conn, "devices", DEFAULT_DEVICES)
    _seed_device_faults(conn)

    if get_setting(conn, "material_codes_v2"):
        conn.commit()
        return

    # 旧分类归并到新的三类
    legacy_map = {
        "线材": "线材",
        "设备": "设备",
        "存储": "设备",
        "网络设备": "设备",
        "外设": "设备",
        "配件": "其它",
        "其它": "其它",
        "其他": "其它",
    }
    cats = {
        r["name"]: r for r in conn.execute("SELECT * FROM material_categories")
    }
    rows = conn.execute("SELECT id, code, category FROM materials ORDER BY id").fetchall()
    # 先把编号换成临时值，避免唯一索引冲突
    for row in rows:
        conn.execute("UPDATE materials SET code = ? WHERE id = ?", (f"TMP-{row['id']}", row["id"]))
    seq = {name: 0 for name in cats}
    for row in rows:
        target = legacy_map.get((row["category"] or "").strip(), "其它")
        cat = cats.get(target) or cats.get("其它")
        if not cat:
            continue
        seq[cat["name"]] = seq.get(cat["name"], 0) + 1
        code = f"{cat['prefix']}-{seq[cat['name']]:03d}"
        conn.execute(
            "UPDATE materials SET category = ?, category_id = ?, code = ? WHERE id = ?",
            (cat["name"], cat["id"], code, row["id"]),
        )

    # 没有对应分类的历史物资统一放入“其它”
    other = conn.execute(
        "SELECT id FROM material_categories WHERE name = '其它'"
    ).fetchone()
    if other:
        conn.execute(
            "UPDATE materials SET category = '其它', category_id = ? WHERE category_id IS NULL",
            (other["id"],),
        )
    set_setting(conn, "material_codes_v2", "1")
    conn.commit()


def seed(conn: CompatConnection) -> None:
    """仅测试模式初始化样例。正式版在结构迁移完成后创建账号。"""
    init_setting(conn, "public_base_url", "")
    if not is_test_mode():
        return
    if conn.execute("SELECT COUNT(*) FROM staff").fetchone()[0] == 0:
        users = [
            ("admin", "系统管理员", "admin", "13800000000", "admin123"),
            ("dispatcher", "王调度", "dispatcher", "13800000001", "dispatch123"),
            ("zhangsan", "张工", "engineer", "13800000002", "eng123"),
            ("lisi", "李工", "engineer", "13800000003", "eng123"),
        ]
        for username, name, role, phone, pwd in users:
            salt = os.urandom(16).hex()
            conn.execute(
                "INSERT INTO staff(username,name,role,roles,phone,email,pwd_hash,pwd_salt,"
                "active,created_at) VALUES(?,?,?,?,?,?,?,?,1,?)",
                (username, name, role, role, phone, "", hash_password(pwd, salt), salt, now()),
            )

    if conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0] == 0:
        rooms = [
            ("1号楼", "1", "101", "一楼大厅", "前台网络接口"),
            ("1号楼", "1", "105", "接待室", ""),
            ("1号楼", "2", "201", "综合办公室", ""),
            ("1号楼", "2", "203", "财务室", ""),
            ("1号楼", "3", "301", "会议室A", "投影、视频会议设备"),
            ("1号楼", "3", "305", "会议室B", ""),
            ("2号楼", "1", "102", "机房", "核心设备区"),
            ("2号楼", "2", "208", "档案室", ""),
        ]
        for building, floor, room_no, name, note in rooms:
            conn.execute(
                "INSERT INTO rooms(building,floor,room_no,name,qr_code,note,active,created_at)"
                " VALUES(?,?,?,?,?,?,1,?)",
                (building, floor, room_no, name, os.urandom(5).hex(), note, now()),
            )

    _seed_categories(conn)
    _seed_dict(conn, "fault_types", DEFAULT_FAULT_TYPES)
    _seed_dict(conn, "devices", DEFAULT_DEVICES)

    if conn.execute("SELECT COUNT(*) FROM materials").fetchone()[0] == 0:
        cats = {
            r["name"]: r
            for r in conn.execute("SELECT * FROM material_categories")
        }
        mats = [
            ("六类网线", "线材", "超六类 非屏蔽 305米/箱", "箱", 12, 3, "机房A柜", 680),
            ("水晶头 RJ45", "线材", "六类 100个/盒", "盒", 8, 2, "机房A柜", 65),
            ("光纤跳线", "线材", "LC-LC 3米 单模", "根", 20, 5, "机房A柜", 25),
            ("HDMI 线", "线材", "2米 2.0版", "根", 15, 5, "仓库货架3", 30),
            ("机械硬盘", "设备", "希捷 4TB SATA", "块", 6, 2, "机房B柜", 520),
            ("固态硬盘", "设备", "三星 500G NVMe", "块", 10, 3, "机房B柜", 320),
            ("内存条", "设备", "DDR4 16G 3200", "条", 15, 5, "机房B柜", 260),
            ("无线键鼠套装", "设备", "USB 接收器", "套", 9, 3, "仓库货架3", 95),
            ("无线路由器", "设备", "千兆双频", "台", 4, 2, "仓库货架2", 240),
            ("无线AP", "设备", "吸顶式 千兆", "台", 6, 2, "仓库货架2", 380),
            ("千兆交换机", "设备", "8口 非网管", "台", 3, 1, "仓库货架2", 190),
            ("电源适配器", "其它", "19V 3.42A 笔记本", "个", 10, 3, "仓库货架1", 85),
            ("插排", "其它", "六位 3米", "个", 12, 4, "仓库货架1", 45),
        ]
        for name, cat_name, spec, unit, stock, warn, loc, price in mats:
            cat = cats.get(cat_name) or cats.get("其它")
            code = next_material_code(conn, cat["prefix"])
            conn.execute(
                "INSERT INTO materials(code,name,category,category_id,spec,unit,stock,"
                "warn_stock,location,unit_price,remark,active,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,'',1,?,?)",
                (
                    code, name, cat["name"], cat["id"], spec, unit, stock, warn, loc,
                    price, now(), now(),
                ),
            )

    if conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 0:
        from .crypto import encrypt

        rooms_by_no = {
            r["room_no"]: r["id"]
            for r in conn.execute("SELECT id, room_no FROM rooms")
        }
        demo_assets = [
            ("ZC-0001", "核心交换机", "网络设备", "华为 S5735-L24T4X", "SN20240301001",
             "102", "A01 机柜 U12", "2024-03-15", "在用",
             "管理 VLAN 10 / 192.168.10.1", "https://192.168.10.1", "admin", "Huawei@2024",
             "443", "张工", "华为", "2027-03-14", "核心网络设备，双电源"),
            ("ZC-0002", "接入交换机", "网络设备", "华为 S5720-28X", "SN20230908002",
             "102", "A02 机柜 U8", "2023-09-08", "在用",
             "VLAN 20 / 192.168.20.2", "https://192.168.20.2", "admin", "Switch@2023",
             "443", "李工", "华为", "2026-09-07", "二楼办公区接入"),
            ("ZC-0003", "下一代防火墙", "安全设备", "深信服 AF-1000", "SN20240115003",
             "102", "A01 机柜 U20", "2024-01-15", "在用",
             "外网出口 / 192.168.1.254", "https://192.168.1.254", "admin", "AF@2024#01",
             "443", "张工", "深信服", "2027-01-14", "互联网出口安全防护"),
            ("ZC-0004", "业务服务器", "服务器", "戴尔 R750", "SN20220620004",
             "102", "B01 机柜 U06", "2022-06-20", "在用",
             "业务网段 10.10.1.10", "https://10.10.1.10", "root", "Dell@2022",
             "8443", "王五", "戴尔", "2025-06-19", "承载 OA 与工单系统"),
            ("ZC-0005", "文件服务器", "服务器", "联想 SR650", "SN20211105005",
             "102", "B01 机柜 U10", "2021-11-05", "在用",
             "业务网段 10.10.1.20", "https://10.10.1.20", "administrator", "Lenovo@2021",
             "8443", "王五", "联想", "2024-11-04", "部门共享文件"),
            ("ZC-0006", "网络存储", "存储设备", "群晖 RS1221+", "SN20230217006",
             "102", "B02 机柜 U14", "2023-02-17", "在用",
             "存储网段 10.10.2.30", "https://10.10.2.30:5001", "admin", "Syno@2023",
             "5001", "李工", "群晖", "2026-02-16", "备份与归档"),
            ("ZC-0007", "会议室一体机", "终端设备", "MAXHUB V6", "SN20240506007",
             "301", "壁挂", "2024-05-06", "在用",
             "无线投屏 / 10.10.5.31", "https://10.10.5.31", "admin", "Maxhub@2024",
             "443", "赵六", "MAXHUB", "2027-05-05", "301 会议室"),
            ("ZC-0008", "激光打印机", "打印设备", "惠普 M405dn", "SN20220812008",
             "203", "财务室打印区", "2022-08-12", "维修",
             "打印网段 10.10.6.23", "http://10.10.6.23", "admin", "HP@2022",
             "80", "赵六", "惠普", "2025-08-11", "财务专用"),
        ]
        for (code, name, cat, model, sn, room_no, rack, install, status,
             network, addr, user, pwd, port, owner, vendor, warranty, note) in demo_assets:
            room_id = rooms_by_no.get(room_no)
            location = ""
            if room_id:
                room = conn.execute(
                    "SELECT * FROM rooms WHERE id = ?", (room_id,)
                ).fetchone()
                location = f"{room['building']}{room['floor']}层 {room['room_no']}室"
                if room["name"]:
                    location += f"（{room['name']}）"
            conn.execute(
                """INSERT INTO assets(code,name,category,brand_model,serial_no,room_id,
                       location,rack_position,install_date,status,network,mgmt_address,
                       mgmt_user,mgmt_password,mgmt_port,owner,vendor,warranty_until,
                       note,active,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)""",
                (
                    code, name, cat, model, sn, room_id, location, rack, install,
                    status, network, addr, user, encrypt(conn, pwd), port, owner,
                    vendor, warranty, note, now(), now(),
                ),
            )

    conn.commit()


def init_db(cfg: Optional[dict] = None) -> None:
    conn = connect(cfg)
    try:
        for stmt in _schema_statements(conn.dialect):
            conn.execute(stmt)
        conn.commit()
        seed(conn)
        migrate(conn)
        if not is_test_mode():
            from .production import initialize_accounts
            initialize_accounts(conn)
        conn.commit()
    finally:
        conn.close()
