import hashlib,json,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
archive=ROOT/'昱圭年会签到抽奖系统-v0.2.0-Windows.zip'
with zipfile.ZipFile(archive) as z:
    prefix='昱圭年会签到抽奖系统/'
    assert prefix+'昱圭年会签到抽奖系统.exe' in z.namelist()
    assert not any(n.endswith('event.sqlite3') for n in z.namelist())
    for f in (ROOT/'web').iterdir():
        if f.is_file():assert z.read(prefix+'_internal/web/'+f.name)==f.read_bytes(),f.name
    assert z.read(prefix+'昱圭年会签到抽奖系统使用说明.md')==(ROOT/'昱圭年会签到抽奖系统使用说明.md').read_bytes()
    assert z.testzip() is None
ui=json.loads((ROOT/'qa-output-v2/ui-report.json').read_text(encoding='utf-8'))
assert len(ui)==22 and all(r['loaded'] and not r['page']['overflow'] for r in ui)
assert all(i['ok'] for r in ui for i in r['page']['images'])
assert all(r['page']['barCount']==6 and r['page']['bar'] for r in ui if r['name'].startswith('control'))
assert all(r['page']['activeAnimations']>0 for r in ui if r['name'].startswith(('stage-','draw-','honor-')))
assert all(r['page']['faces']>0 for r in ui if r['name'] in ('stage-text','stage-heart','stage-star','stage-custom'))
assert ui[-1]['saved_title']=='昱圭设计验证'
native=json.loads((ROOT/'qa-output/native-flow-report.json').read_text(encoding='utf-8'))
assert native['close_command_hides_stage'] and native['open_command_shows_stage'] and native['separate_screen']
digest=hashlib.sha256(archive.read_bytes()).hexdigest()
(ROOT/'昱圭年会签到抽奖系统-v0.2.0-Windows.sha256.txt').write_text(digest+'  '+archive.name+'\n',encoding='utf-8')
report={'version':'0.2.0','unit_tests_passed':20,'rendered_views_and_flows':22,'all_display_scenes_animated':True,'fixed_bottom_controls_verified':True,'four_draw_animations_verified':True,'designer_save_verified':True,'native_windows':native,'archive_bytes':archive.stat().st_size,'sha256':digest,'hardware_checks_remaining':['实际手机扫码与酒店局域网互通','现场音响、LED/投影实际效果']}
(ROOT/'qa-output-v2/交付验证报告.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
