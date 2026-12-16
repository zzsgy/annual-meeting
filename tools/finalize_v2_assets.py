from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
p=ROOT/"web/mobile.html"
s=p.read_text(encoding="utf-8")
if 'mobile-festive.css' not in s:
    s=s.replace('</head>','<link rel="stylesheet" href="/static/mobile-festive.css"></head>')
p.write_text(s,encoding="utf-8")
p=ROOT/"web/stage.js"
s=p.read_text(encoding="utf-8")
s=s.replace("const pixels=ctx.getImageData(0,0,600,280).data;", "const pixels=ctx.getImageData(Math.floor((600-im.width*ratio)/2)+2,Math.floor((280-im.height*ratio)/2)+2,Math.max(1,Math.floor(im.width*ratio)-4),Math.max(1,Math.floor(im.height*ratio)-4)).data;")
s=s.replace("(sc==='signin'&&c.wall_mode!=='grid')?0:page", "((sc==='signin'&&c.wall_mode!=='grid')||(sc==='draw'&&p.rolling))?0:page")
p.write_text(s,encoding="utf-8")
p=ROOT/'web/stage.css'
s=p.read_text(encoding='utf-8')
if 'wheelSettle' not in s:
    s+='\n#stage-root[data-scene="honor"] .portrait img{object-fit:contain} .portrait img{object-position:50% 25%}.wheel-result .wheel-disk{animation:wheelSettle 3.2s cubic-bezier(.2,.8,.2,1) forwards}@keyframes wheelSettle{from{transform:rotate(0deg)}to{transform:rotate(var(--wheel-stop))}}\n'
p.write_text(s,encoding='utf-8')
(ROOT/'昱圭年会表彰员工模板.csv').write_text('荣誉名称,工号,姓名,部门,颁奖词,照片文件\n年度优秀员工,YG001,张三,研发部,感谢你的付出,\n年度优秀员工,YG002,李四,市场部,一起共赴新程,\n',encoding='utf-8-sig')
