import concurrent.futures
import csv
import io
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import create_app, wifi_payload


@pytest.fixture
def system(tmp_path):
    app = create_app(tmp_path, Path(__file__).parents[1] / "web", admin_token="test-admin")
    client = TestClient(app)
    with app.state.store.connect() as c:
        key = app.state.store.get(c, "join_key")
    return app, client, {"X-Admin-Token": "test-admin"}, {"X-Event-Key": key}


def photo():
    out = io.BytesIO()
    Image.new("RGB", (100, 100), "#477d65").save(out, "JPEG")
    return out.getvalue()


def sign(client, headers, code="YG001", name="张三"):
    return client.post("/api/signin", headers=headers, data={"code": code, "name": name}, files={"photo": ("face.jpg", photo(), "image/jpeg")})


def roster(client, headers, content="工号,姓名,部门\nYG001,张三,研发部\nYG002,李四,市场部\nYG003,王五,销售部\n"):
    return client.post("/api/admin/roster/import", headers=headers, files={"file": ("roster.csv", content.encode("utf-8-sig"), "text/csv")})


def state(client, headers):
    r = client.get("/api/admin/state", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_signin_photo_identity_dedup_and_moderation(system):
    app, client, admin, join = system
    assert roster(client, admin).status_code == 200
    r = sign(client, join)
    assert r.status_code == 200, r.text
    assert r.json()["verified"]
    assert sign(client, join).status_code == 409
    assert sign(client, join, "OUTSIDE", "访客").json()["verified"] is False
    s = state(client, admin)
    assert len(s["pool"]) == 1
    assert len(s["people"]) == 2
    with app.state.store.connect() as c:
        path = c.execute("SELECT photo FROM signins WHERE code='YG001'").fetchone()[0]
    image = Image.open(app.state.store.uploads / path.split("/")[-1])
    assert image.format == "JPEG"
    auth = {**join, "Authorization": "Bearer " + r.json()["token"]}
    assert client.post("/api/wishes", headers=auth, json={"text": "新年一起闪耀<script>alert(1)</script>"}).status_code == 200
    assert not client.get("/api/stage").json()["wishes"]
    wid = state(client, admin)["wishes"][0]["id"]
    client.post("/api/admin/wishes/moderate", headers=admin, json={"id": wid, "status": "approved"})
    assert len(client.get("/api/stage").json()["wishes"]) == 1


def test_all_three_pools_exclusion_and_manual_verification(system):
    _, client, admin, join = system
    roster(client, admin)
    sign(client, join)
    sign(client, join, "YG002", "名字不符")
    sign(client, join, "GUEST", "嘉宾")
    for mode, n in [("imported", 3), ("signed", 3), ("verified", 1)]:
        client.post("/api/admin/settings", headers=admin, json={"pool_mode": mode})
        assert len(state(client, admin)["pool"]) == n
    guest = next(p for p in state(client, admin)["people"] if p["code"] == "GUEST")
    client.post("/api/admin/signin/approve", headers=admin, json={"id": guest["id"]})
    assert len(state(client, admin)["pool"]) == 2
    client.post("/api/admin/roster/exclude", headers=admin, json={"code": "YG001", "excluded": True})
    assert [p["code"] for p in state(client, admin)["pool"]] == ["GUEST"]


def test_draw_snapshot_reveal_quota_and_no_repeat(system):
    app, client, admin, join = system
    roster(client, admin)
    sign(client, join)
    sign(client, join, "YG002", "李四")
    client.post("/api/admin/prizes", headers=admin, json={"title": "一等奖", "gift": "耳机", "quantity": 3})
    pid = state(client, admin)["prizes"][0]["id"]
    assert client.post("/api/admin/draw/start", headers=admin, json={"prize_id": pid, "count": 2}).status_code == 200
    assert client.post("/api/admin/draw/start", headers=admin, json={"prize_id": pid, "count": 1}).status_code == 409
    assert client.post("/api/admin/stage", headers=admin, json={"scene": "welcome"}).status_code == 409
    sign(client, join, "YG003", "王五")
    stage = client.get("/api/stage").json()["stage"]
    assert stage["payload"]["rolling"]
    assert "winners" not in stage["payload"]
    assert len(stage["payload"]["pool"]) == 2
    assert client.post("/api/admin/draw/reveal", headers=admin).status_code == 200
    assert client.post("/api/admin/draw/reveal", headers=admin).status_code == 409
    s = state(client, admin)
    assert {w["code"] for w in s["winners"]} == {"YG001", "YG002"}
    assert [p["code"] for p in s["pool"]] == ["YG003"]
    assert client.post("/api/admin/draw/start", headers=admin, json={"prize_id": pid, "count": 2}).status_code == 400
    assert client.post("/api/admin/draw/start", headers=admin, json={"prize_id": pid, "count": 1}).status_code == 200
    assert client.post("/api/admin/draw/cancel", headers=admin).status_code == 200
    assert len(state(client, admin)["winners"]) == 2
    reloaded = create_app(app.state.store.directory, Path(__file__).parents[1] / "web", admin_token="test-admin")
    assert len(state(TestClient(reloaded), admin)["winners"]) == 2


def test_persist_pending_draw_after_restart(system):
    app, client, admin, join = system
    client.post("/api/admin/settings", headers=admin, json={"pool_mode": "signed"})
    sign(client, join)
    client.post("/api/admin/prizes", headers=admin, json={"title": "幸运奖", "gift": "礼盒", "quantity": 1})
    pid = state(client, admin)["prizes"][0]["id"]
    client.post("/api/admin/draw/start", headers=admin, json={"prize_id": pid, "count": 1})
    restored = TestClient(create_app(app.state.store.directory, Path(__file__).parents[1] / "web", admin_token="test-admin"))
    assert state(restored, admin)["pending"]
    assert restored.post("/api/admin/draw/reveal", headers=admin).status_code == 200
    assert len(state(restored, admin)["winners"]) == 1


def test_import_atomic_xlsx_and_exports(system):
    _, client, admin, join = system
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.append(["工号", "姓名", "部门"])
    wb.active.append(["001", "张三", "研发部"])
    stream = io.BytesIO()
    wb.save(stream)
    assert client.post("/api/admin/roster/import", headers=admin, files={"file": ("roster.xlsx", stream.getvalue())}).status_code == 200
    assert roster(client, admin, "工号,姓名\n002,李四\n002,王五\n").status_code == 400
    assert len(state(client, admin)["roster"]) == 1
    client.post("/api/admin/signin", headers=admin, json={"code": "=FORMULA()", "name": "测试"})
    out = client.get("/api/admin/export/signins", headers=admin)
    assert out.status_code == 200
    assert "'=FORMULA()" in out.text
    backup = client.get("/api/admin/backup", headers=admin)
    z = zipfile.ZipFile(io.BytesIO(backup.content))
    assert "event.sqlite3" in z.namelist()
    assert z.read("event.sqlite3").startswith(b"SQLite format 3")


def test_permissions_validation_and_wifi_escaping(system):
    app, client, admin, join = system
    remote = TestClient(app, client=("192.168.1.40", 1234))
    assert remote.get("/api/admin/state", headers=admin).status_code == 403
    assert remote.get("/control?token=test-admin").status_code == 403
    assert remote.get("/api/stage").status_code == 403
    assert client.get("/api/admin/state").status_code == 403
    assert client.get("/api/public").status_code == 403
    assert sign(client, join).status_code == 200
    assert client.post("/api/admin/settings", headers=admin, json={"advertised_ip": "127.0.0.1"}).status_code == 400
    assert client.post("/api/admin/settings", headers=admin, json={"title": ""}).status_code == 400
    assert client.post("/api/admin/settings", headers={**admin, "Origin": "http://evil.test"}, json={}).status_code == 403
    assert client.post("/api/signin", headers=join, data={"code": "BAD", "name": "坏照片"}, files={"photo": ("x.jpg", b"not an image")}).status_code == 400
    assert wifi_payload('年会;WiFi', 'a:b\\c"d') == 'WIFI:T:WPA;S:年会\\;WiFi;P:a\\:b\\\\c\\"d;H:false;;'
    client.post("/api/admin/settings", headers=admin, json={"wifi_ssid": "年会WiFi", "wifi_password": "12345678", "advertised_ip": "192.168.1.20"})
    assert client.get("/api/qr/wifi").content.startswith(b"\x89PNG")
    assert "192.168.1.20" in state(client, admin)["join_url"]


def test_160_people_concurrent_signin_and_duplicate_race(system):
    _, client, admin, join = system
    client.post("/api/admin/settings", headers=admin, json={"pool_mode": "signed"})
    def submit(i):
        return sign(client, join, f"YG{i:03d}", f"员工{i:03d}").status_code
    with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
        statuses = list(pool.map(submit, range(160)))
    assert statuses == [200] * 160
    s = state(client, admin)
    assert len(s["people"]) == len(s["pool"]) == 160
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        duplicates = list(pool.map(lambda _: sign(client, join, "RACE", "重复提交").status_code, range(12)))
    assert duplicates.count(200) == 1
    assert duplicates.count(409) == 11


def test_honor_audio_and_registration_switch(system):
    _, client, admin, join = system
    client.post("/api/admin/settings", headers=admin, json={"registration_open": False})
    assert sign(client, join).status_code == 409
    client.post("/api/admin/honors", headers=admin, json={"title": "年度之星", "name": "张三", "description": "感谢每一份努力"})
    hid = state(client, admin)["honors"][0]["id"]
    assert client.post("/api/admin/stage", headers=admin, json={"scene": "honor", "honor_id": hid}).status_code == 200
    assert client.get("/api/stage").json()["stage"]["payload"]["name"] == "张三"
    assert client.post("/api/admin/audio", headers=admin, json={"playing": True}).status_code == 400


def test_qr_image_decodes_to_exact_wifi_credentials_and_signin_url(system):
    zxing = pytest.importorskip("zxingcpp")
    _, client, admin, _ = system
    ssid, password = '昱圭;年会:WiFi', 'a:b;123\\"'
    client.post("/api/admin/settings", headers=admin, json={"wifi_ssid": ssid, "wifi_password": password, "advertised_ip": "192.168.2.15"})
    for kind, expected in [("wifi", wifi_payload(ssid, password)), ("signin", state(client, admin)["join_url"])]:
        decoded = zxing.read_barcode(Image.open(io.BytesIO(client.get("/api/qr/" + kind).content)))
        assert decoded and decoded.text == expected


def test_wifi_credentials_preserve_fullwidth_characters_and_spaces(system):
    _, client, admin, _ = system
    ssid, password = ' 昱圭；年会Ａ ', ' 密码ＡＢＣ;123 '
    client.post("/api/admin/settings", headers=admin, json={"wifi_ssid": ssid, "wifi_password": password})
    settings = state(client, admin)["settings"]
    assert settings["wifi_ssid"] == ssid
    assert settings["wifi_password"] == password
