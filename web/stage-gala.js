/* Original local gala presentation. This module never chooses lottery results. */
window.Gala=(()=>{
  const escape=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const theme=(sc,c)=>c.visual_theme&&c.visual_theme!=='auto'?c.visual_theme:['draw','honor','standby'].includes(sc)?'ceremony':'festival';
  const art={festival:'/static/art/festive-red-v3.png',ceremony:'/static/art/ceremony-gold-v3.png'};
  function background(sc,c){return c.background?`url("${c.background}")`:art[theme(sc,c)]?`url("${art[theme(sc,c)]}")`:theme(sc,c)==='aurora'?'radial-gradient(ellipse at 20% 30%,#6c2389,transparent 60%),radial-gradient(ellipse at 85% 90%,#bf385955,transparent 75%),linear-gradient(135deg,#160d39,#350b2b)':'radial-gradient(ellipse at 45% 10%,#f3922330,transparent 65%),radial-gradient(ellipse at 85% 100%,#5a001b90,transparent 80%)'}
  function apply(sc,p,c,s){const r=document.querySelector('#stage-root');r.dataset.theme=theme(sc,c);r.dataset.customBackground=!!c.background;r.dataset.titleStyle=c.title_style||'gilded';r.dataset.phase=sc==='draw'?(p.rolling?'rolling':p.winners?.length?'result':'ready'):sc;
    r.style.setProperty('--title-color',c.title_color);const k=document.querySelector('#scene-kicker'),l=c.elements.title;
    Object.assign(k.style,{left:l.x+'%',top:Math.max(0,l.y-4)+'%',width:l.w+'%',display:l.visible&&c.kicker_visible!==false?'':'none'});
    k.textContent=c.kicker_text||({welcome:'欢 聚 盛 典  ·  同 心 启 新',signin:'每 一 张 笑 脸  ·  都 值 得 珍 藏',draw:p.winners?.length?'幸 运 揭 晓  ·  恭 喜 获 奖':'好 运 将 至  ·  精 彩 即 将 发 生',honor:'星 光 所 至  ·  荣 耀 同 行',wishes:'祝 福 汇 聚  ·  美 好 同 行',standby:'精 彩 不 止  ·  期 待 继 续'})[sc];
  }
  function gift(){return `<div class="gift-art" aria-hidden="true"><div class="gift-halo"></div><div class="gift-body"><i></i></div><div class="gift-lid"><i></i></div><div class="gift-bow left"></div><div class="gift-bow right"></div><div class="gift-knot"></div><div class="gift-spark s1">✦</div><div class="gift-spark s2">✦</div><div class="gift-spark s3">✧</div></div>`}
  function ready(){return `<div class="draw-ready"><div class="prize-orbits"><i></i><i></i><i></i></div>${gift()}<div class="ready-caption">好 运 · 即 将 揭 晓</div><div class="ready-dots"><i></i><i></i><i></i></div></div>`}
  function avatar(p){return p.photo?`<img src="${escape(p.photo)}" alt="${escape(p.name)}">`:`<span>${escape(Array.from(p.name||'昱')[0])}</span>`}
  function wall(people,c,mode){
    const w=c.elements.content.w*19.2,h=c.elements.content.h*10.8,rows=Array.from({length:Math.min(160,Math.max(people.length,mode==='carousel'?24:96))},(_,i)=>people[i%people.length]);
    const radius=Math.min(w*.32,h*.36),tile=Math.max(38,Math.min(74,radius*.24));
    return `<div class="spatial-wall wall-${mode}" style="--face-w:${tile}px;--wall-radius:${radius}px"><div class="wall-orbit"></div><div class="wall-orbit orbit2"></div><div class="wall-stage-shadow"></div><div class="wall-assembly">${rows.map((p,i)=>{
      let x,y,z,angle;
      if(mode==='sphere'){y=1-2*(i+.5)/rows.length;const r=Math.sqrt(1-y*y),a=i*Math.PI*(3-Math.sqrt(5));x=Math.cos(a)*r*radius;z=Math.sin(a)*r*radius;angle=Math.atan2(x,z);y*=radius}
      else if(mode==='helix'){angle=i*.42;x=Math.sin(angle)*radius;z=Math.cos(angle)*radius;y=(i/(rows.length-1)-.5)*h*.62}
      else{const lanes=3,per=Math.ceil(rows.length/lanes),a=(i%per)/per*Math.PI*2;angle=a;x=Math.sin(a)*radius*1.35;z=Math.cos(a)*radius;y=(Math.floor(i/per)-1)*h*.25}
      return `<article class="wall-face" style="transform:translate3d(${x}px,${y}px,${z}px) rotateY(${angle}rad);--arrival:${i%16*.05}s">${avatar(p)}<strong>${escape(p.name)}</strong></article>`}).join('')}</div><div class="wall-mode-caption">${{sphere:'星光相聚',helix:'同心向上',carousel:'笑脸长廊'}[mode]}<span>每一位你，都是盛典的主角</span></div></div>`;
  }
  return {background,apply,ready,wall};
})();
