from __future__ import annotations

import csv
import hashlib
import io
import ipaddress
import json
import secrets
import socket
import sqlite3
import threading
import time
import unicodedata
import uuid
import zipfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import qrcode
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from presentation import ANIMATIONS, SCENES, defaults as design_defaults, merged as merged_design, validate as validate_design

TITLE = "昱圭年会签到抽奖系统"
VERSION = "0.3.0"
DEFAULTS = dict(title="昱圭年会", subtitle="同心同行 · 共赴新程", company="欢迎每一位闪耀的你",
                wifi_ssid="", wifi_password="", wifi_security="WPA", wifi_hidden=False,
                advertised_ip="", require_photo=True, registration_open=True,
                pool_mode="verified", allow_repeat=False, wishes_auto_approve=False, wishes_overlay=True)


def clean(value, limit=100):
    return unicodedata.normalize("NFKC", str(value or "")).strip()[:limit]


def code_key(value):
    return clean(value, 64).upper()


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def local_ips():
    addresses = []
    try:
        addresses = [v[4][0] for v in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            addresses.insert(0, s.getsockname()[0])
    except OSError:
        pass
    return list(dict.fromkeys(v for v in addresses if not v.startswith(("127.", "169.254."))))


def wifi_payload(ssid, password, security="WPA", hidden=False):
    def esc(v):
        return "".join("\\" + ch if ch in '\\;,\":' else ch for ch in v)
    return f"WIFI:T:{security};S:{esc(ssid)};P:{esc(password)};H:{str(bool(hidden)).lower()};;"


class Store:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.uploads = self.directory / "uploads"
        self.uploads.mkdir(exist_ok=True)
        self.db = self.directory / "event.sqlite3"
        self.lock = threading.RLock()
        self.revision = 1
        with self.connect() as c:
            c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS roster(code TEXT PRIMARY KEY, name TEXT NOT NULL, department TEXT NOT NULL DEFAULT '', excluded INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS signins(id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL, department TEXT NOT NULL DEFAULT '', photo TEXT NOT NULL DEFAULT '', token TEXT UNIQUE NOT NULL, approved INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS wishes(id INTEGER PRIMARY KEY AUTOINCREMENT, person_id INTEGER NOT NULL, text TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS prizes(id TEXT PRIMARY KEY, title TEXT NOT NULL, gift TEXT NOT NULL, quantity INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS rounds(id TEXT PRIMARY KEY, prize_id TEXT NOT NULL, prize_title TEXT NOT NULL, gift TEXT NOT NULL, mode TEXT NOT NULL, pool TEXT NOT NULL, selected TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL, revealed TEXT);
            CREATE TABLE IF NOT EXISTS winners(id INTEGER PRIMARY KEY AUTOINCREMENT, round_id TEXT NOT NULL, code TEXT NOT NULL, name TEXT NOT NULL, department TEXT NOT NULL, photo TEXT NOT NULL, prize_title TEXT NOT NULL, gift TEXT NOT NULL, created TEXT NOT NULL, UNIQUE(round_id,code));
            CREATE TABLE IF NOT EXISTS honors(id TEXT PRIMARY KEY, title TEXT NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL, photo TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS music(id TEXT PRIMARY KEY, title TEXT NOT NULL, path TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL, detail TEXT NOT NULL, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS round_styles(round_id TEXT PRIMARY KEY, config TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS honor_details(honor_id TEXT PRIMARY KEY, code TEXT NOT NULL DEFAULT '', department TEXT NOT NULL DEFAULT '');
            """)
            if not c.execute("SELECT 1 FROM meta WHERE key='settings'").fetchone():
                self.put(c, "settings", DEFAULTS)
                self.put(c, "join_key", secrets.token_urlsafe(18))
                self.put(c, "stage", {"scene": "welcome", "payload": {}})
                self.put(c, "audio", {"path": "", "playing": False, "volume": 0.5, "seq": 0})
            self.put(c, "settings", {**DEFAULTS, **self.get(c,"settings",{})})
            self.put(c, "presentation", merged_design(self.get(c,"presentation",{})))

    def set_stage(self, c, stage):
        previous = self.get(c,"stage",{})
        self.put(c,"stage",stage)
        if previous.get("scene") != stage["scene"]:
            config = merged_design(self.get(c,"presentation",{}))[stage["scene"]]
            row = c.execute("SELECT path FROM music WHERE id=?", (config["music_id"],)).fetchone()
            old = self.get(c,"audio",{})
            self.put(c,"audio",dict(path=row[0] if row else "",playing=bool(row),volume=config["music_volume"],seq=old.get("seq",0)+1))

    def honors(self,c):
        return [dict(r) for r in c.execute("""SELECT h.*,COALESCE(d.code,'') code,COALESCE(d.department,'') department,
            COALESCE(NULLIF(h.photo,''),s.photo,'') resolved_photo FROM honors h
            LEFT JOIN honor_details d ON d.honor_id=h.id LEFT JOIN signins s ON s.code=d.code AND s.name=h.name ORDER BY h.rowid""")]

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.db, timeout=20)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def get(self, c, key, default=None):
        row = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, c, key, value):
        c.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, json.dumps(value, ensure_ascii=False)))

    def log(self, c, action, detail):
        c.execute("INSERT INTO audit(action,detail,created) VALUES(?,?,?)", (action, json.dumps(detail, ensure_ascii=False), now()))
        self.revision += 1

    def people(self, c):
        rows = c.execute("""SELECT s.id,s.code,s.name,s.department,s.photo,s.approved,s.created,
            r.name roster_name,r.department roster_department,COALESCE(r.excluded,0) excluded
            FROM signins s LEFT JOIN roster r ON r.code=s.code ORDER BY s.id DESC""").fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["verified"] = bool(item["approved"] or (item["roster_name"] and clean(item["roster_name"]) == clean(item["name"])))
            if item["verified"] and item["roster_name"]:
                item["name"] = item["roster_name"]
                item["department"] = item["roster_department"]
            result.append(item)
        return result

    def pool(self, c, mode, repeat=False):
        signed = self.people(c)
        if mode == "imported":
            photos = {p["code"]: p["photo"] for p in signed if p["verified"]}
            rows = [dict(r, photo=photos.get(r["code"], "")) for r in c.execute("SELECT * FROM roster WHERE excluded=0 ORDER BY code")]
        else:
            rows = [p for p in signed if not p["excluded"] and (mode == "signed" or p["verified"])]
        if not repeat:
            won = {r[0] for r in c.execute("SELECT DISTINCT code FROM winners")}
            rows = [p for p in rows if p["code"] not in won]
        return [{k: p.get(k, "") for k in ("code", "name", "department", "photo")} for p in rows]


def create_app(directory, assets, port=8765, admin_token=None):
    store = Store(directory)
    token = admin_token or secrets.token_urlsafe(32)
    app = FastAPI(title=TITLE, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store = store
    app.state.admin_token = token
    app.state.port = port
    app.state.screens = []

    def loopback(request):
        return request.client and request.client.host in ("127.0.0.1", "::1", "testclient")

    def admin(request: Request):
        if not loopback(request) or not secrets.compare_digest(request.headers.get("x-admin-token", ""), token):
            raise HTTPException(403, "仅允许现场电脑管理，请从桌面程序打开控制台")

    def join(request: Request):
        with store.connect() as c:
            key = store.get(c, "join_key")
        if not secrets.compare_digest(request.headers.get("x-event-key", ""), key):
            raise HTTPException(403, "请扫描本场活动的签到二维码")

    def address(c):
        s = store.get(c, "settings")
        ip = s.get("advertised_ip") or next(iter(local_ips()), "127.0.0.1")
        return f"http://{ip}:{app.state.port}/?event={store.get(c,'join_key')}"

    def image_bytes(data):
        try:
            with Image.open(io.BytesIO(data)) as im:
                if im.width * im.height > 30_000_000:
                    raise ValueError("照片像素过大，请选择普通照片")
                im = ImageOps.exif_transpose(im)
                im.thumbnail((1200, 1200))
                out = io.BytesIO()
                im.convert("RGB").save(out, "JPEG", quality=85)
                return out.getvalue()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
            raise ValueError("照片格式无法读取，请上传 JPG、PNG 或 WebP 照片")

    def save_photo(data):
        try:
            encoded = image_bytes(data)
        except ValueError as e:
            raise HTTPException(400, str(e))
        filename = uuid.uuid4().hex + ".jpg"
        (store.uploads / filename).write_bytes(encoded)
        return "/uploads/" + filename

    def valid_asset(path):
        return path.startswith("/uploads/") and "/" not in path[9:] and "\\" not in path[9:] and Path(path).suffix.lower() in (".jpg",".jpeg",".png",".webp") and (store.uploads / path[9:]).is_file()

    def save_visual(data, mask=False):
        try:
            with Image.open(io.BytesIO(data)) as im:
                if im.width*im.height > 30_000_000:
                    raise ValueError("图片像素过大")
                im = ImageOps.exif_transpose(im)
                im.thumbnail((2560,1440) if not mask else (800,800))
                filename=uuid.uuid4().hex+(".png" if mask else ".jpg")
                if mask:
                    im.convert("RGBA").save(store.uploads/filename,"PNG")
                else:
                    im.convert("RGB").save(store.uploads/filename,"JPEG",quality=90)
                return "/uploads/"+filename
        except (ValueError,OSError,UnidentifiedImageError,Image.DecompressionBombError) as e:
            raise HTTPException(400,"图片无法读取，请使用普通JPG、PNG或WebP图片")

    @app.middleware("http")
    async def security_headers(request, call_next):
        # Reject cross-origin browser form posts and DNS rebinding attempts.
        origin = request.headers.get("origin")
        host = request.headers.get("host", "")
        hostname = host.split(":")[0]
        if hostname not in ("localhost", "testserver", "127.0.0.1"):
            try:
                ipaddress.IPv4Address(hostname)
            except ValueError:
                return Response("请使用本机局域网IPv4地址访问", 400)
        if origin and origin not in (f"http://{host}", f"https://{host}"):
            return Response("不允许跨站请求", 403)
        if request.headers.get("content-length", "0").isdigit() and int(request.headers.get("content-length", 0)) > 85 * 1024 * 1024:
            return Response("上传文件过大", 413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
        return response

    @app.get("/")
    def mobile():
        return FileResponse(Path(assets) / "mobile.html")

    @app.get("/control")
    def control(request: Request):
        if not loopback(request) or request.query_params.get("token") != token:
            raise HTTPException(403, "请从现场电脑的桌面程序打开控制台")
        return FileResponse(Path(assets) / "control.html")

    @app.get("/stage")
    def stage(request: Request):
        if not loopback(request):
            raise HTTPException(403, "大屏在现场电脑运行")
        return FileResponse(Path(assets) / "stage.html")

    @app.get("/api/health")
    def health():
        return {"ok": True, "title": TITLE, "version": VERSION}

    @app.get("/api/public", dependencies=[Depends(join)])
    def public():
        with store.connect() as c:
            s = store.get(c, "settings")
            return {**{k: s[k] for k in ("title", "subtitle", "company", "require_photo", "registration_open")}, "count": c.execute("SELECT COUNT(*) FROM signins").fetchone()[0]}

    def insert_signin(c, code, name, department, photo):
        if c.execute("SELECT 1 FROM signins WHERE code=?", (code,)).fetchone():
            raise HTTPException(409, "该工号已签到，请使用原手机查看签到结果，或联系工作人员处理")
        t = secrets.token_urlsafe(24)
        cur = c.execute("INSERT INTO signins(code,name,department,photo,token,created) VALUES(?,?,?,?,?,?)", (code, name, department, photo, t, now()))
        store.log(c, "signin", {"code": code})
        return {"ticket": cur.lastrowid, "token": t, "name": name}

    @app.post("/api/signin", dependencies=[Depends(join)])
    async def signin(request: Request):
        form = await request.form(max_files=1, max_fields=5)
        code, name, department = code_key(form.get("code")), clean(form.get("name"), 40), clean(form.get("department"), 60)
        if not code or not name:
            raise HTTPException(400, "请填写姓名和工号")
        file = form.get("photo")
        data = await file.read(10 * 1024 * 1024 + 1) if isinstance(file, UploadFile) or hasattr(file, "read") else b""
        if len(data) > 10 * 1024 * 1024:
            raise HTTPException(413, "照片请控制在10MB以内")
        # Lock covers validation, photo persistence and unique insertion.
        with store.lock, store.connect() as c:
            s = store.get(c, "settings")
            if not s["registration_open"]:
                raise HTTPException(409, "签到暂未开放，请稍后重试或联系工作人员")
            if s["require_photo"] and not data:
                raise HTTPException(400, "请上传签到照片")
            if c.execute("SELECT 1 FROM signins WHERE code=?", (code,)).fetchone():
                raise HTTPException(409, "该工号已签到，请使用原手机查看签到结果，或联系工作人员处理")
            photo = save_photo(data) if data else ""
            result = insert_signin(c, code, name, department, photo)
            p = next(p for p in store.people(c) if p["code"] == code)
            return {**result, "verified": p["verified"]}

    def person(request, c):
        t = request.headers.get("authorization", "").removeprefix("Bearer ")
        p = c.execute("SELECT id,code,name,department,photo FROM signins WHERE token=?", (t,)).fetchone()
        if not p:
            raise HTTPException(401, "请先完成签到")
        return dict(p)

    @app.get("/api/me", dependencies=[Depends(join)])
    def me(request: Request):
        with store.connect() as c:
            p = person(request, c)
            full = next(x for x in store.people(c) if x["id"] == p["id"])
            wins = [dict(r) for r in c.execute("SELECT prize_title,gift,created FROM winners WHERE code=?", (p["code"],))]
            return {**p, "verified": full["verified"], "wins": wins}

    @app.post("/api/wishes", dependencies=[Depends(join)])
    async def send_wish(request: Request):
        data = await request.json()
        message = clean(data.get("text"), 121)
        if not message or len(message) > 120:
            raise HTTPException(400, "祝福语请填写1至120个字")
        with store.lock, store.connect() as c:
            p = person(request, c)
            if c.execute("SELECT COUNT(*) FROM wishes WHERE person_id=?", (p["id"],)).fetchone()[0] >= 10:
                raise HTTPException(429, "每人最多提交10条祝福，请把更多祝福留在现场")
            auto = store.get(c,"settings").get("wishes_auto_approve",False)
            c.execute("INSERT INTO wishes(person_id,text,status,created) VALUES(?,?,?,?)", (p["id"], message, "approved" if auto else "pending", now()))
            store.log(c, "wish_submitted", {"person_id": p["id"]})
        return {"ok": True, "message": "祝福已上墙，感谢你的心意" if auto else "祝福已提交，审核通过后展示"}

    def state(c, management=False):
        s = store.get(c, "settings")
        people = store.people(c)
        base = {"settings": {k: s[k] for k in ("title", "subtitle", "company")}, "revision": store.revision,
                "people": [{k: p[k] for k in ("id", "name", "department", "photo")} for p in people],
                "count": len(people), "stage": store.get(c, "stage"), "audio": store.get(c, "audio"),
                "wishes": [dict(r) for r in c.execute("SELECT w.id,w.text,s.name,s.photo FROM wishes w JOIN signins s ON w.person_id=s.id WHERE w.status='approved' ORDER BY w.id DESC LIMIT 100")],
                "join_url": address(c), "wifi_ssid": s["wifi_ssid"],
                "qr_version": hashlib.sha256(json.dumps([s["wifi_ssid"],s["wifi_password"],s["wifi_security"],s["wifi_hidden"],address(c)]).encode()).hexdigest()[:16],
                "presentation": merged_design(store.get(c,"presentation",{})), "wishes_overlay":s.get("wishes_overlay",True)}
        if management:
            base.update(settings=s, people=people, roster=[dict(r) for r in c.execute("SELECT * FROM roster ORDER BY code")],
                        wishes=[dict(r) for r in c.execute("SELECT w.*,s.name FROM wishes w JOIN signins s ON w.person_id=s.id ORDER BY w.id DESC")],
                        prizes=[dict(r) for r in c.execute("SELECT p.*,(SELECT COUNT(*) FROM winners w JOIN rounds r ON w.round_id=r.id WHERE r.prize_id=p.id) awarded FROM prizes p ORDER BY rowid")],
                        honors=store.honors(c),
                        music=[dict(r) for r in c.execute("SELECT * FROM music ORDER BY rowid")],
                        winners=[dict(r) for r in c.execute("SELECT * FROM winners ORDER BY id DESC")],
                        pool=store.pool(c, s["pool_mode"], s["allow_repeat"]), ips=local_ips(), screens=app.state.screens,
                        pending=dict(r) if (r := c.execute("SELECT id,prize_title FROM rounds WHERE status='pending' LIMIT 1").fetchone()) else None)
        return base

    @app.get("/api/stage")
    def stage_state(request: Request):
        if not loopback(request):
            raise HTTPException(403, "仅供本机大屏使用")
        with store.lock, store.connect() as c:
            return state(c)

    @app.get("/api/admin/state", dependencies=[Depends(admin)])
    def admin_state():
        with store.lock, store.connect() as c:
            return state(c, True)

    @app.post("/api/admin/settings", dependencies=[Depends(admin)])
    async def settings(request: Request):
        data = await request.json()
        with store.lock, store.connect() as c:
            s = store.get(c, "settings")
            for k in ("title", "subtitle", "company", "wifi_ssid", "wifi_password", "advertised_ip"):
                if k in data:
                    # Wi-Fi credentials are exact byte-sensitive input: never strip,
                    # normalize full-width characters, or change their case.
                    s[k] = str(data[k])[:256] if k in ("wifi_ssid", "wifi_password") else clean(data[k], 120)
            for k in ("wifi_hidden", "require_photo", "registration_open", "allow_repeat", "wishes_auto_approve", "wishes_overlay"):
                if k in data:
                    if not isinstance(data[k], bool):
                        raise HTTPException(400, "开关设置格式错误")
                    s[k] = data[k]
            if not s["title"]:
                raise HTTPException(400, "请填写活动名称")
            if s["advertised_ip"]:
                try:
                    ip = ipaddress.IPv4Address(s["advertised_ip"])
                    if ip.is_loopback or ip.is_unspecified or ip.is_multicast:
                        raise ValueError()
                except ValueError:
                    raise HTTPException(400, "请填写手机能够访问的本机局域网IPv4地址")
            for k, options in (("pool_mode", ("imported", "signed", "verified")), ("wifi_security", ("WPA", "WEP", "nopass"))):
                if k in data:
                    if data[k] not in options:
                        raise HTTPException(400, "设置选项无效")
                    s[k] = data[k]
            store.put(c, "settings", s)
            store.log(c, "settings_changed", {k: v for k, v in data.items() if k != "wifi_password"})
        return {"ok": True}

    @app.post("/api/admin/presentation", dependencies=[Depends(admin)])
    async def presentation(request: Request):
        d=await request.json()
        scene=d.get("scene")
        with store.lock, store.connect() as c:
            try:
                config=validate_design(scene,d.get("config"),valid_asset,lambda mid:bool(c.execute("SELECT 1 FROM music WHERE id=?",(mid,)).fetchone()))
            except ValueError as e:
                raise HTTPException(400,str(e))
            designs=merged_design(store.get(c,"presentation",{}))
            designs[scene]=config
            store.put(c,"presentation",designs)
            # If the current scene's independent music assignment changed, apply it now.
            if store.get(c,"stage")["scene"]==scene:
                old=store.get(c,"audio")
                track=c.execute("SELECT path FROM music WHERE id=?",(config["music_id"],)).fetchone()
                store.put(c,"audio",dict(path=track[0] if track else "",playing=bool(track),volume=config["music_volume"],seq=old.get("seq",0)+1))
            store.log(c,"presentation_saved",{"scene":scene})
        return {"ok":True,"config":config}

    @app.get("/api/admin/presentation/defaults", dependencies=[Depends(admin)])
    def presentation_defaults():
        return design_defaults()

    @app.get("/api/qr/{kind}")
    def qr(kind: str, request: Request):
        if not loopback(request):
            raise HTTPException(403, "二维码在现场电脑生成")
        with store.connect() as c:
            s = store.get(c, "settings")
            if kind == "wifi":
                if not s["wifi_ssid"]:
                    raise HTTPException(400, "请先设置现场Wi-Fi名称")
                payload = wifi_payload(s["wifi_ssid"], s["wifi_password"], s["wifi_security"], s["wifi_hidden"])
            elif kind == "signin":
                payload = address(c)
            else:
                raise HTTPException(404)
        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=4)
        qr.add_data(payload)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#142329", back_color="white")
        buffer = io.BytesIO()
        img.save(buffer, "PNG")
        return Response(buffer.getvalue(), media_type="image/png")

    @app.get("/api/admin/template", dependencies=[Depends(admin)])
    def template():
        return Response("\ufeff工号,姓名,部门\r\nYG001,张三,市场部\r\nYG002,李四,研发部\r\n".encode("utf-8"), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=roster-template.csv"})

    @app.post("/api/admin/roster/import", dependencies=[Depends(admin)])
    async def import_roster(file: UploadFile = File(...)):
        data = await file.read(5 * 1024 * 1024 + 1)
        if len(data) > 5 * 1024 * 1024:
            raise HTTPException(413, "名单文件请控制在5MB以内")
        try:
            if (file.filename or "").lower().endswith(".xlsx"):
                from openpyxl import load_workbook
                wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
                values = iter(wb.active.values)
                header = [clean(v) for v in next(values)]
                rows = [dict(zip(header, row)) for row in values]
                wb.close()
            else:
                try:
                    decoded = data.decode("utf-8-sig")
                except UnicodeDecodeError:
                    decoded = data.decode("gb18030")
                rows = list(csv.DictReader(io.StringIO(decoded)))
            if len(rows) > 10000:
                raise ValueError("单次最多导入10000人")
            parsed, seen = [], set()
            for i, row in enumerate(rows, 2):
                if not any(v not in (None, "") for v in row.values()):
                    continue
                code = code_key(row.get("工号", row.get("code", "")))
                name = clean(row.get("姓名", row.get("name", "")), 40)
                dept = clean(row.get("部门", row.get("department", "")), 60)
                if not code or not name:
                    raise ValueError(f"第{i}行缺少工号或姓名，请使用名单模板")
                if code in seen:
                    raise ValueError(f"第{i}行工号{code}重复，请修改后重新导入")
                seen.add(code)
                parsed.append((code, name, dept))
            if not parsed:
                raise ValueError("文件中没有可导入的人员")
        except Exception as e:
            raise HTTPException(400, f"名单未导入：{str(e)[:160]}")
        with store.lock, store.connect() as c:
            c.executemany("INSERT INTO roster(code,name,department) VALUES(?,?,?) ON CONFLICT(code) DO UPDATE SET name=excluded.name,department=excluded.department", parsed)
            store.log(c, "roster_import", {"count": len(parsed)})
        return {"ok": True, "count": len(parsed)}

    @app.post("/api/admin/roster/exclude", dependencies=[Depends(admin)])
    async def exclude(request: Request):
        d = await request.json()
        code = code_key(d.get("code"))
        with store.lock, store.connect() as c:
            r = c.execute("SELECT * FROM roster WHERE code=?", (code,)).fetchone()
            if not r:
                p = c.execute("SELECT name,department FROM signins WHERE code=?", (code,)).fetchone()
                if not p:
                    raise HTTPException(404, "人员不存在")
                c.execute("INSERT INTO roster(code,name,department) VALUES(?,?,?)", (code, p[0], p[1]))
            c.execute("UPDATE roster SET excluded=? WHERE code=?", (bool(d.get("excluded")), code))
            store.log(c, "eligibility_changed", {"code": code, "excluded": bool(d.get("excluded"))})
        return {"ok": True}

    @app.post("/api/admin/signin", dependencies=[Depends(admin)])
    async def manual(request: Request):
        d = await request.json()
        code, name = code_key(d.get("code")), clean(d.get("name"), 40)
        if not code or not name:
            raise HTTPException(400, "请填写姓名和工号")
        with store.lock, store.connect() as c:
            result = insert_signin(c, code, name, clean(d.get("department"), 60), "")
            store.log(c, "manual_signin", {"code": code})
        return {"ok": True, "ticket": result["ticket"]}

    @app.post("/api/admin/signin/approve", dependencies=[Depends(admin)])
    async def approve(request: Request):
        d = await request.json()
        with store.lock, store.connect() as c:
            if not c.execute("SELECT 1 FROM signins WHERE id=?", (d.get("id"),)).fetchone():
                raise HTTPException(404)
            c.execute("UPDATE signins SET approved=1 WHERE id=?", (d.get("id"),))
            store.log(c, "manual_verified", {"id": d.get("id")})
        return {"ok": True}

    @app.post("/api/admin/wishes/moderate", dependencies=[Depends(admin)])
    async def moderate(request: Request):
        d = await request.json()
        if d.get("status") not in ("approved", "rejected", "pending"):
            raise HTTPException(400)
        with store.lock, store.connect() as c:
            c.execute("UPDATE wishes SET status=? WHERE id=?", (d["status"], d.get("id")))
            store.log(c, "wish_moderated", d)
        return {"ok": True}

    @app.post("/api/admin/prizes", dependencies=[Depends(admin)])
    async def prize(request: Request):
        d = await request.json()
        title, gift = clean(d.get("title"), 40), clean(d.get("gift"), 100)
        try:
            quantity = int(d.get("quantity", 1))
        except (ValueError, TypeError):
            quantity = 0
        if not title or not gift or not 1 <= quantity <= 10000:
            raise HTTPException(400, "请填写奖项、奖品和有效的数量")
        with store.lock, store.connect() as c:
            c.execute("INSERT INTO prizes VALUES(?,?,?,?)", (uuid.uuid4().hex, title, gift, quantity))
            store.log(c, "prize_created", {"title": title, "quantity": quantity})
        return {"ok": True}

    @app.post("/api/admin/draw/start", dependencies=[Depends(admin)])
    async def draw_start(request: Request):
        d = await request.json()
        animation=d.get("animation","rolling")
        background=str(d.get("background", ""))
        if animation not in ANIMATIONS or (background and not valid_asset(background)):
            raise HTTPException(400,"本轮动画或背景无效")
        try:
            count = int(d.get("count", 1))
        except (ValueError, TypeError):
            raise HTTPException(400, "抽取人数无效")
        with store.lock, store.connect() as c:
            if c.execute("SELECT 1 FROM rounds WHERE status='pending'").fetchone():
                raise HTTPException(409, "上一轮尚未揭晓，请先揭晓或取消")
            s = store.get(c, "settings")
            p = c.execute("SELECT * FROM prizes WHERE id=?", (d.get("prize_id"),)).fetchone()
            if not p:
                raise HTTPException(400, "请先选择奖项")
            awarded = c.execute("SELECT COUNT(*) FROM winners w JOIN rounds r ON r.id=w.round_id WHERE r.prize_id=?", (p["id"],)).fetchone()[0]
            pool = store.pool(c, s["pool_mode"], s["allow_repeat"])
            if count < 1 or count > min(len(pool), p["quantity"] - awarded):
                raise HTTPException(400, f"人数超出范围：可参与{len(pool)}人，奖项剩余{p['quantity']-awarded}份")
            selected = secrets.SystemRandom().sample(pool, count)
            rid = uuid.uuid4().hex
            c.execute("INSERT INTO rounds VALUES(?,?,?,?,?,?,?,?,?,NULL)", (rid, p["id"], p["title"], p["gift"], s["pool_mode"], json.dumps(pool, ensure_ascii=False), json.dumps(selected, ensure_ascii=False), "pending", now()))
            style={"animation":animation,"background":background}
            c.execute("INSERT INTO round_styles VALUES(?,?)",(rid,json.dumps(style)))
            store.set_stage(c, {"scene": "draw", "payload": {"id": rid, "title": p["title"], "gift": p["gift"], "count": count, "rolling": True, "pool": pool,**style}})
            store.log(c, "draw_started", {"round_id": rid, "pool_count": len(pool), "mode": s["pool_mode"], "count": count})
        return {"ok": True}

    @app.post("/api/admin/draw/reveal", dependencies=[Depends(admin)])
    def reveal():
        with store.lock, store.connect() as c:
            r = c.execute("SELECT * FROM rounds WHERE status='pending' LIMIT 1").fetchone()
            if not r:
                raise HTTPException(409, "没有等待揭晓的抽奖")
            selected = json.loads(r["selected"])
            for p in selected:
                c.execute("INSERT INTO winners(round_id,code,name,department,photo,prize_title,gift,created) VALUES(?,?,?,?,?,?,?,?)", (r["id"], p["code"], p["name"], p["department"], p["photo"], r["prize_title"], r["gift"], now()))
            c.execute("UPDATE rounds SET status='revealed',revealed=? WHERE id=?", (now(), r["id"]))
            style_row=c.execute("SELECT config FROM round_styles WHERE round_id=?",(r["id"],)).fetchone()
            style=json.loads(style_row[0]) if style_row else {"animation":"rolling","background":""}
            store.set_stage(c, {"scene": "draw", "payload": {"id": r["id"], "title": r["prize_title"], "gift": r["gift"], "rolling": False, "winners": selected,"pool":json.loads(r["pool"]),**style}})
            store.log(c, "draw_revealed", {"round_id": r["id"], "codes": [p["code"] for p in selected]})
        return {"ok": True}

    @app.post("/api/admin/draw/cancel", dependencies=[Depends(admin)])
    def cancel():
        with store.lock, store.connect() as c:
            c.execute("UPDATE rounds SET status='cancelled' WHERE status='pending'")
            store.set_stage(c, {"scene": "welcome", "payload": {}})
            store.log(c, "draw_cancelled", {})
        return {"ok": True}

    @app.post("/api/admin/stage", dependencies=[Depends(admin)])
    async def change_stage(request: Request):
        d = await request.json()
        if d.get("scene") not in SCENES:
            raise HTTPException(400)
        with store.lock, store.connect() as c:
            if c.execute("SELECT 1 FROM rounds WHERE status='pending'").fetchone():
                raise HTTPException(409, "抽奖进行中，请先揭晓或取消")
            payload = {}
            if d["scene"] == "draw":
                payload={"id":"ready","title":"年会抽奖","gift":"幸运即将揭晓","rolling":False,"winners":[],"animation":"rolling"}
            if d["scene"] == "honor":
                if d.get("preview"):
                    store.set_stage(c,{"scene":"honor","payload":{"title":"荣耀时刻","name":"","honorees":[],"batch_title":"荣耀时刻"}})
                    store.log(c,"stage_changed",{"scene":"honor"})
                    return {"ok":True}
                ids=d.get("honor_ids") or [d.get("honor_id")]
                if not isinstance(ids,list) or not 1<=len(ids)<=500 or any(not isinstance(i,str) for i in ids):
                    raise HTTPException(400,"请选择1至500位表彰人员")
                all_honors={h["id"]:h for h in store.honors(c)}
                if any(i not in all_honors for i in ids):
                    raise HTTPException(400, "请选择荣誉奖项")
                chosen=[{**all_honors[i],"photo":all_honors[i]["resolved_photo"]} for i in dict.fromkeys(ids)]
                payload={**chosen[0],"honorees":chosen,"batch_title":clean(d.get("title"),60) or (chosen[0]["title"] if len({h["title"] for h in chosen})==1 else "荣耀时刻")}
            store.set_stage(c, {"scene": d["scene"], "payload": payload})
            store.log(c, "stage_changed", d)
        return {"ok": True}

    @app.post("/api/admin/honors", dependencies=[Depends(admin)])
    async def honor(request: Request):
        d = await request.json()
        title, name = clean(d.get("title"), 50), clean(d.get("name"), 80)
        if not title or not name:
            raise HTTPException(400, "请填写荣誉名称与获奖者")
        photo = clean(d.get("photo"), 100)
        if photo and (not photo.startswith("/uploads/") or "/" in photo[9:] or not (store.uploads / photo[9:]).is_file()):
            raise HTTPException(400, "照片无效")
        with store.lock, store.connect() as c:
            c.execute("INSERT INTO honors VALUES(?,?,?,?,?)", (uuid.uuid4().hex, title, name, clean(d.get("description"), 500), photo))
            hid=c.execute("SELECT id FROM honors ORDER BY rowid DESC LIMIT 1").fetchone()[0]
            c.execute("INSERT INTO honor_details VALUES(?,?,?)",(hid,code_key(d.get("code")),clean(d.get("department"),60)))
            store.log(c, "honor_created", {"title": title, "name": name})
        return {"ok": True}

    @app.get("/api/admin/honors/template",dependencies=[Depends(admin)])
    def honor_template():
        text="\ufeff荣誉名称,工号,姓名,部门,颁奖词,照片文件\r\n年度优秀员工,YG001,张三,研发部,感谢你的付出,YG001.jpg\r\n年度优秀员工,YG002,李四,市场部,一起共赴新程,YG002.jpg\r\n"
        return Response(text.encode("utf-8"),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=honors-template.csv"})

    @app.post("/api/admin/honors/import",dependencies=[Depends(admin)])
    async def import_honors(file:UploadFile=File(...),photos_zip:UploadFile|None=File(None)):
        data=await file.read(5*1024*1024+1)
        if len(data)>5*1024*1024:
            raise HTTPException(413,"表彰名单不超过5MB")
        photos={}
        try:
            if photos_zip and photos_zip.filename:
                raw=await photos_zip.read(60*1024*1024+1)
                if len(raw)>60*1024*1024:
                    raise ValueError("照片ZIP不超过60MB")
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                    entries=[e for e in archive.infolist() if not e.is_dir()]
                    if len(entries)>1000 or sum(e.file_size for e in entries)>180*1024*1024:
                        raise ValueError("照片ZIP解压大小或文件数量过大")
                    for e in entries:
                        parts=e.filename.replace("\\","/").split("/")
                        if ".." in parts or e.filename.startswith(("/","\\")) or ":" in e.filename:
                            raise ValueError("照片ZIP包含无效路径")
                        name=parts[-1].casefold()
                        if Path(name).suffix not in (".jpg",".jpeg",".png",".webp"):
                            continue
                        if name in photos or e.file_size>10*1024*1024:
                            raise ValueError("照片文件名重复或照片超过10MB")
                        # Validate all images before mutating the event.
                        photos[name]=image_bytes(archive.read(e))
            if (file.filename or "").lower().endswith(".xlsx"):
                from openpyxl import load_workbook
                wb=load_workbook(io.BytesIO(data),read_only=True,data_only=True)
                values=iter(wb.active.values)
                headers=[clean(v) for v in next(values)]
                rows=[dict(zip(headers,r)) for r in values]
                wb.close()
            else:
                try: text=data.decode("utf-8-sig")
                except UnicodeDecodeError: text=data.decode("gb18030")
                rows=list(csv.DictReader(io.StringIO(text)))
            parsed=[]
            if len(rows)>500:
                raise ValueError("单次最多导入500位表彰人员")
            for index,r in enumerate(rows,2):
                if not any(v not in (None,"") for v in r.values()): continue
                title=clean(r.get("荣誉名称",r.get("奖项",r.get("title"))),50)
                name=clean(r.get("姓名",r.get("name")),80)
                if not title or not name:
                    raise ValueError(f"第{index}行缺少荣誉名称或姓名")
                photo_name=str(r.get("照片文件",r.get("photo", "")) or "").strip().casefold()
                if photo_name and photo_name not in photos:
                    raise ValueError(f"第{index}行照片{photo_name}未在ZIP中找到；使用签到照片时请将照片文件列留空")
                parsed.append((title,code_key(r.get("工号",r.get("code"))),name,clean(r.get("部门",r.get("department")),60),clean(r.get("颁奖词",r.get("description")),500),photo_name))
            if not parsed: raise ValueError("表彰名单为空")
        except Exception as e:
            raise HTTPException(400,"未导入："+str(e)[:180])
        files={}
        with store.lock,store.connect() as c:
            for title,code,name,dept,description,photo_name in parsed:
                path=""
                if photo_name:
                    if photo_name not in files: files[photo_name]=save_photo(photos[photo_name])
                    path=files[photo_name]
                hid=uuid.uuid4().hex
                c.execute("INSERT INTO honors VALUES(?,?,?,?,?)",(hid,title,name,description,path))
                c.execute("INSERT INTO honor_details VALUES(?,?,?)",(hid,code,dept))
            store.log(c,"honors_imported",{"count":len(parsed)})
            missing=sum(not h["resolved_photo"] for h in store.honors(c))
        return {"ok":True,"count":len(parsed),"missing_photos":missing}

    @app.post("/api/admin/assets", dependencies=[Depends(admin)])
    async def asset(request: Request, file: UploadFile = File(...)):
        data = await file.read(80 * 1024 * 1024 + 1)
        if len(data) > 80 * 1024 * 1024:
            raise HTTPException(413, "文件请控制在80MB以内")
        if request.query_params.get("kind") == "photo":
            return {"path": save_photo(data)}
        if request.query_params.get("kind") in ("background","mask"):
            return {"path":save_visual(data,request.query_params.get("kind")=="mask")}
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in (".mp3", ".wav", ".ogg", ".m4a"):
            raise HTTPException(400, "请上传MP3、WAV、OGG或M4A音频")
        path = "/uploads/" + uuid.uuid4().hex + suffix
        (store.uploads / path.split("/")[-1]).write_bytes(data)
        with store.lock, store.connect() as c:
            c.execute("INSERT INTO music VALUES(?,?,?)", (uuid.uuid4().hex, clean(Path(file.filename).stem, 80), path))
            store.log(c, "music_added", {"title": clean(file.filename)})
        return {"ok": True, "path": path}

    @app.post("/api/admin/audio", dependencies=[Depends(admin)])
    async def audio(request: Request):
        d = await request.json()
        with store.lock, store.connect() as c:
            a = store.get(c, "audio")
            if "music_id" in d:
                m = c.execute("SELECT path FROM music WHERE id=?", (d["music_id"],)).fetchone()
                if not m:
                    raise HTTPException(400, "请选择音乐")
                a["path"] = m[0]
            if "playing" in d:
                a["playing"] = bool(d["playing"])
            if "volume" in d:
                try:
                    a["volume"] = max(0, min(1, float(d["volume"])))
                except (ValueError, TypeError):
                    raise HTTPException(400)
            if a["playing"] and not a["path"]:
                raise HTTPException(400, "请先选择音乐")
            a["seq"] += 1
            store.put(c, "audio", a)
            store.revision += 1
        return {"ok": True}

    @app.get("/api/admin/export/{kind}", dependencies=[Depends(admin)])
    def export(kind: str):
        with store.lock, store.connect() as c:
            if kind == "winners":
                rows = [dict(r) for r in c.execute("SELECT prize_title,gift,code,name,department,created FROM winners ORDER BY id")]
                fields = ["prize_title", "gift", "code", "name", "department", "created"]
                headers = ["奖项", "奖品", "工号", "姓名", "部门", "中奖时间"]
            elif kind == "signins":
                rows = store.people(c)
                fields, headers = ["code", "name", "department", "verified", "created"], ["工号", "姓名", "部门", "已核验", "签到时间"]
            else:
                raise HTTPException(404)
            stream = io.StringIO(newline="")
            writer = csv.writer(stream)
            writer.writerow(headers)
            for row in rows:
                values = []
                for f in fields:
                    v = str(row.get(f, ""))
                    if v.startswith(("=", "+", "-", "@", "\t", "\r")):
                        v = "'" + v
                    values.append(v)
                writer.writerow(values)
        return Response(("\ufeff" + stream.getvalue()).encode("utf-8"), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={kind}.csv"})

    @app.get("/api/admin/backup", dependencies=[Depends(admin)])
    def backup():
        out = io.BytesIO()
        with store.lock, store.connect() as source:
            snap = sqlite3.connect(":memory:")
            source.backup(snap)
            try:
                database = snap.serialize()
            finally:
                snap.close()
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("event.sqlite3", database)
                for file in store.uploads.iterdir():
                    if file.is_file():
                        z.write(file, "uploads/" + file.name)
        return Response(out.getvalue(), media_type="application/zip", headers={"Content-Disposition": "attachment; filename=yugui-event-backup.zip"})

    app.mount("/static", StaticFiles(directory=assets), name="static")
    app.mount("/uploads", StaticFiles(directory=store.uploads), name="uploads")
    return app
