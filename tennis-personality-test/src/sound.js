(function(){
  const player=document.getElementById('music');
  const button=document.getElementById('sound');
  let request=0;
  function display(active){
    button.setAttribute('aria-pressed',String(active));
    button.setAttribute('aria-label',active?'关闭音乐':'开启音乐');
    button.querySelector('span').textContent=active?'关闭':'音乐';
  }
  function pause(){
    request++;
    player.pause();
    display(false);
  }
  if(!player.canPlayType('audio/mpeg'))return;
  player.volume=.36;
  button.hidden=false;
  button.addEventListener('click',async()=>{
    if(button.getAttribute('aria-pressed')==='true'){pause();return}
    const n=++request;
    display(true);
    try{
      await player.play();
      if(document.hidden)pause();
    }catch(_){
      if(n!==request)return;
      pause();
      button.querySelector('span').textContent='不可用';
      button.setAttribute('aria-label','音乐暂不可用，点击重试');
    }
  });
  player.addEventListener('pause',()=>{if(player.paused)display(false)});
  document.addEventListener('visibilitychange',()=>{if(document.hidden)pause()});
  window.addEventListener('pagehide',pause);
})();
