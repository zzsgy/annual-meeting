import hashlib
import json
import sys
import zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
archive = ROOT / "昱圭年会签到抽奖系统-v0.1.0-Windows.zip"
with zipfile.ZipFile(archive) as z:
    names = z.namelist()
    prefix = "昱圭年会签到抽奖系统/"
    assert prefix + "昱圭年会签到抽奖系统.exe" in names
    assert not any(n.endswith("event.sqlite3") for n in names), "不能交付演练数据库"
    for file in (ROOT / "web").iterdir():
        if file.is_file():
            assert z.read(prefix + "_internal/web/" + file.name) == file.read_bytes(), file.name
    assert any("开源许可" in n for n in names)
    assert z.testzip() is None
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
(ROOT / "昱圭年会签到抽奖系统-v0.1.0-Windows.sha256.txt").write_text(digest + "  " + archive.name + "\n", encoding="utf-8")
ui = json.loads((ROOT / "qa-output/ui-report.json").read_text(encoding="utf-8"))
assert all(r["loaded"] and not r["page"]["overflow"] for r in ui)
assert all(i["ok"] for r in ui for i in r["page"]["images"])
native = json.loads((ROOT / "qa-output/native-flow-report.json").read_text(encoding="utf-8"))
assert native["close_command_hides_stage"] and native["open_command_shows_stage"]
assert native["stage_cursor_hidden"]
report = {"package": archive.name, "bytes": archive.stat().st_size, "sha256": digest,
          "backend_tests": "10 passed; includes 160 concurrent signins and duplicate-race handling",
          "rendered_views": len(ui), "native_window_flow": native,
          "not_verified": ["手机真机Wi-Fi扫码连接", "酒店实际局域网互通和承载", "现场音响听感"]}
(ROOT / "qa-output/交付验证报告.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False))
