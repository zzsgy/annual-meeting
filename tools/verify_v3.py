"""Check the produced package, all scene renders and source/runtime equality."""
import hashlib,json,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
release=ROOT/'dist-v0.3/昱圭年会签到抽奖系统'
report=json.loads((ROOT/'qa-output-v3/ui-report.json').read_text(encoding='utf-8'))
assert len(report)==31
assert all(r['loaded'] and r['page']['connected'] and not r['page']['overflow'] for r in report)
assert all(im['ok'] for r in report for im in r['page']['images'])
assets=[]
for source in (ROOT/'web').rglob('*'):
    if source.is_file():
        relative=source.relative_to(ROOT/'web');target=release/'_internal/web'/relative
        assert target.is_file() and hashlib.sha256(target.read_bytes()).digest()==hashlib.sha256(source.read_bytes()).digest(),relative
        assets.append(str(relative))
archive=ROOT/'昱圭年会签到抽奖系统-v0.3.0-Windows.zip'
with zipfile.ZipFile(archive) as z:
    assert not any(n.endswith('event.sqlite3') or '/data/uploads/' in n.replace('\\','/') for n in z.namelist())
    assert any(n.endswith('stage-gala.js') for n in z.namelist())
    assert any(n.endswith('festive-red-v3.png') for n in z.namelist())
digest=hashlib.sha256(archive.read_bytes()).hexdigest()
(ROOT/'昱圭年会签到抽奖系统-v0.3.0-Windows.sha256.txt').write_text(digest+'  '+archive.name+'\n',encoding='utf-8')
summary={'version':'0.3.0','rendered_views':len(report),'matching_web_assets':len(assets),'all_visible_images_loaded':True,'archive_contains_no_activity_data':True,'sha256':digest}
(ROOT/'qa-output-v3/verification.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False))
