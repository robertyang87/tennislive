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
// Each signed answer points to one end of a scale. Option order varies by question.
const axes=[
  ['进攻倾向','主动进攻','防守反击','攻','守','先把对手调动起来','先把球救回来，等反击机会'],
  ['决策方式','直觉出手','理性计算','感','算','看准空当就出手','先看站位，再选落点'],
  ['情绪表达','激情外放','冷静内敛','燃','静','打出好球一定要喊出来','赢了关键分也不露声色'],
  ['比赛风格','自由创造','稳定执行','变','稳','愿意换个花样拿分','信任练得最熟的套路']
];
const situations=['赛点发球','接发站位','破发一刻','网前机会','底线相持','关键一拍','意外失误','双打配合'];
// Answer text describes observable behaviour in either perspective.
const Q=[
  ["抢十打到 8 比 9，轮到你发球，怎么发？", [
    ["瞄着边线，拼一记 ACE",3],
    ["发外角，争取下一拍抢攻",1],
    ["多加点旋转，准备打相持",-1],
    ["先稳稳发进，等对方露破绽",-3]
  ], "抢十打到 8 比 9，TA 会怎么发球？"],
  ["对手准备发二发，你怎么选接发站位？", [
    ["回想前几次落点，提前站好",-3],
    ["先看对手站哪，再微调半步",-1],
    ["盯住抛球，临场挪一步",1],
    ["凭第一感觉，直接选边",3]
  ], "对手准备发二发，TA 怎么选接发站位？"],
  ["拼了二十多拍，你终于破发了！下一秒呢？", [
    ["举起双臂，大喊一声",3],
    ["转身握拳，喊声好球",1],
    ["轻轻点头，走回底线",-1],
    ["面不改色，准备下一分",-3]
  ], "拼了二十多拍才破发，TA 会怎么庆祝？"],
  ["对手挑了个半高球，你在网前怎么处理？", [
    ["用练得最熟的高压收尾",-3],
    ["照常截击，落点稍微调一调",-1],
    ["手腕一收，卸力放个短球",1],
    ["假装大力扣杀，轻轻一磕",3]
  ], "对手挑了个半高球，TA 在网前会怎么打？"],
  ["底线来回打了十拍，你打算怎么破局？", [
    ["直接变直线，跟着冲上网",3],
    ["往前踩一步，提早抢上升点",1],
    ["多磨两拍，等球变浅再进场",-1],
    ["继续回深球，等对方先冒险",-3]
  ], "底线来回打了十拍，TA 会怎么破局？"],
  ["两个空当都能打，你怎么决定打哪边？", [
    ["看一眼空当，凭直觉出手",1],
    ["手感说了算，顺手就打",3],
    ["连下一拍怎么衔接也算进去",-3],
    ["看对手重心，选更难追的那边",-1]
  ], "两个空当都能打，TA 怎么决定打哪边？"],
  ["关键分打丢了，你的第一反应是？", [
    ["拍拍大腿，说声可惜",1],
    ["大喊一声，给自己打气",3],
    ["转身理拍线，谁也看不出情绪",-3],
    ["低头呼口气，慢慢走回去",-1]
  ], "关键分打丢了，TA 的第一反应是？"],
  ["双打连赢了两分，下一分怎么跟搭档打？", [
    ["试个新站位，换换节奏",1],
    ["照刚才的套路，再来一遍",-3],
    ["来个假抢网，骗对手变线",3],
    ["沿用刚才的配合，微调落点",-1]
  ], "双打连赢了两分，TA 接下来会怎么打？"]
];
const QIMG=["img/queen.jpg","img/hero.jpg","img/clutch.jpg","img/artist.jpg","img/defender.jpg","img/dive.jpg","img/calculator.jpg","img/elegant.jpg"];
const RIMG={elegant:"img/elegant.jpg",calculator:"img/calculator.jpg",artist:"img/artist.jpg",fighter:"img/dive.jpg",defender:"img/defender.jpg",queen:"img/queen.jpg",clutch:"img/clutch.jpg",power:"img/hero.jpg"};

const keys=Object.keys(TYPES);
// Fictional card profiles, not player performance data. Equal lengths keep distances comparable.
const profiles={
  elegant:[1,0,-3,2],fighter:[-1,0,3,-2],calculator:[0,-3,-2,-1],power:[3,2,1,0],
  queen:[2,-1,0,-3],defender:[-3,-1,0,-2],artist:[0,2,1,3],clutch:[3,-1,2,0]
};
function outcome(list){
  const values=[0,0,0,0];
  list.forEach((choice,i)=>{values[i%4]+=Q[i][1][choice][1]});
  const distances={};
  keys.forEach(k=>distances[k]=values.reduce((total,n,i)=>total+(n-profiles[k][i])**2,0));
  const key=keys.reduce((a,b)=>distances[b]<distances[a]?b:a);
  return {key,values,tied:keys.filter(k=>k!==key&&distances[k]===distances[key])};
}
function axisLabel(i,n){return n===0?'均衡':axes[i][n>0?1:2]}
function signature(report){
  return report.values.map((v,i)=>v?axes[i][v>0?3:4]:'衡').join(' · ');
}
function difference(me,view){
  const gaps=me.values.map((v,i)=>Math.abs(v-view.values[i]));
  const index=gaps.indexOf(Math.max(...gaps));
  const a=me.values[index],b=view.values[index];
  const equal=gaps.filter(n=>!n).length;
  const title=equal===4?'四项球风，完全一致':gaps.filter(g=>g===gaps[index]).length>1?
    axes[index][0]+'，反差并列最大':'反差最大的是'+axes[index][0];
  const say=(i,n)=>n===0?'两边都能切换':axes[i][n>0?5:6];
  let line='四项刻度都对上了。';
  if(equal<4)line=Math.sign(a)===Math.sign(b)?
    '同样偏向'+axisLabel(index,a)+'。自测偏了 '+Math.abs(a)/2+' 格，球友评了 '+Math.abs(b)/2+' 格。':
    '我以为自己「'+say(index,a)+'」，球友却觉得我「'+say(index,b)+'」。';
  return {index,equal,title,line};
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
let blindStart=false,observing=false,showingMirror=false;
let reviews=[],selectedReview=0,mirrorSkin=0;
const serveLines=['抢十 8 比 9，我照样拼 ACE。','抢十 8 比 9，我发外角抢攻。','抢十 8 比 9，我加旋转打相持。','抢十 8 比 9，我先稳稳发进。'];
const serveShort=['拼 ACE','发外角抢攻','加旋转打相持','先稳稳发进'];
function item(box,tag,s){
  const el=document.createElement(tag);
  el.textContent=s;box.appendChild(el);return el;
}
function meter(id,me,view){
  text(id,'');
  axes.forEach(([name,left,right],i)=>{
    const v=me.values[i],row=item($(id),'div','');
    row.className='scale';
    const head=item(row,'div','');
    item(head,'span',left);item(head,'em',name);item(head,'span',right);
    const track=item(row,'div','');track.className='track';
    for(let tick=0;tick<7;tick++)item(track,'i','');
    const marker=(n,cls)=>{
      const dot=item(track,'b','');
      dot.className=cls;dot.style.left=(6-n)/12*100+'%';
    };
    marker(v,'meDot');
    if(view)marker(view.values[i],'theirDot');
    const desc=n=>n?axisLabel(i,n)+' '+Math.abs(n)/2+' 格':'均衡';
    const summary='我选'+desc(v)+(view?'，球友选'+desc(view.values[i]):'');
    row.setAttribute('role','img');row.setAttribute('aria-label',name+'，'+summary);
    if(!view)head.children[v<0?2:v>0?0:1].className='lit';
  });
}
function showEvidence(){
  const tied=result.tied;
  text('ties',tied.length===7?'四项都在中线，八张卡同分。先展示第一张卡。':
    tied.length?'同样接近的还有「'+tied.map(id=>TYPES[id].name).join('」「')+'」':'');
  $('ties').hidden=!tied.length;
  text('signature',signature(result));
  meter('choices',result);
  $('analysis').open=false;
  text('evidence','');
  axes.forEach((axis,i)=>{
    const block=item($('evidence'),'section','');
    item(block,'h3',axis[0]+'  /  '+axisLabel(i,result.values[i]));
    [i,i+4].forEach(j=>{
      const [label,n]=Q[j][1][answers[j]];
      const row=item(block,'div','');
      item(row,'span','0'+(j+1));item(row,'span',label);
      item(row,'b',axis[n>0?3:4]+' '+Math.abs(n));
    });
  });
  text('mirrorBtn',reviews.length?'查看球友眼中的我':'让球友评评我');
}
function reviewPrompt(){
  text('stopReview',reviews.length?'结束盲评':'退出盲评');
  text('observerNumber','球友 '+(reviews.length+1)+'  /  最多 3 人');
  show('observerPass');
}
function startReview(){
  observing=true;firstAnswers=answers;answers=[];idx=0;render();
}
function endReview(){
  reviews.push({list:answers,report:outcome(answers)});
  selectedReview=reviews.length-1;
  answers=firstAnswers;firstAnswers=[];observing=false;
  text('mirrorBtn','查看球友眼中的我');
  text('readyCount','已收到 '+reviews.length+' 份评价');
  text('sealedGuide',reviews.length===3?'三份评价都已收好。揭晓后可以切换球友，逐题看大家的选择。':'评价已收好。现在可以揭晓，也可以再请一位球友独立作答。');
  $('moreBefore').hidden=reviews.length>=3;
  show('sealed');
}
function mirrorData(){
  const {list,report}=reviews[selectedReview];
  const delta=difference(result,report);
  const count=list.filter((choice,i)=>choice===answers[i]).length;
  if(delta.equal===4)delta.line+=count===8?'连 8 道题的答案也完全一样。':'但有 '+(8-count)+' 道题选了不同的打法。';
  return {list,report,delta,count};
}
function showMirror(){
  const {list,report,delta,count}=mirrorData();
  mirrorSkin=result.key===report.key?mySkin:0;
  text('viewTabs','');
  $('viewTabs').hidden=reviews.length<2;
  reviews.forEach((v,n)=>{
    const tab=item($('viewTabs'),'button','球友 '+(n+1));
    tab.setAttribute('aria-pressed',String(n===selectedReview));
    tab.addEventListener('click',()=>{selectedReview=n;showMirror()});
  });
  text('mineType',TYPES[result.key].name);
  text('seenType',TYPES[report.key].name);
  picture('minePhoto',portrait(result.key,mySkin));
  picture('seenPhoto',portrait(report.key,mirrorSkin));
  text('minePlayer',player(result.key,mySkin));text('seenPlayer',player(report.key,mirrorSkin));
  text('mirrorTitle',delta.title);
  text('mirrorStory',delta.line);
  text('mirrorTies',(result.tied.length?'你的主卡按并列顺序展示。':'')+(report.tied.length===7?'球友的评价四项均衡，八张卡同分。':report.tied.length?'球友的评价也接近'+report.tied.map(k=>TYPES[k].name).join('、')+'。':''));
  text('mirrorCount',count+' / 8 题相同');
  meter('mirrorMeter',result,report);
  text('mirrorAnswers','');$('mirrorDetails').open=false;
  answers.forEach((choice,i)=>{
    const line=item($('mirrorAnswers'),'section','');
    item(line,'h3','0'+(i+1)+'  '+situations[i]+(choice===list[i]?'  ·  同选':''));
    item(line,'p','我选　'+Q[i][1][choice][0]);
    item(line,'p','球友　'+Q[i][1][list[i]][0]);
  });
  $('moreAfter').hidden=reviews.length>=3;
  $('groupNotes').hidden=reviews.length<2;
  text('groupNotes','');
  if(reviews.length>1){
    const differences=reviews.map(entry=>entry.report.values);
    const matches=reviews.filter(entry=>entry.report.key===result.key).length;
    const agreement=axes.map(([label],i)=>{
      const v=differences[0][i];
      if(!differences.every(row=>Math.sign(row[i])===Math.sign(v)))return '';
      return label+(v?'偏'+axisLabel(i,v):'均衡');
    }).filter(Boolean);
    text('groupNotes',reviews.length+' 位球友中，'+matches+' 位评出的主卡和你相同。'+
      (agreement.length?'大家的共同印象是'+agreement.join('、')+'。':'四项球风，大家各有看法。'));
  }
  show('mirror');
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
function begin(blind=false){
  blindStart=blind===true;reviews=[];selectedReview=0;observing=false;showingMirror=false;cardFriend=null;
  idx=0;
  passing=false;firstAnswers=[];secondAnswers=null;friend=null;
  answers=[];
  render();
}
on('go',()=>begin(true));
on('solo',()=>begin());
on('mirrorBtn',()=>reviews.length?showMirror():reviewPrompt());
on('rate',startReview);
on('stopReview',()=>reviews.length?show('sealed'):show('result'));
on('reveal',showMirror);
on('moreBefore',reviewPrompt);
on('moreAfter',reviewPrompt);
on('mirrorCard',()=>makeCard(reviews[selectedReview].report.key,true));
on('play',begin);
on('again',()=>{reviews=[];answers=[];secondAnswers=null;show('start')});
on('rules',()=>show('info'));
document.querySelectorAll('[data-home]').forEach(b=>b.addEventListener('click',()=>show('start')));
document.querySelectorAll('[data-result]').forEach(b=>b.addEventListener('click',()=>show('result')));
on('prev',()=>{
  if(locked)return;
  if(idx===0){
    if(observing){observing=false;answers=firstAnswers;firstAnswers=[];reviewPrompt()}
    else if(passing){answers=firstAnswers;firstAnswers=[];passing=false;show('pass')}
    else show('start');
    return;
  }
  idx--;render();
});
on('edit',()=>{idx=7;render()});
function render(){
  locked=false;
  picture('qimg',QIMG[idx]);
  text('prev',idx?'上一题':passing||observing?'返回':'首页');
  text('phase',(observing?'球友 '+(reviews.length+1)+' 评 TA  /  ':passing?'球友自测  /  ':'我的自测  /  ')+situations[idx]);
  text('count','0'+(idx+1));
  $('bar').innerHTML=Q.map((_,j)=>'<i class="'+(j<idx?'past':j===idx?'now':'')+'"></i>').join('');
  // Keep clauses together at phone widths.
  const prompt=Q[idx][observing?2:0];
  text('qtext',prompt.replace('，','，\n'));
  $('qtext').setAttribute('aria-label','第'+(idx+1)+'题，共8题。'+prompt);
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
  if(observing){endReview();return}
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
  if(blindStart){blindStart=false;reviewPrompt()}
  else show('result');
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
on('cardBack',()=>show(showingMirror?'mirror':cardFriend?'compare':'result'));
function copyText(){
  const t=TYPES[result.key];
  if(showingMirror&&cardFriend){
    const {delta,count}=mirrorData();
    return '我以为自己是「'+t.name+'」，球友眼中的我是「'+TYPES[cardFriend].name+'」。\n'+
      '8 道题有 '+count+' 道选得一样。'+delta.line+'\n换你来看，我像哪位球星？';
  }
  if(cardFriend){
    const line=secondAnswers?'我们有 '+sameCount()+' 道题选得一样。':'';
    return '我们是「'+t.name+' × '+TYPES[cardFriend].name+'」，测出了「'+compare(result.key,cardFriend).headline+'」！\n'+line+duoLine()+(secondAnswers?'\n下次双打，谁先上网？':'');
  }
  return '我是「'+t.name+'」，和'+player(result.key,mySkin)+'同款球风。\n'+
    serveLines[answers[0]]+'换你会怎么发？\n最佳双打搭档是'+t.partner+'。你测出了哪一型？';
}
function comment(){
  fromCard=current==='card';
  if(!fromCard){cardFriend=null;showingMirror=false}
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
    const focal=focusY[portrait(key,i?(showingMirror?mirrorSkin:guestSkin):mySkin)];
    const y=top+(h-img.height*k)*(focal+(key==='defender'||key==='calculator'?10:3))/100;
    ctx.save();ctx.beginPath();ctx.rect(i*w,top,w,h);ctx.clip();
    ctx.drawImage(img,i*w+(w-img.width*k)/2,y,img.width*k,img.height*k);
    ctx.restore();
  });
  if(paired){
    ctx.fillStyle=lime;ctx.fillRect(537,top,6,h);
    ctx.beginPath();ctx.arc(540,525,47,0,Math.PI*2);ctx.fill();
    ctx.textAlign='center';
    write(showingMirror?'VS':'×',540,542,showingMirror?42:60,navy);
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
  if(showingMirror){
    const {report,delta,count}=mirrorData();
    write('四维球风  /  球友盲评',1020,78,38,lime);
    ctx.textAlign='center';
    const accent=color('info');
    [t.name,TYPES[report.key].name].forEach((name,i)=>{
      const x=i?806:274;
      write(i?'球友眼中的我':'我以为的自己',x,748,36,i?accent:lime);
      write(name,x,838,67,white,478,900);
      write(i?player(report.key,mirrorSkin):player(result.key,mySkin),x,905,39,white);
    });
    ctx.textAlign='left';
    axes.forEach((axis,i)=>{
      const y=967+i*64;
      write(axis[1],60,y+12,32,white,170);
      write(axis[2],888,y+12,32,white,170);
      ctx.fillStyle=color('muted');ctx.fillRect(250,y-3,580,6);
      const dot=(x,y,r,c)=>{
        ctx.fillStyle=c;ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill();
      };
      for(let j=0;j<7;j++)dot(250+j*580/6,y,6,color('subtle-foreground'));
      dot(540-result.values[i]*580/12,y-8,13,lime);
      ctx.save();ctx.translate(540-report.values[i]*580/12,y+10);ctx.rotate(Math.PI/4);
      ctx.fillStyle=accent;ctx.fillRect(-10,-10,20,20);ctx.restore();
    });
    ctx.fillStyle=lime;ctx.fillRect(0,1220,1080,220);
    write(delta.title+'   /   '+count+' 题同选',60,1307,57,navy,960,900);
    write('你和球友的答案差几题？   ·   AI 漫画，仅供娱乐',61,1390,36,navy);
    return;
  }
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
    write(player(result.key,mySkin)+'   /   '+signature(result),60,1009,44,lime);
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
function makeCard(other,mirror=false){
  showingMirror=mirror;
  cardFriend=other;
  text('cardBack',mirror?'返回对照':other?'返回配对':'我的结果');
  text('cardHeading',mirror?'球友反差卡':other?'双人球员卡':'双打邀请卡');
  const canvas=$('poster');
  show('card');
  const stamp=epoch;
  canvas.hidden=$('send').hidden=$('fallback').hidden=$('challenge').hidden=true;
  $('send').disabled=$('challenge').disabled=false;
  text('status','正在生成球员卡…');
  const paths=[portrait(result.key,mySkin)];
  if(other&&portrait(other,mirror?mirrorSkin:guestSkin)!==paths[0])paths.push(portrait(other,mirror?mirrorSkin:guestSkin));
  paths.push('img/logo.png');
  timed(Promise.all(paths.map(loadImage))).then(imgs=>{
    if(epoch!==stamp)return;
    const logo=imgs.pop();
    paint(canvas,imgs,other,logo);
    canvas.setAttribute('aria-label',mirror?copyText():other?TYPES[result.key].name+'和'+TYPES[other].name+'，'+compare(result.key,other).headline:copyText());
    canvas.hidden=false;
    $('challenge').hidden=$('send').hidden=!can('share',9530);
    text('status',$('send').hidden?'截图留存，发给你的球友':'可截图留存，或在全屏模式下私信分享原图');
  }).catch(()=>{
    if(epoch!==stamp)return;
    $('fallback').hidden=false;
    text('fallback',mirror?copyText():other?TYPES[result.key].name+' × '+TYPES[other].name+' · '+compare(result.key,other).headline:copyText());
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
text('hint','8 道题  ·  同一部手机  ·  最多 3 位球友');
