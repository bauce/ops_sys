"""报障现场照片：保存 base64 图片到 data/uploads。"""
import base64
import hashlib
import hmac
import json
import re
import time
import uuid
from datetime import datetime
from pathlib import Path

from .crypto import _key as _secret_key
from .db import DATA_DIR

UPLOAD_DIR = DATA_DIR / "uploads"
MAX_BYTES = 2 * 1024 * 1024
MAX_PHOTOS = 3
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_VIDEO_BYTES = 50 * 1024 * 1024
MAX_SELF_PHOTOS = 6
MAX_VIDEOS = 2
DATA_URL_RE = re.compile(r"^data:image/(jpeg|jpg|png|webp);base64,(.+)$", re.S)
IMAGE_MIME_EXT = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
}
VIDEO_MIME_EXT = {
    "video/mp4": "mp4",
    "video/webm": "webm",
    "video/quicktime": "mov",
    "video/x-m4v": "m4v",
}
IMAGE_EXTS = {".jpg": "jpg", ".jpeg": "jpg", ".png": "png", ".webp": "webp", ".gif": "gif"}
VIDEO_EXTS = {".mp4": "mp4", ".webm": "webm", ".mov": "mov", ".m4v": "m4v"}


def detect_media_type(content_type: str, filename: str) -> tuple[str, str]:
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    if mime in IMAGE_MIME_EXT:
        return "image", IMAGE_MIME_EXT[mime]
    if mime in VIDEO_MIME_EXT:
        return "video", VIDEO_MIME_EXT[mime]
    if mime in ("", "application/octet-stream"):
        ext = Path(filename or "").suffix.lower()
        if ext in IMAGE_EXTS:
            return "image", IMAGE_EXTS[ext]
        if ext in VIDEO_EXTS:
            return "video", VIDEO_EXTS[ext]
    raise ValueError("仅支持上传 JPG/PNG/WebP/GIF 图片或 MP4/WebM/MOV 视频")


def save_media_bytes(raw: bytes, content_type: str, filename: str) -> dict:
    kind, ext = detect_media_type(content_type, filename)
    if not raw:
        raise ValueError("文件内容为空")
    limit = MAX_IMAGE_BYTES if kind == "image" else MAX_VIDEO_BYTES
    if len(raw) > limit:
        label = "图片" if kind == "image" else "视频"
        mb = limit // (1024 * 1024)
        raise ValueError(f"单个{label}不能超过 {mb}MB")
    month = datetime.now().strftime("%Y%m")
    folder = UPLOAD_DIR / month
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    (folder / name).write_bytes(raw)
    return {"url": f"/uploads/{month}/{name}", "kind": kind, "size": len(raw)}


def validate_media_url(url: str, kind: str) -> str:
    clean = (url or "").strip().split("?", 1)[0]
    if not clean.startswith("/uploads/") or ".." in clean:
        raise ValueError("附件路径无效")
    ext = Path(clean).suffix.lower()
    allowed = IMAGE_EXTS if kind == "image" else VIDEO_EXTS
    if ext not in allowed:
        label = "图片" if kind == "image" else "视频"
        raise ValueError(f"{label}文件类型无效")
    return clean


def sign_media_url(conn, url: str, ttl: int = 86400) -> str:
    """为受保护的 /uploads/... 路径附加短期 HMAC-SHA256 签名。"""
    clean = (url or "").strip()
    if not clean.startswith("/uploads/"):
        return clean
    path = clean.split("?", 1)[0]
    exp = int(time.time()) + int(ttl)
    key = _secret_key(conn)
    digest = hmac.new(key, f"{path}:{exp}".encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{path}?sig={exp}.{digest}"


def verify_media_sig(conn, path: str, sig: str) -> bool:
    """校验 /uploads/... 签名是否有效且未过期。"""
    if not path or not sig or "." not in sig:
        return False
    exp_str, provided = sig.split(".", 1)
    if not exp_str.isdigit() or not provided:
        return False
    exp = int(exp_str)
    if exp < int(time.time()):
        return False
    clean_path = path.split("?", 1)[0]
    key = _secret_key(conn)
    expected = hmac.new(key, f"{clean_path}:{exp}".encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(provided, expected)


def cleanup_orphan_uploads(conn, min_age_hours: int = 24, upload_dir: Path = None) -> int:
    """清理未被任何工单引用且超过 min_age_hours 小时的孤儿上传文件。"""
    base_dir = Path(upload_dir) if upload_dir is not None else UPLOAD_DIR
    if not base_dir.is_dir():
        return 0
    referenced = set()
    rows = conn.execute("SELECT photos, videos, solve_photos FROM tickets").fetchall()
    for row in rows:
        for col in ("photos", "videos", "solve_photos"):
            raw = row[col]
            if not raw:
                continue
            try:
                items = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(items, list):
                continue
            for item in items:
                s = str(item or "").strip().split("?", 1)[0]
                if s.startswith("/uploads/"):
                    referenced.add(s[len("/uploads/"):].lstrip("/"))

    cutoff = time.time() - min_age_hours * 3600
    removed = 0
    dirs = []
    for path in base_dir.rglob("*"):
        if path.is_dir():
            dirs.append(path)
            continue
        if not path.is_file():
            continue
        rel = path.relative_to(base_dir).as_posix()
        if rel in referenced:
            continue
        try:
            if path.stat().st_mtime > cutoff:
                continue
            path.unlink()
            removed += 1
        except OSError:
            continue

    for d in sorted(dirs, key=lambda p: len(p.parts), reverse=True):
        try:
            if d != base_dir and not any(d.iterdir()):
                d.rmdir()
        except OSError:
            continue
    return removed


def save_data_url(data_url: str) -> str:
    """保存图片，返回可访问的相对路径；格式不合法时抛 ValueError。"""
    match = DATA_URL_RE.match((data_url or "").strip())
    if not match:
        raise ValueError("图片格式不支持，请上传 JPG/PNG")
    ext = "jpg" if match.group(1) in ("jpeg", "jpg") else match.group(1)
    try:
        raw = base64.b64decode(match.group(2), validate=True)
    except Exception:
        raise ValueError("图片数据损坏")
    if len(raw) > MAX_BYTES:
        raise ValueError("单张照片不能超过 2MB")
    month = datetime.now().strftime("%Y%m")
    folder = UPLOAD_DIR / month
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    (folder / name).write_bytes(raw)
    return f"/uploads/{month}/{name}"
