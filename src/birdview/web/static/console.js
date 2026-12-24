'use strict';
const el=id=>document.getElementById(id);
let mode='',lastFrame=0,pending=false,login='',active=false,notice='',lastMode='',timer;
let hideMonitor=false, loadingImage=null, loadTimer, staleTimer, pollId=0;
const frameTTL=3000;
const labels={idle:'待连接',test:'连接中',preview:'预览中',start:'监测中',stopping:'收尾中',models:'安装中'};
async function request(url,body) {
  const params={cache:'no-store'};
  if(!body && typeof AbortSignal!=='undefined' && AbortSignal.timeout) params.signal=AbortSignal.timeout(3000);
  if(body) Object.assign(params,{method:'POST',headers:{'Content-Type':'application/json','X-Bird-Journal':'manage'},body:JSON.stringify(body)});
  const response=await fetch(url,params);
  if(response.status===401){clearImage();location.reload();throw Error('登录已失效');}
  const result=await response.json();
  if(!response.ok)throw Error(result.error||'请求失败，请检查服务状态。');
  return result;
}
function brightness(){
  el('levelRow').hidden=!el('light').checked;
  el('brightness').textContent=el('level').value;
  el('lightHint').textContent=el('light').checked?'每分钟采光，连续两次达到阈值时开启。持续变暗 5 分钟后待机。':'全天监测，不受画面亮度影响。';
}
function message(text,error=false){
  el('message').textContent=text;
  el('message').classList.toggle('error',error);
}
function controls(state){
  if(state.mode!==mode){
    hideMonitor=false;
    if(state.mode!=='idle'||!state.frame)clearImage();
  }
  mode=state.mode;
  const busy=mode!=='idle';
  el('connection').disabled=busy||pending;
  for(const key of ['save','test','forget','models'])el(key).disabled=busy||pending;
  el('forget').hidden=!state.saved;
  el('autoRow').hidden=!state.secret;
  if(state.secret) el('secretHint').textContent='使用已挂载的设备密码时，请先保存设置并留空密码。';
  el('preview').textContent=mode==='start'?(hideMonitor?'显示画面':'隐藏画面'):mode==='preview'?'停止预览':'实时预览';
  el('preview').disabled=pending||(busy&&mode!=='preview'&&mode!=='start');
  el('start').textContent=mode==='start'?'停止并保存':mode==='stopping'?'正在停止…':'开始监测';
  el('start').disabled=pending||(busy&&mode!=='start')||!state.ready;
  el('start').classList.toggle('danger',mode==='start');
  const connected=state.frame&&mode==='idle';
  el('badge').lastElementChild.textContent=state.error?'操作失败':connected?'已连接':mode==='start'&&state.note.startsWith('待机')?'光线待机':labels[mode];
  el('badge').classList.toggle('on',Boolean(busy||connected));
  el('models').hidden=state.ready;
  el('model').textContent=state.ready?'● 本地模型已就绪':mode==='models'?'正在下载…':'需要模型';
  el('journal').textContent=state.journal;
  el('waiting').textContent=mode==='start'?
    (hideMonitor?'已隐藏画面，监测不受影响':state.note.startsWith('待机')?'光线待机中，恢复监测后显示画面':'正在等待监测画面…'):
    busy?'正在等待摄像头画面…':'测试连接后，画面会显示在这里';
  const id=hideMonitor?0:state.frame;
  if(!id)clearImage();
  else if(id!==lastFrame&&!loadingImage)loadImage(id);
  if(!notice)message(state.note,state.error);
  if(!busy&&['test','preview'].includes(lastMode)&&state.frame&&innerWidth<781)el('message').scrollIntoView({block:'nearest',behavior:'smooth'});
  lastMode=mode;
}
function cancelLoad(){
  clearTimeout(loadTimer);
  if(!loadingImage)return;
  const img=loadingImage;
  loadingImage=null;
  img.onload=img.onerror=null;
  img.removeAttribute('src');
}
function clearImage(){
  cancelLoad();
  clearTimeout(staleTimer);
  lastFrame=0;
  el('still').hidden=true;
  el('still').removeAttribute('src');
}
function loadImage(id){
  // Let one request finish before polling for another image. Never swap in a broken frame.
  const img=new Image();
  loadingImage=img;
  img.alt=el('still').alt;
  img.onload=()=>{
    if(img!==loadingImage||hideMonitor)return;
    clearTimeout(loadTimer);
    clearTimeout(staleTimer);
    loadingImage=null;
    img.onload=img.onerror=null;
    img.id='still';
    el('still').replaceWith(img);
    lastFrame=id;
    if(mode==='start'||mode==='preview'){
      staleTimer=setTimeout(()=>{
        clearImage();
        el('waiting').textContent='画面更新超时，正在重试…';
      },frameTTL);
    }
  };
  img.onerror=()=>{
    if(img!==loadingImage)return;
    cancelLoad();
    if(!lastFrame)el('waiting').textContent='正在重新获取画面…';
  };
  loadTimer=setTimeout(img.onerror,2500);
  img.src='/api/frame?v='+id;
}
async function refresh(){
  clearTimeout(timer);
  if(!active||pending)return;
  const turn=++pollId;
  let retry=false;
  try{
    const state=await request('/api/status');
    if(turn!==pollId||pending)return;
    if(!state||!state.mode||typeof state.frame!=='number')throw Error('无效状态');
    controls(state);
  }catch{
    if(turn!==pollId||pending)return;
    retry=true;
    if(mode!=='start'&&mode!=='preview')clearImage();
    message(lastFrame?'控制台重连中，显示的是上一帧…':'与控制台的连接已中断，正在重试…',true);
  }
  const live=mode==='preview'||(mode==='start'&&!hideMonitor);
  timer=setTimeout(refresh,retry?400:live?240:mode==='idle'?1800:700);
}
async function act(action){
  if(pending)return;
  const body={action};
  if(['test','save','preview','start'].includes(action)){
    if(!el('config').reportValidity())return;
    Object.assign(body,{host:el('host').value,port:+el('port').value,path:el('path').value,user:el('user').value,
        light:el('light').checked,level:+el('level').value,autostart:el('autostart').checked});
    if(action!=='save')body.password=el('password').value;
  }
  if(action==='forget'&&!confirm('清除保存在本机的摄像头设置？已有录像会保留。'))return;
  pending=true;notice='';
  ++pollId;
  clearTimeout(timer);
  if(['start','stop','logout','forget','test','preview'].includes(action))clearImage();
  if(innerWidth<781&&['preview','test','start'].includes(action))el('message').scrollIntoView({block:'center',behavior:'smooth'});
  try{
    const state=await request('/api/control',body);
    if(action==='forget'){el('config').reset();el('password').value='';brightness();}
    if(['start','stop','forget'].includes(action))el('password').value='';
    if(action==='logout'){location.reload();return;}
    pending=false;controls(state);
  }catch(err){notice=err.message;message(notice,true);}
  finally{pending=false;refresh();}
}
async function init(){
  const gate=await request('/api/access');
  el('loading').hidden=true;login=gate.mode;
  if(login!=='open'){
    el('access').hidden=false;
    const first=login==='setup';
    el('repeatLabel').hidden=!first;el('repeat').required=first;
    el('admin').autocomplete=first?'new-password':'current-password';
    el('accessTitle').textContent=first?'设置控制台密码':'登录窗台来客';
    el('accessInfo').textContent=first?'首次使用，请为这台服务设置至少 10 个字符的管理密码。摄像头密码稍后单独填写。':'请输入首次使用时设置的控制台密码。';
    el('enter').textContent=first?'创建密码并继续':'登录';
    return;
  }
  const saved=await request('/api/settings');
  for(const key of ['host','port','user','path','level'])if(key in saved)el(key).value=saved[key];
  for(const key of ['light','autostart'])if(key in saved)el(key).checked=saved[key];
  el('logout').hidden=!gate.login;
  el('links').hidden=el('console').hidden=false;
  brightness();
  active=true;
  refresh();
}
el('access').onsubmit=async event=>{
  event.preventDefault();
  const password=el('admin').value;
  if(login==='setup'&&password!==el('repeat').value){el('loginNotice').textContent='两次输入的密码不一致。';return;}
  try{await request('/api/control',{action:login,password});location.reload();}
  catch(err){el('loginNotice').textContent=err.message;}
};
el('config').onsubmit=event=>{event.preventDefault();act('test');};
for(const key of ['save','forget','models','logout'])el(key).onclick=()=>act(key);
el('preview').onclick=()=>{
  if(mode!=='start')return act(mode==='preview'?'stop':'preview');
  hideMonitor=!hideMonitor;
  if(hideMonitor)clearImage();
  el('preview').textContent=hideMonitor?'显示画面':'隐藏画面';
  refresh();
};
el('start').onclick=()=>act(mode==='start'?'stop':'start');
el('level').oninput=el('light').onchange=brightness;
el('config').oninput=()=>{notice='';};
init().catch(()=>{el('loading').hidden=false;el('loading').textContent='无法连接控制台，请确认访问地址与服务配置一致。';});
