"""Render the real Qt WebEngine UI against an isolated event; never use production data."""
import io
import json
import sys
import threading
import time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / ".deps")]
from backend import create_app
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
import uvicorn
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWidgets import QApplication
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineSettings

out = ROOT / "qa-output"
out.mkdir(exist_ok=True)
app = create_app(out / "render-data", ROOT / "web", 8876, "ui-check")
client = TestClient(app)
admin = {"X-Admin-Token": "ui-check"}
with app.state.store.connect() as c:
    key = app.state.store.get(c, "join_key")
join = {"X-Event-Key": key}
if not client.get("/api/admin/state", headers=admin).json()["people"]:
    names = ["张晓宇", "李若宁", "陈思远", "王嘉禾", "赵一诺", "周知行", "林沐阳", "许星辰", "吴语桐", "郑安然", "孙明轩", "何清越", "刘书瑶", "徐景川", "高念初", "唐亦凡", "宋时雨", "陆向晚"]
    roster = "工号,姓名,部门\n" + "\n".join(f"YG{i+1:03d},{name},{['产品设计部','研发中心','市场运营部'][i%3]}" for i, name in enumerate(names))
    client.post("/api/admin/roster/import", headers=admin, files={"file": ("sample.csv", roster.encode("utf-8-sig"))})
    for i, name in enumerate(names):
        im = Image.new("RGB", (400, 480), ["#738977", "#b09e7d", "#6b8283", "#9e8b75"][i%4])
        draw = ImageDraw.Draw(im)
        draw.ellipse((100, 70, 300, 270), fill="#e1d3b6")
        draw.rounded_rectangle((50, 300, 350, 600), radius=110, fill="#253f37")
        stream = io.BytesIO()
        im.save(stream, "JPEG")
        r = client.post("/api/signin", headers=join, data={"code": f"YG{i+1:03d}", "name": name}, files={"photo": ("sample.jpg", stream.getvalue(), "image/jpeg")})
        if i < 6:
            auth = {**join, "Authorization": "Bearer " + r.json()["token"]}
            client.post("/api/wishes", headers=auth, json={"text": ["愿新的一年，我们都能奔赴热爱，一起闪闪发光。", "感谢每一次并肩同行，期待下一场精彩！", "把努力写进今天，把美好留给明天。", "祝大家新年快乐，工作顺利，万事胜意。", "很幸运在这里遇见你们，一起共赴新程！", "新的一年，愿每一份认真都被看见。"][i]})
    for w in client.get("/api/admin/state", headers=admin).json()["wishes"]:
        client.post("/api/admin/wishes/moderate", headers=admin, json={"id": w["id"], "status": "approved"})
    for title, gift, qty in [("幸运奖", "新年心意礼盒", 10), ("三等奖", "无线耳机", 5), ("一等奖", "年度惊喜大奖", 1)]:
        client.post("/api/admin/prizes", headers=admin, json={"title": title, "gift": gift, "quantity": qty})
    client.post("/api/admin/honors", headers=admin, json={"title": "年度优秀伙伴", "name": "张晓宇", "description": "以热爱回应每一份期待，以行动点亮每一种可能。", "photo": client.get("/api/admin/state", headers=admin).json()["people"][-1]["photo"]})
client.post("/api/admin/settings", headers=admin, json={"title": "昱圭年度盛会", "subtitle": "同心同行 · 共赴新程", "company": "2026 · 感谢每一位闪耀的你", "wifi_ssid": "昱圭年会现场", "wifi_password": "YG20261210", "advertised_ip": "192.168.1.100"})
server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8876, log_config=None, access_log=False, ws="none"))
threading.Thread(target=server.run, daemon=True).start()
while not server.started:
    time.sleep(.05)
qt = QApplication([])
view = QWebEngineView()
view.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
view.resize(1460, 940)
view.show()
jobs = [
    ("control-overview", "/control?token=ui-check", 1460, 940, None),
    ("control-draw", "/control?token=ui-check", 1460, 940, "document.querySelector('[data-page=draw]').click()"),
    ("mobile-signin", "/?event=" + key, 420, 950, None),
    ("stage-welcome", "/stage?muted=1", 1440, 810, None),
    ("stage-signin", "/stage?muted=1", 1440, 810, "signin"),
    ("stage-wishes", "/stage?muted=1", 1440, 810, "wishes"),
    ("stage-draw", "/stage?muted=1", 1440, 810, "draw"),
    ("stage-honor", "/stage?muted=1", 1440, 810, "honor"),
]
report = []


def next_job():
    if not jobs:
        (out / "ui-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        server.should_exit = True
        qt.quit()
        return
    name, path, width, height, action = jobs.pop(0)
    if action in ("signin", "wishes", "honor"):
        d = {"scene": action}
        if action == "honor":
            d["honor_id"] = client.get("/api/admin/state", headers=admin).json()["honors"][0]["id"]
        client.post("/api/admin/stage", headers=admin, json=d)
    if action == "draw":
        s = client.get("/api/admin/state", headers=admin).json()
        client.post("/api/admin/draw/start", headers=admin, json={"prize_id": s["prizes"][0]["id"], "count": 3})
        client.post("/api/admin/draw/reveal", headers=admin)
    if name == "stage-welcome":
        client.post("/api/admin/stage", headers=admin, json={"scene": "welcome"})
    view.resize(width, height)
    def loaded(ok):
        view.loadFinished.disconnect(loaded)
        def capture():
            if action and action.startswith("document"):
                view.page().runJavaScript(action)
            def inspect():
                view.grab().save(str(out / (name + ".png")))
                view.page().runJavaScript("JSON.stringify({title:document.title,text:document.body.innerText.slice(0,2500),width:innerWidth,overflow:document.documentElement.scrollWidth>innerWidth,images:[...document.images].filter(i=>!i.hidden&&i.offsetWidth).map(i=>({src:i.getAttribute('src'),ok:i.complete&&i.naturalWidth>0}))})", lambda value: report.append({"name": name, "loaded": ok, "page": json.loads(value) if value else None}))
                QTimer.singleShot(250, next_job)
            QTimer.singleShot(700, inspect)
        QTimer.singleShot(1800, capture)
    view.loadFinished.connect(loaded)
    view.load(QUrl("http://127.0.0.1:8876" + path))


QTimer.singleShot(100, next_job)
qt.exec()
