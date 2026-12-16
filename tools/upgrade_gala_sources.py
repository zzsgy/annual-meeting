"""One-time markup update for the v0.3 design controls."""
from pathlib import Path
root=Path(__file__).resolve().parents[1]
p=root/'web/control.html'
s=p.read_text(encoding='utf-8').replace('FESTIVE EDITION · 0.2.0','GALA EDITION · 0.3.0')
s=s.replace('<h2>背景与动态</h2>', '''<h2>舞台主题</h2><div class="gala-theme-options" id="gala-theme-options"><button type="button" data-gala-theme="auto" class="theme-auto"><b>随场景切换</b><small>签到红金 · 抽奖舞台</small></button><button type="button" data-gala-theme="festival" class="theme-festival"><b>新春红金</b><small>灯笼 · 祥云 · 红绸</small></button><button type="button" data-gala-theme="ceremony" class="theme-ceremony"><b>荣耀舞台</b><small>帷幕 · 聚光 · 金色</small></button><button type="button" data-gala-theme="aurora" class="theme-aurora"><b>星光紫金</b><small>深紫 · 金色光点</small></button></div><div class="field"><label>主题选择</label><select data-design="visual_theme"><option value="auto">随场景自动切换</option><option value="festival">新春红金</option><option value="ceremony">荣耀舞台</option><option value="aurora">星光紫金</option><option value="classic">简洁底色</option></select></div><div class="field"><label>标题风格</label><select data-design="title_style"><option value="gilded">鎏金书法</option><option value="plain">清晰正文</option></select></div><p class="hint">已上传的背景图优先显示；移除背景图片即可使用内置主题。所有素材均在本机。</p><h2>背景与动态</h2>''')
s=s.replace('<option value="grid">动态照片墙</option>', '<option value="grid">动态照片墙</option><option value="sphere">3D头像球体</option><option value="helix">螺旋头像墙</option><option value="carousel">环形照片长廊</option><option value="cycle">多种造型自动轮播</option>')
p.write_text(s,encoding='utf-8')
p=root/'build.py';s=p.read_text(encoding='utf-8').replace('dist-v0.2','dist-v0.3').replace('build-v0.2','build-v0.3');p.write_text(s,encoding='utf-8')
