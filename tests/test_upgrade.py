import io
import json
import sqlite3
import wave
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from backend import create_app
from test_system import system, sign, photo, roster, state


def test_design_validation_persistence_and_preview_does_not_mutate(system):
    app,client,admin,_=system
    original=state(client,admin)["presentation"]["welcome"]
    design=json.loads(json.dumps(original))
    design.update(title_text="昱圭欢乐年会",title_size=100,qr_size=220,background_color="#bf1536",visual_theme="ceremony",title_style="plain")
    design["elements"]["qr"].update(x=60,y=30,w=35,h=50)
    assert client.post('/api/admin/presentation',headers=admin,json={"scene":"welcome","config":design}).status_code==200
    assert client.get('/api/stage').json()['presentation']['welcome']['qr_size']==220
    invalid=json.loads(json.dumps(design));invalid['elements']['title'].update(x=90,w=30)
    assert client.post('/api/admin/presentation',headers=admin,json={"scene":"welcome","config":invalid}).status_code==400
    invalid=json.loads(json.dumps(design));invalid['title_color']='red;position:fixed'
    assert client.post('/api/admin/presentation',headers=admin,json={"scene":"welcome","config":invalid}).status_code==400
    assert client.get('/stage?editor=1&scene=welcome').status_code==200
    assert state(client,admin)['presentation']['welcome']==design
    restored=TestClient(create_app(app.state.store.directory,Path(__file__).parents[1]/'web',admin_token='test-admin'))
    assert state(restored,admin)['presentation']['welcome']['title_text']=='昱圭欢乐年会'


def test_direct_wishes_and_overlay_on_every_scene(system):
    _,client,admin,join=system
    client.post('/api/admin/settings',headers=admin,json={"wishes_auto_approve":True,"wishes_overlay":True})
    p=sign(client,join).json()
    auth={**join,'Authorization':'Bearer '+p['token']}
    assert '已上墙' in client.post('/api/wishes',headers=auth,json={"text":"大家新年快乐<script>window.bad=1</script>"}).json()['message']
    for scene in ('welcome','signin','draw','honor','wishes','standby'):
        r=client.post('/api/admin/stage',headers=admin,json={"scene":scene,"preview":scene=='honor'})
        assert r.status_code==200,r.text
        s=client.get('/api/stage').json()
        assert s['wishes_overlay'] and s['wishes'][0]['name']=='张三'
    client.post('/api/admin/settings',headers=admin,json={'wishes_auto_approve':False})
    client.post('/api/wishes',headers=auth,json={'text':'待审核'})
    assert len(client.get('/api/stage').json()['wishes'])==1


@pytest.mark.parametrize('animation',['rolling','tunnel','sphere','wheel'])
def test_each_draw_style_snapshot_and_restart(system,animation):
    app,client,admin,join=system
    roster(client,admin);sign(client,join)
    bg=client.post('/api/admin/assets?kind=background',headers=admin,files={'file':('bg.jpg',photo())}).json()['path']
    client.post('/api/admin/prizes',headers=admin,json={'title':'幸运奖','gift':'礼物','quantity':1})
    pid=state(client,admin)['prizes'][0]['id']
    assert client.post('/api/admin/draw/start',headers=admin,json={'prize_id':pid,'count':1,'animation':animation,'background':bg}).status_code==200
    p=client.get('/api/stage').json()['stage']['payload'];assert p['animation']==animation and p['background']==bg
    restored=TestClient(create_app(app.state.store.directory,Path(__file__).parents[1]/'web',admin_token='test-admin'))
    assert restored.post('/api/admin/draw/reveal',headers=admin).status_code==200
    p=restored.get('/api/stage').json()['stage']['payload']
    assert p['animation']==animation and p['winners'][0]['code']=='YG001' and p['background']==bg


def test_scene_music_switch_and_silence(system):
    _,client,admin,_=system
    sound=io.BytesIO()
    with wave.open(sound,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(b'\0\0'*8000)
    assert client.post('/api/admin/assets?kind=audio',headers=admin,files={'file':('test.wav',sound.getvalue())}).status_code==200
    s=state(client,admin);mid=s['music'][0]['id']
    cfg=s['presentation']['signin'];cfg.update(music_id=mid,music_volume=.3)
    assert client.post('/api/admin/presentation',headers=admin,json={'scene':'signin','config':cfg}).status_code==200
    client.post('/api/admin/stage',headers=admin,json={'scene':'signin'})
    a=client.get('/api/stage').json()['audio'];assert a['playing'] and a['volume']==.3 and a['path'].endswith('.wav')
    client.post('/api/admin/stage',headers=admin,json={'scene':'wishes'})
    a=client.get('/api/stage').json()['audio'];assert not a['playing'] and a['path']==''


def test_honors_bulk_with_signin_photos_and_group_publish(system):
    _,client,admin,join=system
    sign(client,join);sign(client,join,'YG002','李四')
    content='荣誉名称,工号,姓名,部门,颁奖词,照片文件\n年度之星,YG001,张三,研发部,感谢努力,\n年度之星,YG002,李四,市场部,共赴新程,\n'
    r=client.post('/api/admin/honors/import',headers=admin,files={'file':('honors.csv',content.encode('utf-8-sig'))})
    assert r.status_code==200,r.text
    h=state(client,admin)['honors'];assert len(h)==2 and all(x['resolved_photo'] for x in h)
    assert client.post('/api/admin/stage',headers=admin,json={'scene':'honor','honor_ids':[x['id'] for x in h]}).status_code==200
    p=client.get('/api/stage').json()['stage']['payload'];assert len(p['honorees'])==2 and all(x['photo'] for x in p['honorees'])


def test_honor_zip_images_and_reject_bad_import_atomically(system):
    _,client,admin,_=system
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w') as z:z.writestr('YG008.jpg',photo())
    csv='荣誉名称,工号,姓名,照片文件\n优秀员工,YG008,王五,YG008.jpg\n'
    files={'file':('honors.csv',csv.encode('utf-8-sig')),'photos_zip':('photos.zip',archive.getvalue())}
    r=client.post('/api/admin/honors/import',headers=admin,files=files)
    assert r.status_code==200,r.text
    assert state(client,admin)['honors'][0]['resolved_photo']
    bad='荣誉名称,工号,姓名\n新奖,YG009,赵六\n,YG010,缺奖项\n'
    assert client.post('/api/admin/honors/import',headers=admin,files={'file':('bad.csv',bad.encode('utf-8-sig'))}).status_code==400
    assert len(state(client,admin)['honors'])==1
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w') as z:z.writestr('../escape.jpg',photo())
    files['photos_zip']=('bad.zip',archive.getvalue())
    assert client.post('/api/admin/honors/import',headers=admin,files=files).status_code==400


def test_upgrade_old_metadata_preserves_signins(tmp_path):
    app=create_app(tmp_path,Path(__file__).parents[1]/'web',admin_token='test-admin')
    with app.state.store.connect() as c:
        c.execute("DELETE FROM meta WHERE key='presentation'")
        old=app.state.store.get(c,'settings');old.pop('wishes_auto_approve');old.pop('wishes_overlay');app.state.store.put(c,'settings',old)
        c.execute("INSERT INTO signins(code,name,department,photo,token,created) VALUES('001','历史员工','','','keep-token','2026-12-10')")
    restored=TestClient(create_app(tmp_path,Path(__file__).parents[1]/'web',admin_token='test-admin'))
    s=state(restored,{'X-Admin-Token':'test-admin'})
    assert s['people'][0]['name']=='历史员工' and len(s['presentation'])==6 and not s['settings']['wishes_auto_approve']
