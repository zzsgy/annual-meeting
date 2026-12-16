import hashlib,json,sqlite3,time,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
target=ROOT/'dist/昱圭年会签到抽奖系统'
with sqlite3.connect(target/'data/event.sqlite3') as c:
    key=json.loads(c.execute("SELECT value FROM meta WHERE key='join_key'").fetchone()[0])
    counts={t:c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in ('signins','roster','winners','wishes','honors')}
    photos=[r[0] for r in c.execute("SELECT photo FROM signins WHERE photo<>''")]
    assert all((target/'data/uploads'/Path(p).name).is_file() for p in photos)
    assert len(json.loads(c.execute("SELECT value FROM meta WHERE key='presentation'").fetchone()[0]))==6
found=None
for port in range(8765,8785):
    try:
        base='http://127.0.0.1:'+str(port)
        health=json.load(urllib.request.urlopen(base+'/api/health',timeout=1))
        if health.get('version')!='0.2.0':continue
        req=urllib.request.Request(base+'/api/public',headers={'X-Event-Key':key})
        assert json.load(urllib.request.urlopen(req,timeout=2))['count']==counts['signins']
        assert b'global-stage-bar' in urllib.request.urlopen(base+'/static/upgrade.js').read()
        assert b'shapeFaces' in urllib.request.urlopen(base+'/static/stage.js').read()
        found=port;break
    except Exception:continue
assert found,'未检测到已启动的v0.2.0服务'
report=json.loads((ROOT/'qa-output-v2/deployment.json').read_text(encoding='utf-8'))
assert report['preserved_records']==counts
report.update(running_version='0.2.0',port=found,all_signin_photos_preserved=True,all_six_scene_designs_available=True)
(ROOT/'qa-output-v2/deployment.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
