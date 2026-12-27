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
let idx=0;const score={};Object.keys(TYPES).forEach(k=>score[k]=0);
const $=id=>document.getElementById(id);
$("go").onclick=()=>{$("start").classList.add("hidden");$("quiz").classList.remove("hidden");render()};
function render(){
 $("bar").innerHTML=Q.map((_,i)=>`<i class="${i<idx?'on':''}"></i>`).join("");
 if(idx>=Q.length)return finish();
 $("qimg").src=QIMG[idx];
 $("qnum").textContent=`第 ${idx+1} / ${Q.length} 题`;
 $("qtext").textContent=Q[idx][0];
 $("opts").innerHTML=Q[idx][1].map((o,i)=>`<button class="opt" data-i="${i}">${o[0]}</button>`).join("");
 document.querySelectorAll(".opt").forEach(b=>b.onclick=()=>{
   Q[idx][1][+b.dataset.i][1].forEach((k,j)=>score[k]+=j===0?2:1);
   idx++;render();window.scrollTo(0,0);
 });
}
function finish(){
 $("quiz").classList.add("hidden");
 const sorted=Object.entries(score).sort((a,b)=>b[1]-a[1]);
 const [key,top]=sorted[0];const t=TYPES[key];
 const match=Math.min(98,72+top*2);
 const share=`我是「${t.name}」，网球人格匹配 ${t.player}（契合度 ${match}%）\n${t.verdict}\n最佳双打搭档：${t.partner}\n你是哪种网球人格？`;
 $("result").classList.remove("hidden");
 $("rimg").src=RIMG[key];
 $("rname").textContent=t.name;
 $("rplayer").textContent="匹配球员 · "+t.player;
 $("rmatch").textContent=match+"%";
 $("rverdict").textContent=t.verdict;
 $("rtraits").innerHTML=t.traits.map(x=>`<span>${x}</span>`).join("");
 $("rgrid").innerHTML=`<div><b>球场穿搭</b>　${t.outfit}</div><div><b>最佳双打搭档</b>　${t.partner}</div><div><b>你的天敌</b>　${t.enemy}</div>`;
 $("copied").textContent="";
 $("copy").onclick=async()=>{try{await navigator.clipboard.writeText(share);$("copied").textContent="已复制，去评论区找你的双打搭档吧。"}catch(e){$("copied").textContent=share}};
 $("again").onclick=()=>{idx=0;Object.keys(score).forEach(k=>score[k]=0);$("result").classList.add("hidden");$("quiz").classList.remove("hidden");render();window.scrollTo(0,0)};
}
