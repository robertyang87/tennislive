// Node-only regression tests. No platform, credentials or network required.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const read = file=>fs.readFileSync(__dirname+'/'+file,'utf8');
const script = read('src/app.js');
const data = vm.runInNewContext(script.split('const $=')[0]+';({Q,TYPES,QIMG,RIMG,keys,outcome})');
const {Q,TYPES,RIMG,keys,outcome}=data;
const reference = ['elegant','dive','calculator','hero','queen','defender','artist','clutch'];
const tally=keys.map(()=>0);
const examples={};
let ties=0;
assert.equal(keys.length,8);
assert.equal(Q.length,8);
keys.forEach((key,i)=>{
  assert.equal(RIMG[key],'img/'+reference[i]+'.jpg');
  for(const field of ['partner','enemy'])assert(keys.some(k=>TYPES[k].name===TYPES[key][field].split('（')[0]));
});
for(let n=0;n<65536;n++){
  const a=Q.map((_,i)=>(n>>(i*2))&3);
  const score=Object.fromEntries(keys.map(k=>[k,0]));
  a.forEach((v,i)=>Q[i][1][v][1].forEach((k,j)=>score[k]+=j===0?2:1));
  const sorted=Object.entries(score).sort((a,b)=>b[1]-a[1]);
  const [k,top]=sorted[0];
  if(top===sorted[1][1])ties++;
  const r=outcome(a);
  assert.equal(r.key,k);
  assert.equal(r.match,Math.min(98,72+top*2));
  assert.deepEqual({...r.score},score);
  assert.equal(r.tied.join(),sorted.slice(1).filter(row=>row[1]===top).map(row=>row[0]).join());
  tally[keys.indexOf(k)]++;
  if(!examples[k])examples[k]=a;
}
assert.equal(ties,16948);
assert.equal(tally.join(),'9285,12981,8926,8660,7804,8905,5178,3797');
console.log('65536 paths, ties:',ties,'counts:',tally.join(', '));
class Element {
  constructor(){this.children=[];this.style={};this.attrs={};this.classList={toggle(){},add(){},remove(){}}}
  set textContent(s){this.value=s;this.children=[]}
  get textContent(){return this.value}
  setAttribute(k,v){this.attrs[k]=v}
  getAttribute(k){return this.attrs[k]}
  appendChild(e){this.children.push(e)}
  addEventListener(name,fn){this[name]=fn}
  querySelector(){return new Element()}
  getBoundingClientRect(){return {bottom:100}}
  focus(){}
  getContext(){return new Proxy({createLinearGradient:()=>({addColorStop(){}})},{get:(o,k)=>o[k]||(()=>{})})}
  toDataURL(){return 'data:image/jpeg;base64,dGVzdA=='}
}
const html=read('src/index.html');
const elements=Object.fromEntries([...html.matchAll(/ id="(.*?)"/g)].map(m=>[m[1],new Element()]));
const el=k=>{assert(elements[k],'missing '+k);return elements[k]};
const document={getElementById:el,createElement:()=>new Element(),createTextNode:s=>s,querySelector:()=>new Element(),
  querySelectorAll:s=>s==='.opt'?el('opts').children:s==='.person'?el('people').children:[]};
let draft,shared;
const window={addEventListener(){},scrollTo(){}};
const context=vm.createContext({getComputedStyle:()=>({getPropertyValue:()=>"white"}),document,window,Image:class{set src(s){this.width=760;this.height=1000;this.onload()}},innerHeight:844,
  setTimeout:(fn,ms)=>ms===280?queueMicrotask(fn):setTimeout(fn,ms),clearTimeout});
const execute=s=>vm.runInContext(s,context);
const tick=()=>new Promise(r=>setImmediate(r));
async function test(){
 execute(script);
 const portraits={'费德勒':'elegant','纳达尔':'dive','德约科维奇':'calculator','阿尔卡拉斯':'hero',
   '郑钦文':'queen','萨巴伦卡':'sabalenka','高芙':'defender','穆雷':'murray','巴蒂':'artist',
   '孟菲尔斯':'monfils','小威廉姆斯':'clutch'};
 const actual=execute('keys.flatMap(k=>TYPES[k].player.split(" / ").map((name,i)=>[name,portrait(k,i)]))');
 assert.equal(actual.length,11);
 for(const [name,path] of actual){
   assert.equal(path,'img/'+portraits[name]+'.jpg');
   assert(fs.existsSync(__dirname+'/src/'+path));
 }
 console.log('11 player and image bindings OK');
 assert.equal(execute('version({miniToolEnv:{buildVersion:"9530007"}})'),9530);
 assert.equal(execute('version({miniToolEnv:{buildVersion:"9530"}})'),0);
 assert.equal(execute('compare("elegant","fighter").headline'),'双向最佳搭档');
 for(const k of keys){
  el('go').click();
  for(const c of examples[k]){
    const i=execute('idx');
    el('opts').children[c].click();el('opts').children[(c+1)%4].click();
    await tick();assert.equal(execute('idx'),i+1);
  }
  assert.equal(el('rname').textContent,TYPES[k].name);
  assert.equal(el('rimg').src,execute('asset(RIMG[result.key])'));
  const choice=TYPES[k].player.split(' / ');
  assert.equal(el('skin').hidden,choice.length===1);
  if(choice.length>1){
    el('skin').children[1].click();
    assert.equal(el('rimg').src,execute('asset(alternates[result.key])'));
    assert(el('rimg').alt.startsWith(choice[1]));
    el('invite').click();await tick();
    assert.equal(el('poster').hidden,false);
    assert.equal(el('rname').textContent,TYPES[k].name);
    assert.equal(execute('result.match'),outcome(examples[k]).match);
  }
  el('edit').click();el('prev').click();
  for(const c of examples[k].slice(6)){el('opts').children[c].click();await tick()}
  assert.equal(execute('result.match'),outcome(examples[k]).match);
  el('draft').click();assert.equal(el('route').hidden,true);
  assert(el('message').textContent.includes(TYPES[k].partner));
  el('invite').click();await tick();
  assert.equal(el('poster').hidden,false);assert.equal(el('send').hidden,true);
  el('pair').click();
  for(const p of el('people').children){
   p.click();assert(el('relation').children.length>=2);
   if(!el('guest').hidden){
     el('guest').children[1].click();assert.equal(execute('guestSkin'),1);
     el('together').click();await tick();assert.equal(el('poster').hidden,false);
     el('guest').children[0].click();assert.equal(execute('guestSkin'),0);
   }
   el('together').click();await tick();assert.equal(el('poster').hidden,false);
  }
 }
 // Play two independent rounds on one phone, including a cancelled pass.
 const round=async choices=>{
   for(const c of choices){el('opts').children[c].click();await tick()}
 };
 for(const k of keys){
   el('go').click();await round(examples[k]);
   const original=execute('answers.join()');
   assert.equal(el('choices').children.length,3);
   const points=el('evidence').children.reduce((n,row)=>n+Number(row.children[2].textContent),0);
   assert.equal(points,execute('result.score[result.key]'));
   el('pair').click();el('handoff').click();el('serve').click();el('prev').click();
   assert.equal(execute('current'),'pass');assert.equal(execute('answers.join()'),original);
   el('stopPass').click();
   for(const f of keys){
     el('handoff').click();el('serve').click();await round(examples[f]);
     assert.equal(execute('current'),'compare');
     assert.equal(execute('answers.join()'),original);
     assert.equal(execute('friend'),f);
     assert.equal(execute('sameCount()'),examples[k].filter((c,i)=>c===examples[f][i]).length);
     assert.equal(el('sideBySide').children.length,8);
     assert.equal(el('secondType').textContent,TYPES[f].name);
     el('together').click();await tick();assert.equal(el('poster').hidden,false);
     el('words').click();assert(el('message').textContent.includes(TYPES[f].name));
     el('cancel').click();el('cardBack').click();assert.equal(execute('current'),'compare');
     el('another').click();assert.equal(execute('secondAnswers'),null);
   }
 }
 console.log('64 two-round paths, answer comparison, avatars and replay OK');
 window.xhs={miniTool:{getLaunchOptions:async()=>({miniToolEnv:{buildVersion:9533001}}),
   interactionOpenApi:async v=>{draft=v;return {routed:true}},share:async v=>{shared=v}}};
 await execute('connect()');
 el('invite').click();await tick();assert.equal(el('send').hidden,false);
 await el('send').click();assert.equal(shared.type,'image');
 await el('challenge').click();assert.equal(shared.type,'card');assert(!shared.image_resource);
 el('words').click();assert.equal(el('route').hidden,false);
 await el('route').click();assert.equal(draft.saveToAlbum,false);
 assert.equal(draft.payload.action,'post_comment');assert.equal(draft.payload.content,el('message').textContent);
 window.xhs.miniTool.share=async()=>{throw Error()};
 await el('send').click();assert(el('status').textContent.includes('截图'));
 console.log('8 results, 64 pairs, back/edit, double taps, unsupported and mocked host actions OK');
}
test().catch(e=>{console.error(e);process.exitCode=1});
async function checkSound(){
 const button=el('sound'),music=el('music');
 let plays=0;music.addEventListener=()=>{};
 music.canPlayType=()=>'probably';
 music.play=async()=>{plays++;music.paused=false};
 music.pause=()=>{music.paused=true};
 const listeners={};
 const d={getElementById:el,addEventListener:(event,fn)=>{listeners[event]=fn}};
 vm.runInNewContext(read('src/sound.js'),{document:d,window});
 assert.equal(plays,0);
 await button.click();assert.equal(plays,1);assert.equal(button.attrs['aria-pressed'],'true');
 d.hidden=true;listeners.visibilitychange();assert(music.paused);
 assert.equal(button.attrs['aria-pressed'],'false');
 d.hidden=false;music.play=async()=>{throw Error()};
 await button.click();assert.equal(button.attrs['aria-pressed'],'false');
 console.log('Mock audio: opt-in, background pause, denied playback OK');
}
checkSound().catch(e=>{console.error(e);process.exitCode=1});
