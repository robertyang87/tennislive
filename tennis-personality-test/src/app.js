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
 ["抢十打到 8 比 9，轮到你发球，你怎么发？",[
   ["拼一记大角度 ACE，输也要站着输",["clutch","power"]],
   ["先发进区，跟对手打相持",["calculator","defender"]],
   ["深呼吸，按平时的节奏发",["queen","elegant"]],
   ["突然发个侧旋，把对手拉到场外",["artist","fighter"]]]],
 ["明天约了球，你怎么挑球衣？",[
   ["好看第一，拍照要出片",["elegant","artist"]],
   ["功能第一，口袋和透气最重要",["defender","calculator"]],
   ["气场第一，上场就要压住对方",["queen","clutch"]],
   ["亮色第一，跑起来要有风",["power","fighter"]]]],
 ["首轮就碰上头号种子，你怎么想？",[
   ["越强越兴奋，就想正面刚",["fighter","power"]],
   ["先研究对方弱点，再制定计划",["calculator","artist"]],
   ["做好自己的事，节奏不乱",["defender","elegant"]],
   ["目标不变，谁来都一样打",["queen","clutch"]]]],
 ["比赛结束，哪件事让你最不甘心？",[
   ["明明能赢，却因为保守输掉",["power","clutch"]],
   ["被对手磨到没脾气，活活耗死",["queen","artist"]],
   ["关键分手软，赛后越想越气",["fighter","calculator"]],
   ["打得难看，赢了也不开心",["artist","elegant"]]]],
 ["周末空出半天，你最想做什么？",[
   ["约球拍照，仪式感要有",["elegant","queen"]],
   ["挑战新项目，越刺激越好",["power","artist"]],
   ["按计划训练，补上自己的短板",["calculator","fighter"]],
   ["和朋友组队比赛，赢了请喝奶茶",["defender","clutch"]]]],
 ["看台上有人嘘你，你怎么回应？",[
   ["对着看台怒吼，把气势吼回来",["clutch","power"]],
   ["装听不见，专注下一分",["defender","calculator"]],
   ["越嘘越来劲，专打给他们看",["fighter","queen"]],
   ["笑一笑，用一个神仙球回应",["artist","defender"]]]],
 ["明天打双打，你最想和谁组队？",[
   ["网前杀手，负责终结",["power","clutch"]],
   ["底线铁闸，怎么打都不失误",["defender","calculator"]],
   ["默契型，不用说话就懂你",["elegant","artist"]],
   ["斗志型，落后时能把你喊醒",["fighter","queen"]]]],
 ["球拍包上只能印一句话，你选哪句？",[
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
  return {key,match:Math.min(98,72+score[key]*2),score,
    tied:keys.filter(k=>k!==key&&score[k]===score[key])};
}
const $=id=>document.getElementById(id);
const text=(id,value)=>{$(id).textContent=value};
const on=(id,action)=>$(id).addEventListener('click',action);
const short=s=>s.split('（')[0];
// Keep the original default per personality. Alternate artwork follows player order.
const alternates={power:'img/sabalenka.jpg',defender:'img/murray.jpg',artist:'img/monfils.jpg'};
const focusY={'img/queen.jpg':16,'img/clutch.jpg':16,'img/elegant.jpg':17,'img/hero.jpg':18,
  'img/calculator.jpg':22,'img/artist.jpg':19,'img/dive.jpg':12,'img/defender.jpg':20,
  'img/murray.jpg':16,'img/monfils.jpg':16,'img/sabalenka.jpg':16};
function asset(path){return path}
function portrait(key,n){return n&&alternates[key]?alternates[key]:RIMG[key]}
function player(key,n){return TYPES[key].player.split(' / ')[n||0]}
let mySkin=0,guestSkin=0;
function selector(id,key,selected,apply){
  const box=$(id);
  box.hidden=!alternates[key];
  text(id,'');
  if(box.hidden)return;
  TYPES[key].player.split(' / ').forEach((name,n)=>{
    const button=document.createElement('button');
    const photo=document.createElement('img');
    photo.alt='';
    photo.src=asset(portrait(key,n));
    button.appendChild(photo);
    button.appendChild(document.createTextNode(name));
    button.setAttribute('aria-pressed',String(n===selected));
    button.addEventListener('click',()=>{
      Array.from(box.children).forEach(el=>el.setAttribute('aria-pressed',String(el===button)));
      apply(n);
    });
    box.appendChild(button);
  });
}
function choosePortrait(n){
  mySkin=n;
  picture('rimg',portrait(result.key,n));
  $('rimg').alt=player(result.key,n)+' · 球星漫画';
  if(alternates[result.key])text('rplayer','同款球风 · 选一位球星做卡面');
}
let current='start',answers=[],idx=0,locked=false,result,fromCard=false,friend=null;
let epoch=0;
let passing=false,firstAnswers=[],secondAnswers=null,cardFriend=null;
const situations=['赛点发球','赛前穿搭','遇上强敌','赛后复盘','周末安排','看台压力','双打搭档','球场信条'];
const plays=[
  ['赛点发球','拼一记 ACE','先稳稳发进','按自己的节奏','侧旋拉开角度'],
  ['看台起哄','吼回去','专注下一分','越嘘越来劲','笑着秀一拍'],
  ['理想搭档','网前杀手','底线铁闸','默契搭档','场上打气王']
];
const serveLines=['抢十 8 比 9，我照样拼 ACE。','抢十 8 比 9，我先稳稳发进。','抢十 8 比 9，我先深呼吸。','抢十 8 比 9，我发侧旋拉开角度。'];
const serveShort=['拼 ACE','先发进区','按平时节奏发','发侧旋'];
function item(box,tag,s){
  const el=document.createElement(tag);
  el.textContent=s;box.appendChild(el);return el;
}
function showEvidence(){
  const k=result.key,points=result.score[k];
  text('ties',result.tied.length?'并列第一的还有「'+result.tied.map(id=>TYPES[id].name).join('」「')+'」':'');
  $('ties').hidden=!result.tied.length;
  text('choices','');
  [0,5,6].forEach((q,i)=>{
    const row=item($('choices'),'div','');
    item(row,'span',plays[i][0]);item(row,'b',plays[i][answers[q]+1]);
  });
  $('analysis').open=false;
  text('rmatch',points+' 分'+(result.tied.length?' · 并列第一':' · 最高分'));
  text('why','每题给两种球风分别加 2 分和 1 分。以下选择给「'+TYPES[k].name+'」加了分。');
  text('evidence','');
  answers.forEach((c,i)=>{
    const [label,pair]=Q[i][1][c],index=pair.indexOf(k);
    if(index<0)return;
    const row=item($('evidence'),'div','');
    item(row,'span','0'+(i+1));item(row,'span',label);item(row,'b','+'+(2-index));
  });
  text('scoreNote',(result.tied.length?'同分时按固定顺序展示第一张卡。':'')+'分数只来自这 8 道题，不能衡量你的真实球技。');
}
function sameCount(){return answers.filter((v,i)=>v===secondAnswers[i]).length}
function duoLine(){
  if(!secondAnswers)return '下一场，谁守底线，谁先上网？';
  const a=answers[0],b=secondAnswers[0];
  return a===b?'抢十 8 比 9，我们都想'+serveShort[a]+'。':'抢十 8 比 9，我想'+serveShort[a]+'，你想'+serveShort[b]+'。';
}
function show(id){
  epoch++;
  $(current).hidden=true;
  current=id;
  document.querySelector('main').classList.toggle('home',id==='start');
  $(id).hidden=false;
  const heading=$(id).querySelector('h1,h2');
  if(id==='compare'&&secondAnswers&&!$('duoReport').hidden)$('duoTitle').focus();
  else if(heading)heading.focus();
  window.scrollTo(0,0);
}
function picture(id,src){
  const img=$(id);
  // A narrow question strip needs the eyes nearer its centre.
  const shift=id==='qimg'?7:0;
  img.style.objectPosition='50% '+(focusY[src]+shift)+'%';
  img.src=asset(src);
}
function begin(){
  idx=0;
  passing=false;firstAnswers=[];secondAnswers=null;friend=null;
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
  if(idx===0){
    if(passing){answers=firstAnswers;firstAnswers=[];passing=false;show('pass')}
    else show('start');
    return;
  }
  idx--;render();
});
on('edit',()=>{idx=7;render()});
function render(){
  locked=false;
  picture('qimg',QIMG[idx]);
  text('prev',idx?'上一题':passing?'返回':'首页');
  text('phase',(passing?'球友回合  /  ':'')+situations[idx]);
  text('count','0'+(idx+1));
  $('bar').innerHTML=Q.map((_,j)=>'<i class="'+(j<idx?'past':j===idx?'now':'')+'"></i>').join('');
  // Keep clauses together at phone widths.
  text('qtext',Q[idx][0].replace('，','，\n'));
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
  if(passing){
    passing=false;
    secondAnswers=answers;answers=firstAnswers;firstAnswers=[];
    showDuo();
    return;
  }
  secondAnswers=null;friend=null;
  result=outcome(answers);
  const t=TYPES[result.key];
  choosePortrait(0);
  selector('skin',result.key,0,choosePortrait);
  text('rname',t.name);
  if(!alternates[result.key])text('rplayer','同款球风 · '+t.player);
  showEvidence();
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
  const ideas={
    elegant:'对方压到网前，你会挑高球还是打穿越？',
    fighter:'连丢三分，谁先喊一句「下一分」？',
    calculator:'对手二发偏软，你们敢不敢一起往前压？',
    power:'你准备抢攻时，搭档会跟进还是留在底线？',
    queen:'抢十追到 9 比 9，下一分还敢打边线吗？',
    defender:'你在底线多磨两拍，搭档敢不敢抢网？',
    artist:'你要放小球，怎么提前给搭档打暗号？',
    clutch:'面对破发点，你最想听搭档说哪句话？'
  };
  if(likes)reasons.push('你的最佳搭档是'+one.partner);
  if(liked)reasons.push('对方的最佳搭档是'+two.partner);
  if(fears)reasons.push('你的天敌是'+one.enemy);
  if(feared)reasons.push('对方的天敌是'+two.enemy);
  if(!reasons.length)reasons.push(a===b?'你们都是'+one.name+'，谁先上网，谁守底线？':
    ideas[a]);
  return {headline,reasons};
}
function setFriend(k){
  friend=k;
  guestSkin=k===result.key&&alternates[k]?1-mySkin:0;
  selector('guest',k,guestSkin,n=>{
    guestSkin=n;
    if(secondAnswers)picture('secondImg',portrait(k,n));
  });
  const pair=compare(result.key,k);
  text('relation','');
  item($('relation'),'h3',pair.headline);
  pair.reasons.forEach(s=>item($('relation'),'p',s));
  text('together','生成双人卡');
  $('together').hidden=false;
}
function showDuo(){
  const other=outcome(secondAnswers);
  $('selectMode').hidden=$('people').hidden=true;
  $('duoReport').hidden=$('another').hidden=false;
  text('duoTitle',sameCount()===0?'8 题，你们竟然全都不同！':sameCount()===8?'8 道题，你们全选得一样！':'8 题里，你们有 '+sameCount()+' 题相同');
  text('firstType',TYPES[result.key].name);
  text('secondType',TYPES[other.key].name);
  picture('firstImg',portrait(result.key,mySkin));
  text('shared',duoLine().replace('，','，\n'));
  text('sideBySide','');
  $('allAnswers').open=false;
  answers.forEach((c,i)=>{
    const row=item($('sideBySide'),'section',''),b=secondAnswers[i];
    item(row,'h3','0'+(i+1)+'  '+situations[i]+(b===c?'  ·  同选':''));
    item(row,'p',(b===c?'两人':'先答')+'　'+Q[i][1][c][0]);
    if(b!==c)item(row,'p','后答　'+Q[i][1][b][0]);
  });
  setFriend(other.key);
  picture('secondImg',portrait(friend,guestSkin));
  show('compare');
}
function openPair(){
  text('people','');text('relation','');
  friend=null;secondAnswers=null;
  $('selectMode').hidden=$('people').hidden=false;
  $('duoReport').hidden=$('another').hidden=true;
  $('guest').hidden=$('together').hidden=true;
  guestSkin=0;
  keys.forEach(k=>{
    const b=document.createElement('button'),img=document.createElement('img');
    b.className='person';
    b.setAttribute('aria-pressed','false');
    img.src=asset(RIMG[k]);img.alt='';
    b.appendChild(img);b.appendChild(document.createTextNode(TYPES[k].name));
    b.addEventListener('click',()=>{
      setFriend(k);
      document.querySelectorAll('.person').forEach(el=>el.setAttribute('aria-pressed',String(el===b)));
      if($('together').getBoundingClientRect().bottom>innerHeight)$('together').scrollIntoView(false);
    });
    $('people').appendChild(b);
  });
  show('compare');
}
on('pair',()=>secondAnswers?showDuo():openPair());
on('another',openPair);
on('handoff',()=>show('pass'));
on('stopPass',openPair);
on('serve',()=>{
  firstAnswers=answers;answers=[];idx=0;passing=true;render();
});
on('cardBack',()=>show(cardFriend?'compare':'result'));
function copyText(){
  const t=TYPES[result.key];
  if(cardFriend){
    const line=secondAnswers?'我们有 '+sameCount()+' 道题选得一样。':'';
    return '我们是「'+t.name+' × '+TYPES[cardFriend].name+'」，测出了「'+compare(result.key,cardFriend).headline+'」！\n'+line+duoLine()+(secondAnswers?'\n下次双打，谁先上网？':'');
  }
  return '我是「'+t.name+'」，和'+player(result.key,mySkin)+'同款球风。\n'+
    serveLines[answers[0]]+'换你会怎么发？\n最佳双打搭档是'+t.partner+'。你测出了哪一型？';
}
function comment(){
  fromCard=current==='card';
  if(!fromCard)cardFriend=null;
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
function loadImage(path){
  return new Promise((resolve,reject)=>{
    const img=new Image();
    img.onload=()=>resolve(img);
    img.onerror=reject;
    img.src=asset(path);
  });
}
function paint(canvas,images,other,logo){
  const ctx=canvas.getContext('2d');
  const color=role=>getComputedStyle(document.documentElement).getPropertyValue('--tl-'+role).trim();
  const lime=color('primary'),white=color('foreground'),navy=color('background');
  const t=TYPES[result.key],duo=!!other;
  const font='"PingFang SC","Microsoft YaHei",sans-serif';
  function write(s,x,y,size,color,max=960,bold=700){
    ctx.font=bold+' '+size+'px '+font;
    if(ctx.measureText){
      const metrics=ctx.measureText(s);
      if(metrics&&metrics.width>max)ctx.font=bold+' '+Math.floor(size*max/metrics.width)+'px '+font;
    }
    ctx.fillStyle=color;
    ctx.fillText(s,x,y,max);
  }
  ctx.fillStyle=navy;ctx.fillRect(0,0,1080,1440);
  const paired=images.length===2;
  const top=126,h=830;
  images.forEach((img,i)=>{
    const w=1080/images.length,k=Math.max(w/img.width,h/img.height);
    const key=i?other:result.key;
    const focal=focusY[portrait(key,i?guestSkin:mySkin)];
    const y=top+(h-img.height*k)*(focal+(key==='defender'||key==='calculator'?10:3))/100;
    ctx.save();ctx.beginPath();ctx.rect(i*w,top,w,h);ctx.clip();
    ctx.drawImage(img,i*w+(w-img.width*k)/2,y,img.width*k,img.height*k);
    ctx.restore();
  });
  if(paired){
    ctx.fillStyle=lime;ctx.fillRect(537,top,6,h);
    ctx.beginPath();ctx.arc(540,525,47,0,Math.PI*2);ctx.fill();
    ctx.textAlign='center';
    write('×',540,545,60,navy);
    ctx.textAlign='left';
  }
  const g=ctx.createLinearGradient(0,top,0,top+h);
  g.addColorStop(0,'transparent');g.addColorStop(.49,'transparent');
  g.addColorStop(.8,navy+'ce');g.addColorStop(1,navy);
  ctx.fillStyle=g;ctx.fillRect(0,top,1080,h);
  ctx.save();ctx.beginPath();ctx.arc(85,63,43,0,Math.PI*2);ctx.clip();
  ctx.drawImage(logo,42,20,86,86);ctx.restore();
  write('网球时差',144,81,46,white,300,900);
  ctx.textAlign='right';
  write(duo?'双人球员卡':'双打邀请卡',1020,77,36,lime);
  ctx.textAlign='left';
  write(duo?t.name+'  ×  '+TYPES[other].name:'我的网球人格',60,778,44,lime);
  ctx.save();ctx.translate(60,922);ctx.transform(1,0,-.06,1,0,0);
  write(duo?compare(result.key,other).headline:t.name,0,0,132,white,950,900);ctx.restore();
  if(duo){
    const names=paired?player(result.key,mySkin)+'  ×  '+player(other,guestSkin):'共同匹配 · '+player(result.key,mySkin);
    write(names,60,1014,42,lime);
    write(duoLine(),60,1142,51,white);
  }else{
    write('同款球风  /  '+player(result.key,mySkin),60,1009,44,lime);
    // Prefer a sentence boundary and leave no isolated punctuation.
    const ends=[];
    for(let j=6;j<t.verdict.length-5;j++){
      if(/[。，！？]/.test(t.verdict[j-1])&&j<=21&&t.verdict.length-j<=21)ends.push(j);
    }
    const rank=j=>Math.abs(t.verdict.length/2-j)+(t.verdict[j-1]==='，'?4:0);
    const split=ends.sort((a,b)=>rank(a)-rank(b))[0]||Math.ceil(t.verdict.length/2);
    const lines=[t.verdict.slice(0,split),t.verdict.slice(split)];
    lines.forEach((line,i)=>write(line,60,1102+i*60,44,white,960,500));
  }
  ctx.fillStyle=lime;ctx.fillRect(0,1220,1080,220);
  const invite=duo&&secondAnswers?(sameCount()===0?'8 题，我们一题都没选一样！':sameCount()===8?'8 题，我们全选得一样！':'8 题里，我们有 '+sameCount()+' 题选得一样'):'搭档还是对手？球场见！';
  write(duo?invite:serveLines[answers[0]],60,1320,63,navy,955,900);
  write(duo?'你和球搭子呢？   ·   AI 漫画，仅供娱乐':'换你怎么发？找「'+short(t.partner)+'」组队   ·   AI 漫画，仅供娱乐',62,1390,35,navy);
}
function makeCard(other){
  cardFriend=other;
  text('cardBack',other?'返回配对':'我的结果');
  text('cardHeading',other?'双人球员卡':'双打邀请卡');
  const canvas=$('poster');
  show('card');
  const stamp=epoch;
  canvas.hidden=$('send').hidden=$('fallback').hidden=$('challenge').hidden=true;
  $('send').disabled=$('challenge').disabled=false;
  text('status','正在生成球员卡…');
  const paths=[portrait(result.key,mySkin)];
  if(other&&portrait(other,guestSkin)!==paths[0])paths.push(portrait(other,guestSkin));
  paths.push('img/logo.png');
  timed(Promise.all(paths.map(loadImage))).then(imgs=>{
    if(epoch!==stamp)return;
    const logo=imgs.pop();
    paint(canvas,imgs,other,logo);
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
text('hint','可以和球友轮流测  ·  仅供娱乐');
