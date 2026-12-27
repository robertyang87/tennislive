const TYPES={
 elegant:{name:"优雅全能型",player:"费德勒",verdict:"你赢球的样子，比赢球本身更重要。压力越大，你越从容。",traits:["从容","审美在线","全能"],outfit:"经典白+修身剪裁，细节见品味",partner:"不服输型（他负责拼，你负责美）",enemy:"冷静计算型（专克你的节奏）"},
 fighter:{name:"不服输型",player:"纳达尔",verdict:"比分可以落后，气势不能。只要还没结束，你就还有下一分。",traits:["韧性拉满","越挫越勇","体能怪"],outfit:"亮色战袍+护腕，气场先到",partner:"优雅全能型（攻守兼备）",enemy:"暴力美学型（不给你磨的机会）"},
 calculator:{name:"冷静计算型",player:"德约科维奇",verdict:"你不靠爆发，靠把每一分都算清楚。别人上头时，你最清醒。",traits:["冷静","逻辑强","后程发力"],outfit:"深色极简+功能面料，低调但专业",partner:"大心脏女王型（关键分有人兜底）",enemy:"艺术家型（不按套路出牌）"},
 power:{name:"暴力美学型",player:"阿尔卡拉斯 / 萨巴伦卡",verdict:"你的字典里没有“稳一点”。要么制胜分，要么上集锦。",traits:["爆发力","敢打敢拼","观赏性拉满"],outfit:"撞色+短款，跑动时自带风",partner:"防守反击型（你攻他守）",enemy:"冷静计算型（专等你失误）"},
 queen:{name:"Queen 型",player:"郑钦文",verdict:"你不等人让路。目标定好了，就一路打过去，姿态还要好看。",traits:["目标感强","大场面选手","自带气场"],outfit:"红黑配色+利落马尾，女王出街",partner:"不服输型（两个狠人组队）",enemy:"防守反击型（磨你的耐心）"},
 defender:{name:"防守反击型",player:"高芙 / 穆雷",verdict:"你最擅长把对手拖进自己的节奏。跑不死你，也打不穿你。",traits:["耐心","脚步快","后发制人"],outfit:"清爽浅色+透气裙裤，跑满全场",partner:"暴力美学型（你守他攻）",enemy:"Queen 型（不给你喘息）"},
 artist:{name:"艺术家型",player:"巴蒂 / 孟菲尔斯",verdict:"你打球像即兴演出。切削、放小球、胯下击球——快乐比比分重要。",traits:["球商高","花活多","享受比赛"],outfit:"复古拼色+个性配饰，回头率拉满",partner:"冷静计算型（一个浪一个稳）",enemy:"不服输型（把你的花活全救回来）"},
 clutch:{name:"大心脏女王型",player:"小威廉姆斯",verdict:"越是关键分，你越敢下手。天生为大场面而生。",traits:["关键分不手软","统治力","气场两米八"],outfit:"全黑或亮片元素，决赛夜造型",partner:"冷静计算型（稳住局面等你收割）",enemy:"优雅全能型（用节奏化解你的力量）"}
};
const Q=[
 ["决胜盘抢十，8–9 落后，轮到你发球。你会？",[
   ["拼一记大角度 ACE，输也要站着输",["clutch","power"]],
   ["稳发进区，先把这一分拿下来再说",["calculator","defender"]],
   ["深呼吸，按自己的节奏慢慢来",["queen","elegant"]],
   ["发个带切削的怪球，出其不意",["artist","fighter"]]]],
 ["朋友约你打球，你选球衣的标准是？",[
   ["好看第一，拍照要出片",["elegant","artist"]],
   ["功能第一，口袋和透气最重要",["defender","calculator"]],
   ["气场第一，上场就要压住对方",["queen","clutch"]],
   ["亮色第一，跑起来要有风",["power","fighter"]]]],
 ["工作中遇到强劲对手，你的第一反应是？",[
   ["越强越兴奋，就想正面刚",["fighter","power"]],
   ["先研究对方弱点，再制定计划",["calculator","artist"]],
   ["做好自己的事，节奏不乱",["defender","elegant"]],
   ["目标不变，谁来都一样打",["queen","clutch"]]]],
 ["你最受不了哪种输法？",[
   ["明明能赢，却因为保守输掉",["power","clutch"]],
   ["被对手磨到没脾气，活活耗死",["queen","artist"]],
   ["关键分手软，赛后越想越气",["fighter","calculator"]],
   ["打得难看，赢了也不开心",["artist","elegant"]]]],
 ["周末你更想怎么过？",[
   ["约球+拍照，运动也要有仪式感",["elegant","queen"]],
   ["挑战新项目，越刺激越好",["power","artist"]],
   ["按计划训练/学习，稳步升级",["calculator","fighter"]],
   ["和朋友组队比赛，赢了请喝奶茶",["defender","clutch"]]]],
 ["比赛里观众开始嘘你，你会？",[
   ["对着看台怒吼，把气势吼回来",["clutch","power"]],
   ["装听不见，专注下一分",["defender","calculator"]],
   ["越嘘越来劲，专打给他们看",["fighter","queen"]],
   ["笑一笑，用一个神仙球回应",["artist","defender"]]]],
 ["选一位双打搭档，你选？",[
   ["网前杀手，负责终结",["power","clutch"]],
   ["底线铁闸，怎么打都不失误",["defender","calculator"]],
   ["默契型，不用说话就懂你",["elegant","artist"]],
   ["斗志型，落后时能把你喊醒",["fighter","queen"]]]],
 ["如果只能留一句座右铭，你选？",[
   ["优雅，永不过时",["elegant","artist"]],
   ["还没结束，就不算输",["fighter","defender"]],
   ["冷静的人，笑到最后",["calculator","queen"]],
   ["大场面，就是为我准备的",["clutch","power"]]]]
];
const QIMG=["img/queen.jpg","img/hero.jpg","img/clutch.jpg","img/artist.jpg","img/defender.jpg","img/dive.jpg","img/calculator.jpg","img/elegant.jpg"];
const RIMG={elegant:"img/elegant.jpg",calculator:"img/calculator.jpg",artist:"img/artist.jpg",fighter:"img/dive.jpg",defender:"img/defender.jpg",queen:"img/queen.jpg",clutch:"img/clutch.jpg",power:"img/hero.jpg"};

// Only the eight choices live in memory. Recompute on finish so edits never stack.
const keys=Object.keys(TYPES);
function outcome(answers){
  const score={};
  keys.forEach(k=>score[k]=0);
  answers.forEach((choice,i)=>{
    const pair=Q[i][1][choice][1];
    score[pair[0]]+=2;
    score[pair[1]]++;
  });
  const key=keys.reduce((a,b)=>score[b]>score[a]?b:a);
  return {key,match:Math.min(98,72+score[key]*2)};
}
const $=id=>document.getElementById(id);
const text=(id,value)=>{$(id).textContent=value};
const on=(id,action)=>$(id).addEventListener('click',action);
const short=s=>s.split('（')[0];
const focusY={"img/queen.jpg":23,"img/clutch.jpg":25,"img/elegant.jpg":33,"img/hero.jpg":45,"img/calculator.jpg":28,"img/artist.jpg":56,"img/dive.jpg":58,"img/defender.jpg":58};
let current='start',answers=[],idx=0,locked=false,result,fromCard=false,friend=null;
let epoch=0;
function show(id){
  epoch++;
  $(current).hidden=true;
  current=id;
  document.querySelector('main').classList.toggle('home',id==='start');
  $(id).hidden=false;
  const heading=$(id).querySelector('h1,h2');
  if(heading)heading.focus();
  window.scrollTo(0,0);
}
function picture(id,src){
  const img=$(id);
  img.style.objectPosition='50% '+focusY[src]+'%';
  img.src=src;
}
function begin(){
  idx=0;
  answers=[];
  render();
}
on('go',begin);
on('play',begin);
on('again',begin);
on('rules',()=>show('info'));
document.querySelectorAll('[data-home]').forEach(b=>b.addEventListener('click',()=>show('start')));
document.querySelectorAll('[data-result]').forEach(b=>b.addEventListener('click',()=>show('result')));
on('prev',()=>{
  if(locked)return;
  if(idx===0){show('start');return}
  idx--;render();
});
on('edit',()=>{idx=7;render()});
function render(){
  locked=false;
  picture('qimg',QIMG[idx]);
  text('prev',idx?'上一题':'首页');
  text('count','0'+(idx+1));
  $('bar').innerHTML=Q.map((_,j)=>'<i class="'+(j<idx?'past':j===idx?'now':'')+'"></i>').join('');
  text('qtext',Q[idx][0]);
  $('qtext').setAttribute('aria-label','第'+(idx+1)+'题，共8题。'+Q[idx][0]);
  text('opts','');
  Q[idx][1].forEach((opt,i)=>{
    const b=document.createElement('button');
    b.className='opt';
    b.setAttribute('aria-pressed',String(answers[idx]===i));
    const label=document.createElement('b');
    label.textContent='ABCD'[i];
    b.appendChild(label);
    b.appendChild(document.createTextNode(opt[0]));
    b.addEventListener('click',()=>{
      if(locked||current!=='quiz')return;
      locked=true;
      document.querySelector("#bar .now").classList.add("picked");
      answers[idx]=i;
      document.querySelectorAll('.opt').forEach(el=>el.setAttribute('aria-pressed',String(el===b)));
      setTimeout(()=>{if(++idx===Q.length)finish();else render()},280);
    });
    $('opts').appendChild(b);
  });
  show('quiz');
  $('qtext').classList.remove('step');
  void $('qtext').offsetWidth;
  $('qtext').classList.add('step');
}
function finish(){
  result=outcome(answers);
  const t=TYPES[result.key];
  picture('rimg',RIMG[result.key]);
  text('rname',t.name);
  text('rplayer','匹配球员 · '+t.player);
  text('rmatch',result.match+'%');
  text('rverdict',t.verdict);
  ['partner','enemy','outfit'].forEach(k=>text(k,t[k]));
  text('rtraits','');
  t.traits.forEach(trait=>{
    const tag=document.createElement('span');
    tag.textContent='#'+trait;
    $('rtraits').appendChild(tag);
  });
  show('result');
}

// Test each direction independently: the original partner/enemy tables are asymmetric.
function compare(a,b){
  const one=TYPES[a],two=TYPES[b];
  const likes=short(one.partner)===two.name,liked=short(two.partner)===one.name;
  const fears=short(one.enemy)===two.name,feared=short(two.enemy)===one.name;
  const headline=a===b?'同款球风':likes&&liked?'双向最佳搭档':
    (likes||liked)&&(fears||feared)?'亦敌亦友':likes||liked?'最佳搭档':
    fears||feared?'球场天敌':'混搭组合';
  const reasons=[];
  if(likes)reasons.push('你的最佳搭档是'+one.partner);
  if(liked)reasons.push('对方的最佳搭档是'+two.partner);
  if(fears)reasons.push('你的天敌是'+one.enemy);
  if(feared)reasons.push('对方的天敌是'+two.enemy);
  if(!reasons.length)reasons.push(a===b?'你们都是'+one.name+'，谁先上网，谁守底线？':
    '你擅长的风格是「'+one.traits[0]+'」，对方是「'+two.traits[0]+'」。要不要换个站位试试？');
  return {headline,reasons};
}
on('pair',()=>{
  text('people','');text('relation','');
  friend=null;
  text('together','邀请球友来测');
  keys.forEach(k=>{
    const b=document.createElement('button'),img=document.createElement('img');
    b.className='person';
    b.setAttribute('aria-pressed','false');
    img.src=RIMG[k];img.alt='';
    b.appendChild(img);b.appendChild(document.createTextNode(TYPES[k].name));
    b.addEventListener('click',()=>{
      friend=k;
      document.querySelectorAll('.person').forEach(el=>el.setAttribute('aria-pressed',String(el===b)));
      const pair=compare(result.key,k);
      text('relation','');
      [pair.headline].concat(pair.reasons).forEach((s,i)=>{
        const el=document.createElement(i?'p':'h3');
        el.textContent=s;
        $('relation').appendChild(el);
      });
      text('together','生成双人卡');
      if($('together').getBoundingClientRect().bottom>innerHeight)$('together').scrollIntoView(false);
    });
    $('people').appendChild(b);
  });
  show('compare');
});
function copyText(){
  const t=TYPES[result.key];
  return '我是「'+t.name+'」，匹配球员：'+t.player+'（契合度 '+result.match+'%）\n'+t.verdict+
    '\n最佳双打搭档：'+t.partner+'\n你是哪种网球人格？咱俩是搭档，还是天敌？';
}
function comment(){
  fromCard=current==='card';
  text('message',copyText());
  const ok=can('interactionOpenApi',9490);
  $('route').hidden=!ok;
  $('route').disabled=false;
  text('tip',ok?'将离开测试并打开评论草稿，由你确认发送。':'可截图留存，或在笔记评论区写下你的人格。');
  show('comment');
}
on('draft',comment);on('words',comment);
on('cancel',()=>show(fromCard?'card':'result'));
on('route',async()=>{
  const stamp=epoch;
  $('route').disabled=true;
  try{
    const res=await timed(api().interactionOpenApi({payload:{action:'post_comment',content:copyText()},saveToAlbum:false}));
    if(!res||!res.routed)throw Error();
    if(epoch===stamp)text('tip','请在评论区确认内容。');
  }catch(_){if(epoch===stamp)text('tip','未能确认评论区已打开，可截图记录文案。')}
  if(epoch===stamp)$('route').disabled=false;
});

function api(){return window.xhs&&window.xhs.miniTool}
function version(options){
  const code=options&&options.miniToolEnv&&options.miniToolEnv.buildVersion;
  return /^[1-9]\d{6,}$/.test(String(code))&&Number.isSafeInteger(+code)?Math.floor(+code/1000):0;
}
function timed(p){
  return new Promise((resolve,reject)=>{
    const timer=setTimeout(reject,4500);
    Promise.resolve(p).then(v=>{clearTimeout(timer);resolve(v)},e=>{clearTimeout(timer);reject(e)});
  });
}
let client=0;
function can(method,min){return client>=min&&api()&&typeof api()[method]==='function'}
async function inset(){
  if(!can('getWindowInfo',9490))return;
  try{
    const w=await timed(api().getWindowInfo());
    const buttons=w.menuButtons||{};
    const y=Object.keys(buttons).reduce((y,k)=>{
      const box=buttons[k];
      return box&&box.height>0&&box.width>0?Math.max(y,box.bottom):y;
    },w.safeArea&&w.safeArea.top||0);
    if(y>0&&y<innerHeight/2)document.documentElement.style.setProperty('--tl-top',Math.ceil(y)+'px');
    if(w.safeArea&&w.safeArea.bottom>0&&w.windowHeight>w.safeArea.bottom)
      document.documentElement.style.setProperty('--tl-bottom',Math.ceil(w.windowHeight-w.safeArea.bottom)+'px');
  }catch(_){}
}
async function connect(){
  client=version(window.xhs&&window.xhs.launchOptions);
  if(!client&&api()&&typeof api().getLaunchOptions==='function'){
    try{client=version(await timed(api().getLaunchOptions()))}catch(_){}
  }
  inset();
}
connect();
window.addEventListener('resize',inset);

// Poster uses only the packaged illustrations and the current result.
function loadImage(key){
  return new Promise((resolve,reject)=>{
    const img=new Image();
    img.onload=()=>resolve(img);
    img.onerror=reject;
    img.src=RIMG[key];
  });
}
function paint(canvas,images,other){
  const ctx=canvas.getContext('2d');
  const color=role=>getComputedStyle(document.documentElement).getPropertyValue('--tl-'+role).trim();
  const lime=color('primary'),white=color('foreground'),navy=color('background');
  const t=TYPES[result.key],duo=!!other;
  const font='"PingFang SC","Microsoft YaHei",sans-serif';
  function write(s,x,y,size,color,max=960,bold=700){
    ctx.font=bold+' '+size+'px '+font;
    ctx.fillStyle=color;
    ctx.fillText(s,x,y,max);
  }
  ctx.fillStyle=navy;ctx.fillRect(0,0,1080,1440);
  images.forEach((img,i)=>{
    const w=1080/images.length,h=970,k=Math.max(w/img.width,h/img.height);
    const y=(h-img.height*k)*focusY[RIMG[i?other:result.key]]/100;
    ctx.save();ctx.beginPath();ctx.rect(i*w,0,w,h);ctx.clip();
    const anchor={fighter:.68,defender:.67,artist:.65,power:.32};
    const x=anchor[i?other:result.key]||.5;
    ctx.drawImage(img,i*w+(w-img.width*k)*x,y,img.width*k,img.height*k);
    ctx.restore();
  });
  if(duo){
    ctx.fillStyle=lime;ctx.fillRect(537,0,6,820);
    ctx.beginPath();ctx.arc(540,460,61,0,Math.PI*2);ctx.fill();
    write('×',517,480,72,navy);
  }
  const g=ctx.createLinearGradient(0,0,0,970);
  g.addColorStop(0,navy+'de');g.addColorStop(.21,navy+'00');
  g.addColorStop(.52,navy+'00');g.addColorStop(1,navy);
  ctx.fillStyle=g;ctx.fillRect(0,0,1080,970);
  write('网球时差   /   网球人格测试',60,96,36,white);
  write(duo?'双人球员卡':'双打邀请卡',814,96,36,lime);
  write(duo?t.name+'  ×  '+TYPES[other].name:'我的网球人格',60,771,46,lime);
  ctx.save();ctx.translate(60,922);ctx.transform(1,0,-.11,1,0,0);
  write(duo?compare(result.key,other).headline:t.name,0,0,132,white,950,900);ctx.restore();
  if(duo){
    write(t.player+'  ×  '+TYPES[other].player,60,1014,42,lime);
    write('下次约球，你守底线，还是我来？',60,1142,55,white);
  }else{
    write(t.player+'   ·   契合度 '+result.match+'%',60,1009,46,lime);
    const lines=t.verdict.match(/.{1,21}(?:[，。！？、]|$)|.{1,21}/g)||[];
    lines.forEach((line,i)=>write(line,60,1102+i*60,44,white,960,500));
  }
  ctx.fillStyle=lime;ctx.fillRect(0,1220,1080,220);
  write(duo?'搭档还是对手？球场见！':'找一位「'+short(t.partner)+'」',60,1321,67,navy,950,900);
  write(duo?'你是哪种网球人格？   ·   仅供娱乐':'你是哪种网球人格？测完来组队！   ·   仅供娱乐',62,1391,35,navy);
}
function makeCard(other){
  const canvas=$('poster');
  show('card');
  const stamp=epoch;
  canvas.hidden=$('send').hidden=$('fallback').hidden=$('challenge').hidden=true;
  $('send').disabled=$('challenge').disabled=false;
  text('status','正在生成球员卡…');
  timed(Promise.all([result.key].concat(other?[other]:[]).map(loadImage))).then(imgs=>{
    if(epoch!==stamp)return;
    paint(canvas,imgs,other);
    canvas.setAttribute('aria-label',other?TYPES[result.key].name+'和'+TYPES[other].name+'，'+compare(result.key,other).headline:copyText());
    canvas.hidden=false;
    $('challenge').hidden=$('send').hidden=!can('share',9530);
    text('status',$('send').hidden?'截图留存，发给你的球友':'可截图留存，或在全屏模式下私信分享原图');
  }).catch(()=>{
    if(epoch!==stamp)return;
    $('fallback').hidden=false;
    text('fallback',other?TYPES[result.key].name+' × '+TYPES[other].name+' · '+compare(result.key,other).headline:copyText());
    text('status','未能生成图片，可截图分享文字。');
  });
}
on('invite',()=>makeCard(null));
on('together',()=>makeCard(friend));
on('send',()=>share('image'));
on('challenge',()=>share('card'));
async function share(type){
  const stamp=epoch;
  $('send').disabled=$('challenge').disabled=true;
  try{
    const options={type};
    if(type==='image')options.image_resource=$('poster').toDataURL('image/jpeg',.92);
    await timed(api().share(options));
    if(epoch===stamp)text('status','你也可以截图留存这张卡片。');
  }catch(_){if(epoch===stamp)text('status','若未打开分享面板，请截图发给球友。')}
  if(epoch===stamp)$('send').disabled=$('challenge').disabled=false;
}
$('go').disabled=false;
text('hint','仅供娱乐 · 答案不保存');
