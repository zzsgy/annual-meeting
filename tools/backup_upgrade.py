import json
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
target = ROOT / "backups" / ("v0.1.0-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
target.mkdir(parents=True)
with zipfile.ZipFile(target / "source.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for folder in (ROOT, ROOT / "web", ROOT / "tools", ROOT / "tests"):
        for f in folder.iterdir():
            if f.is_file() and f.suffix in (".py", ".html", ".js", ".css", ".md", ".txt", ".csv"):
                z.write(f, f.relative_to(ROOT))
data = ROOT / "dist" / "昱圭年会签到抽奖系统" / "data"
db = data / "event.sqlite3"
if db.exists():
    with sqlite3.connect(db) as c, sqlite3.connect(target / "event.sqlite3") as dest:
        c.backup(dest)
        print(json.dumps({"pending_draws": c.execute("SELECT COUNT(*) FROM rounds WHERE status='pending'").fetchone()[0], "signins": c.execute("SELECT COUNT(*) FROM signins").fetchone()[0]}))
print(target)
