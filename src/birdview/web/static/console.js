'use strict';
const el=id=>document.getElementById(id);
let mode='',lastFrame=0,pending=false,login='',active=false,notice='',lastMode='',timer;
let hideMonitor=false, loadingImage=null, loadTimer, staleTimer, pollId=0;
const frameTTL=3000;
let camera='main',devices=[],fleetStamp='',editAction='',aiTurn=0,aiPending=false,aiView=null;
const scoped=path=>camera==='main'?path:path+(path.includes('?')?'&':'?')+'camera='+camera;
const isAI=()=>location.hash==='#ai';
const selected=()=>devices.find(d=>d.id===camera);
const nameOf=id=>devices.find(d=>d.id===id)?.name||'当前摄像头';
function node(tag,text){
  const child=document.createElement(tag);
  if(text!==undefined)child.textContent=text;
  return child;
}
function renderDevices(rows){
  devices=rows;
  const stamp=camera+JSON.stringify(rows);
  if(fleetStamp===stamp)return;
  fleetStamp=stamp;
  const list=el('cameraList'),removed=el('removedList');
  list.replaceChildren();removed.replaceChildren();
  let count=0,on=0;
  for(const d of rows){
    const b=node('button');
    b.type='button';
    if(d.archived){
      b.textContent='恢复';
      b.onclick=()=>changeDevice('restore',d.id);
      const row=node('div');row.className='row';row.append(node('span',d.name),b);
      removed.append(row);
      continue;
    }
    ++count;
    if(d.mode==='start'&&!d.standby)++on;
    b.className='device'+(d.error?' failed':d.mode==='start'?' running':'');
    b.setAttribute('aria-pressed',String(d.id===camera));
    b.append(node('i'),node('span',d.name),node('small',d.error?'连接异常':d.standby?'待机':d.recording?'录像中':d.mode==='idle'&&d.saved?'已配置':labels[d.mode]));
    b.onclick=()=>{if(d.id!==camera)switchDevice(d.id)};
    list.append(b);
  }
  el('removedDevices').hidden=!rows.some(d=>d.archived);
  el('fleetCount').lastElementChild.textContent=on+' / '+count+' 台监测中';
  el('fleetCount').classList.toggle('on',on>0);
  el('selectedName').textContent=nameOf(camera);
  el('aiCamera').textContent=nameOf(camera)+' · 鸟种鉴定';
  el('archive').title='查看「'+nameOf(camera)+'」的鸟类档案';
  el('archive').href=camera==='main'?'/journal':'/c/'+camera+'/journal/';
  el('removeCamera').hidden=camera==='main';
}
async function refreshDevices(){
  if(!active||pending)return;
  const current=camera;
  try{
    const data=await request('/api/cameras');
    if(current!==camera||pending)return;
    renderDevices(data.cameras);
    if(el("fleetError").textContent.includes("正在重试"))el("fleetError").textContent="";
    if(!selected()||selected().archived)await switchDevice('main');
  }catch{el('fleetError').textContent='设备列表暂时不可用，正在重试。'}
}
function editDevice(action){
  if(pending||aiPending)return;
  editAction=action;
  el('deviceTitle').textContent=action==='add'?'添加摄像头':'重命名摄像头';
  el('deviceName').value=action==='add'?'':nameOf(camera);
  el('deviceError').textContent='';
  el('editDevice').showModal();el('deviceName').focus();
}
async function changeDevice(action,key,name){
  if(pending||aiPending)return;
  if(action==='remove'&&!confirm('移除「'+nameOf(key)+'」？设置和录像会保留，可在已移除列表中恢复。'))return;
  pending=true;++pollId;
  el('fleetError').textContent='';
  try{
    const result=await request('/api/cameras',{action,camera:key,name});
    if(el('editDevice').open)el('editDevice').close();
    renderDevices(result.cameras);
    pending=false;
    if(action!=='rename'){
      if(isAI())location.hash='cameras';
      await switchDevice(result.id);
    }
  }catch(err){el(el('editDevice').open?'deviceError':'fleetError').textContent=err.message;}
  finally{pending=false;refresh();}
}
let cities={},previewSeq=0,previewTimer,hasSavedPassword=false,mounted=false;
const zoneDefault=()=>Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';
function numberValue(id){
  const value=el(id).value;
  return value===''?null:Number(value);
}
function scheduleInfo(){
  const plan={mode:el('planMode').value};
  if(plan.mode==='solar'){
    plan.city=el('city').value;
    plan.before=numberValue('beforeSun');
    plan.after=numberValue('afterSun');
    if(plan.city==='custom'){
      plan.city='';plan.lat=numberValue('latitude');plan.lon=numberValue('longitude');
    }
  }
  if(plan.mode==='fixed'){
    plan.start=el('fromTime').value;plan.end=el('toTime').value;
  }
  if(plan.mode==='fixed'||(plan.mode==='solar'&&!plan.city))plan.zone=el('zone').value.trim();
  return plan;
}
function previewPlan(){
  const seq=++previewSeq,plan=scheduleInfo(),panel=el('planSummary');
  clearTimeout(previewTimer);
  panel.classList.toggle('error',false);
  if(!['solar','fixed'].includes(plan.mode)){panel.textContent='';return;}
  if(plan.mode==='solar'&&(!plan.city&&(plan.lat==null||plan.lon==null))){
    panel.textContent='选择城市或填写坐标后，可预览今天的监测时段。';return;
  }
  panel.textContent='正在计算监测时段…';
  previewTimer=setTimeout(async()=>{
    try{
      const result=await request('/api/schedule',{action:'preview',camera,schedule:plan});
      if(seq!==previewSeq)return;
      panel.textContent=result.date+' · '+result.zone+'\n'+result.text.split(' · ').join('\n');
    }catch(err){
      if(seq!==previewSeq)return;
      panel.classList.toggle('error',true);panel.textContent=err.message;
    }
  },220);
}
function updatePlan(){
  const m=el('planMode').value,custom=el('city').value==='custom';
  const solar=m==='solar',fixed=m==='fixed';
  el('solarPanel').hidden=!solar;el('clockPanel').hidden=!fixed;
  el('coords').hidden=!custom;el('zoneRow').hidden=!(fixed||(solar&&custom));
  el('levelRow').hidden=m!=='light';
  for(const id of ['latitude','longitude'])el(id).disabled=!(solar&&custom);
  for(const id of ['beforeSun','afterSun'])el(id).disabled=!solar;
  for(const id of ['fromTime','toTime'])el(id).disabled=!fixed;
  el('zone').disabled=el('zoneRow').hidden;
  el('brightness').textContent=el('level').value;
  el('lightHint').textContent=({
    solar:'每天在本机按所选地点计算。无需定位，不向外部服务发送位置。',
    fixed:'按所选时区每天执行，结束早于开始时跨午夜。',
    light:'每分钟采光，连续两次达到阈值时开启。持续变暗 5 分钟后待机。',
    always:'全天监测，不受时间和画面亮度影响。'
  })[m];
  previewPlan();
}
function passwordHint(){
  const remember=el('remember').checked;
  el('forgetPassword').hidden=!hasSavedPassword;
  el('password').placeholder=hasSavedPassword&&remember?'已加密保存，留空沿用':mounted?'留空使用挂载密码':'请输入设备密码';
  el('secretHint').textContent=remember?
    (hasSavedPassword?'留空沿用，输入新密码并保存可更新。修改设备地址、路径或账号需重新输入。':'保存设置或开始监测时加密保存。密码不会回填到网页。'):
    (mounted?'留空使用已挂载的密码，请先保存连接信息。':hasSavedPassword?'取消后点击保存设置会移除已存密码。':'密码仅用于本次连接。');
  el('autostart').disabled=!remember&&!mounted;
  if(!remember&&mounted===false)el('autostart').checked=false;
}
function loadConfig(saved){
  el('config').reset();
  el('password').value='';
  hasSavedPassword=false;mounted=null;
  el('remember').checked=saved.remember??true;
  el('autostart').checked=!!saved.autostart;
  for(const key of ['host','port','user','path','level'])if(key in saved)el(key).value=saved[key];
  const plan=saved.schedule||{};
  el('planMode').value=plan.mode||('light' in saved?(saved.light?'light':'always'):'solar');
  el('city').value=plan.city||(plan.lat!=null?'custom':'');
  el('latitude').value=plan.lat??'';
  el('longitude').value=plan.lon??'';
  el('beforeSun').value=plan.before??30;
  el('afterSun').value=plan.after??30;
  el('fromTime').value=plan.start||'06:00';
  el('toTime').value=plan.end||'18:00';
  el('zone').value=plan.zone||zoneDefault();
  passwordHint();
  updatePlan();
}
async function switchDevice(id){
  if(pending||aiPending||!devices.some(d=>d.id===id&&!d.archived))return;
  pending=true;clearTimeout(timer);++pollId;++aiTurn;
  el('connection').disabled=true;
  for(const id of ['save','test','preview','start','forget','removeCamera'])el(id).disabled=true;
  clearImage();camera=id;notice='';mode=lastMode='';hideMonitor=false;
  renderDevices(devices);
  loadConfig({});
  el('fleetError').textContent='';
  el('message').textContent='正在切换摄像头…';
  try{loadConfig(await request(scoped('/api/settings')));}
  catch(err){el('fleetError').textContent=err.message;}
  finally{pending=false;showPage();}
}
function showPage(){
  if(!active)return;
  const ai=isAI();
  el('cameraPage').hidden=ai;el('aiPage').hidden=!ai;
  for(const id of ['cameraTab','aiTab']){
    if((id==='aiTab')===ai)el(id).setAttribute('aria-current','page');
    else el(id).removeAttribute('aria-current');
  }
  clearTimeout(timer);++pollId;++aiTurn;
  if(ai){
    clearImage();aiView=null;
    el('jobs').replaceChildren();
    for(const id of ['countDone','countTodo','countCheck'])el(id).textContent='—';
    for(const id of ['connectAI','disconnectAI','autoAI','identify'])el(id).disabled=true;
    el('autoAI').checked=false;el('aiError').textContent='';el('aiState').textContent='正在读取设置…';
    aiRequest();
  }else refresh();
}
function displayAI(state){
  aiView=state;
  const connected=state.connected;
  el('aiBadge').textContent=!state.available?'未安装 Codex CLI':connected?'ChatGPT 已连接':state.busy==='login'?'授权中':'尚未连接';
  el('aiBadge').classList.toggle('on',connected);
  el('loginHint').textContent=!state.available?
    (state.container?'当前容器未安装 Codex CLI。云端鉴定不可用，本地建档不受影响。':'请先在这台电脑安装 Codex CLI，并确保已加入 PATH。'):
    state.container?'使用容器内已登录的 ChatGPT 账号。':'复用本机 Codex CLI 的 ChatGPT 登录。尚未登录时将打开官方登录页。';
  el('connectAI').hidden=connected;
  el('connectAI').disabled=!!state.busy||!state.available;
  el('disconnectAI').hidden=!connected;el('disconnectAI').disabled=false;
  el('autoAI').checked=state.auto;el('autoAI').disabled=!connected||(!state.auto&&!!state.busy);
  el('identify').disabled=!connected||!!state.busy||!state.pending;
  el('countTodo').textContent=state.pending;el('countDone').textContent=state.completed;el('countCheck').textContent=state.uncertain;
  el('aiState').textContent=(state.busy&&state.busy!=='login'?nameOf(state.busy)+' · ':'')+state.message;
  const jobs=el('jobs');jobs.replaceChildren();
  if(!state.history.length)jobs.append(node('p','还没有提交过鉴定任务。'));
  for(const item of state.history){
    const row=node('div');row.className='row';
    row.append(node('time',item.time),node('span',item.count+' 份'),node('span',item.complete?'已完成':'待核对'));
    jobs.append(row);
  }
}
async function aiRequest(action){
  if(!active||!isAI()||pending||aiPending)return;
  const consent=action==='identify'||action==='enable';
  if(consent){
    if(!aiView)return;
    const scope=action==='enable'?'本次运行期间自动识别此后新建的档案':'识别当前 '+aiView.pending+' 份待鉴定档案';
    if(!confirm('「'+nameOf(camera)+'」'+scope+'？将向 ChatGPT 发送鸟类裁图，可能含有周围背景并消耗账号额度。')){
      el('autoAI').checked=aiView.auto;return;
    }
  }
  const turn=++aiTurn;
  if(action){
    aiPending=true;
    el('aiError').textContent='';
    for(const id of ['connectAI','disconnectAI','autoAI','identify'])el(id).disabled=true;
  }
  try{
    const result=await request(scoped('/api/ai'),action?{camera,action,consent,selection:aiView?.selection}:null);
    if(turn===aiTurn)displayAI(result);
  }catch(err){
    if(turn===aiTurn){
      if(aiView)displayAI(aiView);
      el('aiError').textContent=err.message;
    }
  }finally{if(action)aiPending=false;}
}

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
  mounted=state.secret;hasSavedPassword=!!state.hasPassword;passwordHint();
  el('removeCamera').disabled=busy||pending;

  el('preview').textContent=mode==='start'?(hideMonitor?'显示画面':'隐藏画面'):mode==='preview'?'停止预览':'实时预览';
  el('preview').disabled=pending||(busy&&mode!=='preview'&&mode!=='start');
  el('start').textContent=mode==='start'?'停止并保存':mode==='stopping'?'正在停止…':'开始监测';
  el('start').disabled=pending||(busy&&mode!=='start')||!state.ready;
  el('start').classList.toggle('danger',mode==='start');
  const connected=state.frame&&mode==='idle';
  el('badge').lastElementChild.textContent=state.error?'操作失败':connected?'已连接':mode==='start'&&state.note.startsWith('待机')?(state.scheduled?'定时待机':'光线待机'):labels[mode];
  el('badge').classList.toggle('on',Boolean(busy||connected));
  el('models').hidden=state.ready;
  el('model').textContent=state.ready?'● 本地模型已就绪':mode==='models'?'正在下载…':'需要模型';
  el('journal').textContent=state.journal;
  el('waiting').textContent=mode==='start'?
    (hideMonitor?'已隐藏画面，监测不受影响':state.note.startsWith('待机')?'待机中，恢复监测后显示画面':'正在等待监测画面…'):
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
  img.src=scoped('/api/frame?v='+id);
}
async function refresh(){
  clearTimeout(timer);
  if(!active||pending||isAI())return;
  const turn=++pollId;
  let retry=false;
  try{
    const state=await request(scoped('/api/status'));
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
  const body={action,camera};
  if(['test','save','preview','start'].includes(action)){
    if(!el('config').reportValidity())return;
    Object.assign(body,{host:el('host').value,port:+el('port').value,path:el('path').value,user:el('user').value,
        light:el('planMode').value==='light',level:+el('level').value,autostart:el('autostart').checked,
        remember:el('remember').checked});
    if(action==='save'||action==='start'){
      body.schedule=scheduleInfo();
      if(body.schedule.mode==='solar'&&!body.schedule.city&&(body.schedule.lat==null||body.schedule.lon==null)){
        message('请先选择摄像头所在城市，或填写经纬度。',true);notice='location';el('city').focus();return;
      }
    }
    if(action!=='save'||body.remember)body.password=el('password').value;
  }
  if(action==='forget_password'&&!confirm('清除当前摄像头已加密保存的密码？同时关闭服务启动后自动监测。'))return;
  if(action==='forget'&&!confirm('清除保存在本机的摄像头设置？已有录像会保留。'))return;
  pending=true;notice='';
  ++pollId;
  clearTimeout(timer);
  if(['start','stop','logout','forget','test','preview'].includes(action))clearImage();
  if(innerWidth<781&&['preview','test','start'].includes(action))el('message').scrollIntoView({block:'center',behavior:'smooth'});
  try{
    const state=await request('/api/control',body);
    if(action==='forget')loadConfig({});
    if(action==='forget_password'){
      el('password').value='';el('remember').checked=false;el('autostart').checked=false;
    }
    if(action==='save'&&state.hasPassword)el('password').value='';
    if(['start','stop','forget'].includes(action))el('password').value='';
    if(action==='logout'){location.reload();return;}
    pending=false;if(!isAI())controls(state);refreshDevices();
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
  const [saved,initial,presets]=await Promise.all([request('/api/settings'),request('/api/cameras'),request('/api/cities')]);
  cities=presets;
  for(const name of Object.keys(cities))el('city').add(new Option(name,name));
  const zones=Intl.supportedValuesOf?.('timeZone')||[];
  for(const tz of new Set(['UTC','Asia/Shanghai',...zones]))el('zoneList').append(new Option(tz,tz));
  renderDevices(initial.cameras);
  loadConfig(saved);
  el('logout').hidden=!gate.login;
  el('links').hidden=el('console').hidden=false;
  active=true;
  window.onhashchange=showPage;
  showPage();
  setInterval(refreshDevices,3000);
  setInterval(()=>{if(!isAI())previewPlan()},60000);
  setInterval(()=>{if(isAI())aiRequest()},3000);
}
el('addCamera').onclick=()=>editDevice('add');
el('renameCamera').onclick=()=>editDevice('rename');
el('removeCamera').onclick=()=>changeDevice('remove',camera);
el('cancelEdit').onclick=()=>el('editDevice').close();
el('deviceForm').onsubmit=event=>{event.preventDefault();changeDevice(editAction,camera,el('deviceName').value);};
el('connectAI').onclick=()=>aiRequest('connect');
el('disconnectAI').onclick=()=>aiRequest('disconnect');
el('autoAI').onchange=()=>aiRequest(el('autoAI').checked?'enable':'pause');
el('identify').onclick=()=>aiRequest('identify');
el('refreshAI').onclick=()=>{el('aiError').textContent='';aiRequest()};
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
el('forgetPassword').onclick=()=>act('forget_password');
el('remember').onchange=passwordHint;
el('level').oninput=el('planMode').onchange=updatePlan;
el('city').onchange=()=>{
  const city=cities[el('city').value];
  if(city){
    el('latitude').value=city[0];el('longitude').value=city[1];el('zone').value=city[2]||'Asia/Shanghai';
  }
  updatePlan();
};
for(const id of ['beforeSun','afterSun','fromTime','toTime','latitude','longitude','zone'])el(id).oninput=previewPlan;
el('config').oninput=()=>{notice='';};
init().catch(()=>{el('loading').hidden=false;el('loading').textContent='无法连接控制台，请确认访问地址与服务配置一致。';});
