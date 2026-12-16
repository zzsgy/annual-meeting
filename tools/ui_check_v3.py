"""Render every upgraded scene and exercise the designer against synthetic data."""
import io,json,sys,threading,time,wave,math,struct
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'.deps')]
from backend import create_app
from fastapi.testclient import TestClient
from PIL import Image,ImageDraw
import uvicorn
from PySide6.QtCore import QTimer,QUrl
from PySide6.QtWidgets import QApplication
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineSettings,QWebEnginePage

out=ROOT/'qa-output-v3';out.mkdir(exist_ok=True)
app=create_app(out/'render-data',ROOT/'web',8877,'ui-check-v2');client=TestClient(app);admin={'X-Admin-Token':'ui-check-v2'}
with app.state.store.connect() as c:key=app.state.store.get(c,'join_key')
join={'X-Event-Key':key}
if not client.get('/api/admin/state',headers=admin).json()['people']:
    names=['张晓宇','李若宁','陈思远','王嘉禾','赵一诺','周知行','林沐阳','许星辰','吴语桐','郑安然','孙明轩','何清越','刘书瑶','徐景川','高念初','唐亦凡']
    csv='工号,姓名,部门\n'+'\n'.join(f'YG{i:03d},{n},{["产品设计部","研发中心","市场运营部"][i%3]}' for i,n in enumerate(names))
    client.post('/api/admin/roster/import',headers=admin,files={'file':('roster.csv',csv.encode('utf-8-sig'))})
    for i,n in enumerate(names):
        im=Image.new('RGB',(360,430),['#c9845d','#988362','#6e797b','#a47b67'][i%4]);d=ImageDraw.Draw(im);d.ellipse((90,60,270,240),fill='#f0d5b1');d.rounded_rectangle((35,270,325,600),radius=100,fill=['#7b2035','#514743','#584951'][i%3]);b=io.BytesIO();im.save(b,'JPEG')
        p=client.post('/api/signin',headers=join,data={'code':f'YG{i:03d}','name':n},files={'photo':('photo.jpg',b.getvalue())}).json()
        if i<6:client.post('/api/wishes',headers={**join,'Authorization':'Bearer '+p['token']},json={'text':['新的一年，愿我们一路同行，一起闪耀！','感谢每一份热爱，期待更好的明天。','祝大家新年快乐，好运连连，万事顺意。'][i%3]})
    s=client.get('/api/admin/state',headers=admin).json()
    for w in s['wishes']:client.post('/api/admin/wishes/moderate',headers=admin,json={'id':w['id'],'status':'approved'})
    client.post('/api/admin/prizes',headers=admin,json={'title':'年度幸运奖','gift':'新春心意礼盒','quantity':100})
    csv='荣誉名称,工号,姓名,部门,颁奖词\n'+'\n'.join(f'年度优秀伙伴,YG{i:03d},{n},{["产品设计部","研发中心","市场运营部"][i%3]},感谢每一次并肩同行' for i,n in enumerate(names[:8]))
    client.post('/api/admin/honors/import',headers=admin,files={'file':('honors.csv',csv.encode('utf-8-sig'))})
client.post('/api/admin/settings',headers=admin,json={'title':'昱圭年度盛会','subtitle':'同心同行 · 共赴新程','company':'2026 · 感谢每一位闪耀的你','wifi_ssid':'昱圭年会现场','wifi_password':'YG20261210','advertised_ip':'192.168.1.100','allow_repeat':True,'wishes_auto_approve':True,'wishes_overlay':True})
for sc,cfg in client.get('/api/admin/presentation/defaults',headers=admin).json().items():
    client.post('/api/admin/presentation',headers=admin,json={'scene':sc,'config':cfg})
server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=8877,log_config=None,access_log=False,ws='none'));threading.Thread(target=server.run,daemon=True).start()
while not server.started:time.sleep(.05)
errors=[]
class CheckPage(QWebEnginePage):
    def javaScriptConsoleMessage(self,level,message,line,source):
        if level==QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:errors.append((message,line,source))
qt=QApplication([]);view=QWebEngineView();view.setPage(CheckPage(view));view.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture,False);view.page().setAudioMuted(True);view.resize(1460,940);view.show()
jobs=[('control-overview','control','overview'),('control-draw','control','draw'),('control-honors','control','honors'),('control-wishes','control','wishes'),('control-music','control','music'),('control-designer','control','designer'),('mobile','mobile',''),('stage-welcome','stage','welcome'),('stage-grid','stage','signin'),('stage-text','shape','text'),('stage-heart','shape','heart'),('stage-star','shape','star'),('stage-custom','shape','custom'),('draw-rolling','draw','rolling'),('draw-tunnel','draw','tunnel'),('draw-sphere','draw','sphere'),('draw-wheel','draw','wheel'),('draw-result','reveal',''),('honor-batch','stage','honor'),('stage-wishes','stage','wishes'),('stage-standby','stage','standby'),('designer-save-flow','designer','')]
jobs[9:9]=[('stage-sphere','shape','sphere'),('stage-helix','shape','helix'),('stage-carousel','shape','carousel'),('stage-cycle','shape','cycle')]
jobs[17:17]=[('draw-ready','stage','draw')]
jobs.extend([('stage-aurora','theme','aurora'),('stage-classic','theme','classic'),('stage-plain-title','theme','plain'),('cycle-after-switch','cycle','cycle')])
report=[]
def api(path,d):
    r=client.post('/api/admin/'+path,headers=admin,json=d)
    assert r.status_code==200,(path,r.text)
    return r.json()
def state():return client.get('/api/admin/state',headers=admin).json()

def next_job():
    if not jobs:
        (out/'ui-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');(out/'js-errors.json').write_text(json.dumps(errors,ensure_ascii=False),encoding='utf-8');server.should_exit=True;qt.quit();return
    name,kind,action=jobs.pop(0)
    if kind=='stage':
        d={'scene':action}
        if action=='honor':d['honor_ids']=[h['id'] for h in state()['honors']]
        api('stage',d)
    if kind=='theme':
        cfg=state()['presentation']['welcome']
        if action=='plain':cfg['title_style']='plain'
        else:cfg['visual_theme']=action
        api('presentation',{'scene':'welcome','config':cfg});api('stage',{'scene':'welcome'})
    if kind=='cycle':
        cfg=state()['presentation']['signin'];cfg['wall_mode']='cycle'
        api('presentation',{'scene':'signin','config':cfg});api('stage',{'scene':'signin'})
    if kind=='shape':
        cfg=state()['presentation']['signin'];cfg['wall_mode']=action;cfg['shape_text']='昱圭'
        if action=='custom':
            im=Image.new('RGBA',(450,250),(255,255,255,255));dr=ImageDraw.Draw(im);dr.polygon([(225,10),(280,90),(430,90),(315,150),(350,245),(225,190),(100,245),(130,150),(15,90),(170,90)],fill='black');f=io.BytesIO();im.save(f,'PNG')
            cfg['shape_image']=client.post('/api/admin/assets?kind=mask',headers=admin,files={'file':('star.png',f.getvalue())}).json()['path']
        api('presentation',{'scene':'signin','config':cfg});api('stage',{'scene':'signin'})
    if kind=='draw':
        if state()['pending']:api('draw/cancel',{})
        api('draw/start',{'prize_id':state()['prizes'][0]['id'],'count':3,'animation':action})
    if kind=='reveal':api('draw/reveal',{})
    if kind in ('control','designer'):url='/control?token=ui-check-v2';w,h=1460,940
    elif kind=='mobile':url='/?event='+key;w,h=420,950
    else:url='/stage?muted=1';w,h=1440,810
    view.resize(w,h)
    def loaded(ok):
        view.loadFinished.disconnect(loaded)
        def prepare():
            if kind=='control':view.page().runJavaScript(f"document.querySelector('[data-page={action}]').click()")
            if kind=='designer':
                view.page().runJavaScript("document.querySelector('[data-page=designer]').click();document.querySelector('[data-design=title_text]').value='昱圭设计验证';document.querySelector('[data-design=title_text]').dispatchEvent(new Event('input'));document.querySelector('#design-save').click()")
            def inspect():
                view.grab().save(str(out/(name+'.png')))
                script="""JSON.stringify({title:document.title,text:document.body.innerText.slice(0,2000),width:innerWidth,overflow:document.documentElement.scrollWidth>innerWidth,debug:window.stageDebug||null,connected:!document.querySelector('#connection-error')||document.querySelector('#connection-error').style.display==='none',theme:document.querySelector('#stage-root')?.dataset.theme,background:document.querySelector('#background')?.style.backgroundImage,wallFaces:document.querySelectorAll('.wall-face').length,ready:!!document.querySelector('.draw-ready'),ticker:document.querySelector('#wish-ticker')?.style.display,bar:!!document.querySelector('#global-stage-bar')&&document.querySelector('#global-stage-bar').getBoundingClientRect().bottom<=innerHeight+1,barCount:document.querySelectorAll('[data-global-scene]').length,faces:document.querySelectorAll('.shape-face').length,animationNodes:document.querySelectorAll('.tunnel-face,.sphere-face,.rolling-track,.wheel-disk').length,activeAnimations:document.getAnimations().filter(a=>a.playState==='running').length,images:[...document.images].filter(i=>!i.hidden&&i.offsetWidth).map(i=>({src:i.getAttribute('src'),ok:i.complete&&i.naturalWidth>0}))})"""
                def collected(value):
                    record={'name':name,'loaded':ok,'page':json.loads(value) if value else None}
                    if kind=='designer':record['saved_title']=state()['presentation']['welcome']['title_text']
                    report.append(record);QTimer.singleShot(120,next_job)
                view.page().runJavaScript(script,collected)
            QTimer.singleShot(10000 if kind=='cycle' else 1300 if kind in ('shape','designer') else 700,inspect)
        QTimer.singleShot(1600,prepare)
    view.loadFinished.connect(loaded);view.load(QUrl('http://127.0.0.1:8877'+url))
QTimer.singleShot(100,next_job);qt.exec()
assert all(x['loaded'] and x['page'] and x['page']['connected'] and not x['page']['overflow'] for x in report)
assert all(x['page']['bar'] and x['page']['barCount']==6 for x in report if x['name'].startswith('control'))
assert all(x['page']['faces']>=100 for x in report if x['name'].startswith('stage-') and x['name'].split('-')[-1] in ('text','heart','star','custom'))
assert all(x['page']['animationNodes']>0 for x in report if x['name'].startswith('draw-') and x['name'] not in ('draw-result','draw-ready'))
assert next(x for x in report if x['name']=='designer-save-flow')['saved_title']=='昱圭设计验证'
assert all(x['page']['wallFaces']>=96 for x in report if x['name'] in ('stage-sphere','stage-helix','stage-cycle'))
assert next(x for x in report if x['name']=='stage-carousel')['page']['wallFaces']>=24
assert next(x for x in report if x['name']=='draw-ready')['page']['ready']
assert next(x for x in report if x['name']=='cycle-after-switch')['page']['faces']>=100
assert all(im['ok'] for x in report for im in x['page']['images'])
# Navigating away cancels any pending fetch from the previous page/preview.
assert not [e for e in errors if e[0]!='stage sync Failed to fetch'],errors
print('UI checks passed:',len(report))
