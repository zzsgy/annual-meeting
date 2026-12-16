"""Reversible local upgrade. Run only after the existing program is stopped."""
import json,shutil,sqlite3,zipfile
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
source=(ROOT/'dist-v0.2/昱圭年会签到抽奖系统').resolve()
target=(ROOT/'dist/昱圭年会签到抽奖系统').resolve()
backup=(ROOT/'backups'/('deployed-v0.1.0-'+datetime.now().strftime('%Y%m%d-%H%M%S'))).resolve()
for path in (source,target,backup):
    if not path.is_relative_to(ROOT.resolve()) or path==ROOT.resolve():
        raise RuntimeError('升级路径越出项目目录')
assert (source/'昱圭年会签到抽奖系统.exe').is_file()
assert (source/'_internal/web/upgrade.js').is_file()
backup.mkdir(parents=True)
data=target/'data'
if (data/'event.sqlite3').exists():
    with sqlite3.connect(data/'event.sqlite3') as c,sqlite3.connect(backup/'event.sqlite3') as b:
        c.backup(b)
        before={t:c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in ('signins','roster','winners','wishes','honors')}
    with zipfile.ZipFile(backup/'data-complete.zip','w',zipfile.ZIP_DEFLATED) as z:
        for f in data.rglob('*'):
            if f.is_file():z.write(f,f.relative_to(data))
else:before={}
old_internal=target/'_internal'
old_exe=target/'昱圭年会签到抽奖系统.exe'
# Resolve and check both ends before the directory move.
old_runtime_backup=(backup/'_internal').resolve()
assert old_internal.resolve().is_relative_to(ROOT) and old_runtime_backup.is_relative_to(ROOT)
if old_internal.exists():old_internal.rename(old_runtime_backup)
if old_exe.exists():shutil.copy2(old_exe,backup/old_exe.name)
try:
    shutil.copytree(source/'_internal',target/'_internal')
    for f in source.iterdir():
        if f.is_file():shutil.copy2(f,target/f.name)
except Exception:
    # Keep both runtimes for diagnosis; restore the previous executable/runtime.
    failed=(backup/'failed-new-runtime').resolve()
    assert failed.is_relative_to(ROOT)
    if (target/'_internal').exists():(target/'_internal').rename(failed)
    if old_runtime_backup.exists():old_runtime_backup.rename(target/'_internal')
    if (backup/old_exe.name).exists():shutil.copy2(backup/old_exe.name,old_exe)
    raise
if before:
    with sqlite3.connect(data/'event.sqlite3') as c:
        after={t:c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in before}
    assert before==after,'升级前后活动记录数量不一致'
report={'target':str(target),'backup':str(backup),'preserved_records':before}
(ROOT/'qa-output-v2/deployment.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
