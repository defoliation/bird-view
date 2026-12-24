const entries=/*DATA*/;
const profiles=/*PROFILES*/;
const trash=(()=>{return /*TRASH*/;})()||{revision:0,items:{}};

const byId=id=>document.getElementById(id);
const list=byId('list'),home=byId('profiles'),dialog=byId('player'),video=dialog.querySelector('video');
const people=Object.keys(profiles).sort((a,b)=>a.localeCompare(b));
const staying=people.filter(id=>profiles[id].long>0);
const briefOnly=people.filter(id=>profiles[id].long===0);
const groups={
  profiles:{label:'停留超过 5 秒',title:'停留个体',ids:staying},
  brief:{label:'仅短暂入镜',title:'仅短暂入镜',ids:briefOnly},
  all:{label:'全部档案',title:'全部档案',ids:people}
};
const human=id=>profiles[id]?.name||id;
// Join in capture order before sorting, even when the list is newest-first.
function joinEntries(raw){
  const groups=[];
  for(const e of [...raw].sort((a,b)=>a.name.localeCompare(b.name))){
    const last=groups[groups.length-1];
    if(last && e.join?.previous===last[last.length-1].name)last.push(e);
    else groups.push([e]);
  }
  return groups.map(group=>{
    if(group.length===1)return group[0];
    const parts=[],birds=[],seen=new Set();
    let ms=0;
    for(const e of group){
      const skip=parts.length?e.join.skip:0;
      const offset=(ms-skip)/1000;
      parts.push({e,offset,begin:ms/1000,skip:skip/1000,gap:parts.length?e.join.gap:0});
      for(const mark of e.birds){
        if(seen.has(mark.key))continue;
        seen.add(mark.key);
        birds.push({...mark,at:Math.max(0,offset+mark.at)});
      }
      ms+=e.lengthMs-skip;
    }
    birds.sort((a,b)=>a.at-b.at);
    const names=[...new Set(birds.filter(b=>b.long).map(b=>human(b.id)))];
    const count=birds.filter(b=>!b.long).length;
    if(count)names.push('短暂入镜 '+count+' 次');
    return {...group[0],parts,birds,duration:ms/1000,label:names.join(' / ')||'未确认停留'};
  });
}
const joined=joinEntries(entries);
let splitView=false;
const listing=()=>splitView?entries:joined;
const clock=s=>[Math.floor(s/60),Math.floor(s%60)].map(x=>String(x).padStart(2,'0')).join(':');
function lengthText(n){
  if(!n)return '仅一帧';
  const num=Math.round(n*10),m=Math.floor(num/600);
  return (m?m+' 分 ':'')+(num%600)/10+' 秒';
}
let index=0,items=[],person='',dateFilter='',pending=false,group='profiles';
const mode=new Map();
function build(tag,parent,txt,cls){
  const el=document.createElement(tag);if(txt)el.textContent=txt;
  if(cls)el.className=cls;parent.append(el);return el;
}
function button(parent,text,handler,cls){
  const el=build('button',parent,text,cls);el.onclick=handler;return el;
}
function anchor(parent,text,href,cls){
  const el=build('a',parent,text,cls);el.href=href;return el;
}
function pressed(el,on){el.setAttribute('aria-pressed',String(on))}
// The file viewer can have storage disabled. In that case keep choices in this tab.
const orderChoices={
  profiles:['个体档案','末次出现','首次出现'],
  time:['全部录像','录像时间'],
  clips:['个体录像','录像时间'],
  days:['每日统计','日期'],
  details:['出现明细','出现时间'],
  trash:['回收站','删除时间','录像时间']
};
const preferences={};
const prefKey=scope=>'birdview.order.'+scope;
function choicesFor(scope){
  const [,primary,other]=orderChoices[scope];
  const choices=[['desc',primary+' · 最新在前'],['asc',primary+' · 最早在前']];
  if(other)choices.push(['other-desc',other+' · 最新在前'],['other-asc',other+' · 最早在前']);
  return choices;
}
for(const scope of Object.keys(orderChoices)){
  preferences[scope]='desc';
  try{
    const stored=window.localStorage.getItem(prefKey(scope));
    if(choicesFor(scope).some(([value])=>value===stored))preferences[scope]=stored;
  }catch{}
}
function sortControl(parent,scope,onChange){
  const select=build('select',parent,'','time-sort');
  select.setAttribute('aria-label',orderChoices[scope][0]+'排序');
  for(const [value,label] of choicesFor(scope))select.add(new Option(label,value));
  select.value=preferences[scope];
  select.onchange=()=>{
    preferences[scope]=select.value;
    try{window.localStorage.setItem(prefKey(scope),select.value)}catch{}
    onChange();
  };
  return select;
}
function newest(scope){return preferences[scope].endsWith('desc')}
function ordered(rows,scope,primary,other=primary){
  const value=preferences[scope].startsWith('other-')?other:primary;
  const direction=newest(scope)?-1:1;
  // Numeric recording starts or fixed-width local YYYY-MM-DD HH:mm:ss strings.
  // A copy preserves original data and keeps tied keys in a stable order.
  return Array.from(rows).sort((a,b)=>{
    const x=value(a),y=value(b);
    return x===y?0:x<y?-direction:direction;
  });
}
function binLink(el){anchor(el,'回收站 · '+Object.keys(trash.items).length,'#trash','filter')}
function cover(parent,id,detail){
  const p=profiles[id],box=build('div',parent,'','cover');
  const open=anchor(box,'',detail?p.art:'#'+id,'visual');
  const image=build('img',open);
  image.loading=detail?'eager':'lazy';
  const controls=build('div',box,'','switch');
  const art=button(controls,'插画',()=>switchImage(false));
  const photo=button(controls,'实拍',()=>switchImage(true));
  photo.disabled=!p.shot;
  function switchImage(real){
    real=Boolean(real&&p.shot);
    mode.set(id,real);
    const src=real?p.shot:p.art;
    image.alt=p.name+' · '+(real?'实拍截图':p.method);
    image.src=src;
    image.setAttribute('style',real?p.focus:'');
    if(detail){open.href=src;open.setAttribute('aria-label','查看原图 '+image.alt)}
    else open.setAttribute('aria-label','打开'+p.name+'的档案');
    pressed(art,!real);pressed(photo,real);
  }
  switchImage(mode.get(id));
}
function identity(parent,id,detail){
  const p=profiles[id],line=build('div',parent,'','info');
  build(detail?'h2':'h3',line,p.name,'name');
  build('span',line,p.kind,'species-name');
  if(p.tentative)build('span',line,'个体暂定','tag pending');
  else build('span',line,'参考个体 '+id,'tag');
}
function speciesInfo(parent,p){
  const s=p.species;
  if(!s){
    build('small',parent,p.species_status||'鸟种待识别');
    return;
  }
  const box=build('section',parent,'','ai-result');
  const head=build('div',box,'','row');
  build('strong',head,'GPT 鸟种识别');
  const rank=s.confidence==='不足'?'证据不足':'置信度 · '+s.confidence;
  build('span',head,rank,s.confidence==='高'?'tag':'tag pending');
  if(s.chinese&&['不足','低'].includes(s.confidence))build('small',box,'弱候选 · '+s.chinese);
  if(s.scientific)build('em',box,s.scientific);
  build('p',box,s.evidence);
  if(s.alternative)build('small',box,'易混淆 · '+s.alternative);
  build('small',box,s.frames+' 张实拍裁图 · '+s.model+' · '+s.at.slice(0,10));
}
function timestamps(parent,p){
  const group=build('div',parent,'','appear numbers');
  for(const [key,txt] of [['first','首次出现'],['last','末次出现']]){
    const line=build('span',group,txt);
    build('time',line,p[key]);
  }
}
function cards(){
  home.replaceChildren();
  const current=groups[group];
  const provisional=current.ids.filter(id=>profiles[id].tentative);
  const bar=build('div',home,'','bar');
  const heading=build('h2',bar);
  const tools=build('div',bar,'','tools');
  sortControl(tools,'profiles',()=>filter(pending));
  const review=button(tools,'个体暂定 '+provisional.length,()=>filter(!pending),'filter');
  function switchAll(real){
    people.forEach(id=>mode.set(id,real));cards();
  }
  const swap=build('div',tools,'','switch');
  button(swap,'全部插画',()=>switchAll(false));
  button(swap,'全部实拍',()=>switchAll(true));
  const choices=build('div',home,'','tools groups');
  for(const [key,g] of Object.entries(groups)){
    const tab=anchor(choices,g.label,'#'+key,'filter');
    build('b',tab,String(g.ids.length));
    if(key===group)tab.setAttribute('aria-current','page');
  }
  const summary=build('p',home,'','summary');
  const grid=build('section',home,'','cards');
  function filter(onlyPending){
    pending=onlyPending;pressed(review,pending);
    const ids=pending?provisional:current.ids;
    heading.textContent=current.title+(pending?'（暂定）':'')+' · '+ids.length;
    const description=group==='profiles'?'至少一次确认停留超过 5 秒，同一档案多次来访只计一次。':
      group==='brief'?'未确认有单次停留超过 5 秒的记录，保留录像，单独查看。':
      '包含停留和短暂入镜的所有档案。';
    summary.textContent=description+'点名字查看档案与鉴别依据。个体暂定表示可能与其他档案重复。';
    grid.replaceChildren();
    if(!ids.length)build('p',grid,'暂无符合条件的档案。');
    for(const id of ordered(ids,'profiles',id=>profiles[id].last,id=>profiles[id].first)){
      const p=profiles[id];
      const card=build('article',grid);
      cover(card,id,false);
      const info=anchor(card,'','#'+id,'item');
      identity(info,id,false);
      timestamps(info,p);
      const count=build('div',info,'','count numbers');
      build('span',count,p.days+' 天 · '+p.total+' 次 · '+lengthText(p.seconds));
      build('b',count,listing().filter(e=>e.birds.some(b=>b.id===id)).length+' 段录像 →');
    }
  }
  filter(pending);
}
function profileDetail(id){
  const p=profiles[id];
  const top=build('div',list,'','bar');
  if(!groups[group].ids.includes(id))group=p.long?'profiles':'brief';
  anchor(top,'← 返回'+groups[group].title,'#'+group);
  build('small',top,'档案 '+id+'　·　'+p.method);
  const box=build('div',list,'','record');
  cover(box,id,true);
  const notes=build('div',box,'','notes');
  identity(notes,id,true);
  speciesInfo(notes,p);
  build('p',notes,p.note.replace('根据录像中的外观暂时单列，等待更多画面。',''));
  timestamps(notes,p);
  const stats=build('div',notes,'','metrics');
  for(const [label,value] of [['出现天数',p.days+' 天'],['全部出现',p.total+' 次'],['超过 5 秒',p.long+' 次'],['累计可见',lengthText(p.seconds)]]){
    const item=build('div',stats);build('small',item,label);build('b',item,value);
  }
  const pattern=build('div',list,'','panel');
  const head=build('div',pattern,'','row');
  build('strong',head,'出现规律 · 按到达时间');
  build('small',head,'单次时长中位数 '+lengthText(p.median));
  build('p',pattern,p.pattern,'muted');
  const bars=build('div',pattern,'','hours'), axis=build('div',pattern,'','axis');
  const max=Math.max(...p.hours,1);
  p.hours.forEach((n,h)=>{
    const cell=build('div',bars,n?String(n):'','bin');
    cell.title=h+' 时 · '+n+' 次';
    cell.setAttribute('aria-label',cell.title);
    if(n)cell.setAttribute('style','background:rgba(21,93,75,'+(.55+.45*n/max)+')');
    build('span',axis,h%4===0||h===23?String(h).padStart(2,'0'):'');
  });
  const days=build('div',pattern,'','days');
  for(const [date,[n,sec]] of ordered(Object.entries(p.byDay),'clips',row=>row[0])){
    build('span',days,date+'　'+n+' 次 · '+lengthText(sec),'chip');
  }
}
function startAt(e){
  const bird=e.birds.find(b=>b.id===person)||e.birds.find(b=>b.long);
  return Math.max(0,(bird?bird.at:e.jump)-.65);
}
let playingPart=null;
function play(i,at,partNumber){
  const e=items[i];
  if(!e)return;
  index=i;
  const target=at??startAt(e);
  const parts=e.parts||[{e,offset:0,begin:0,skip:0,gap:0}];
  let j=partNumber??0;
  if(partNumber===undefined)while(j+1<parts.length && parts[j+1].begin<=target)j++;
  const part=parts[j],src=part.e;
  playingPart=src;
  byId('chapters').hidden=!e.parts;
  const chapter=byId('chapter');
  chapter.replaceChildren();
  parts.forEach((p,k)=>chapter.add(new Option((k+1)+' / '+parts.length+'　'+p.e.time+
    (p.gap?'　缺约 '+p.gap+' 秒':''),String(k))));
  chapter.value=String(j);
  chapter.onchange=()=>play(i,undefined,Number(chapter.value));
  byId('cut').textContent=part.gap?'此处缺少约 '+part.gap+' 秒，已跳过':
    part.skip?'已跳过 '+part.skip+' 秒重复画面':parts.some(p=>p.gap)?'含时间缺口，详见分段':'自动连播';
  byId('downloadSeries').hidden=!e.combined?.path;
  byId('downloadSeries').href=e.combined?.path||'';
  byId('removePlaying').textContent=e.parts?'删除当前分段':'删除视频';
  byId('source').textContent=e.parts?'本段原片':'原片';
  byId('mp4').textContent=e.parts?'本段 MP4':'打开 MP4';
  byId('title').textContent=e.date+'　'+e.time+'　·　'+e.label;
  byId('prev').disabled=i===0;
  byId('next').disabled=i===items.length-1;
  byId('error').textContent='';
  byId('source').hidden=!src.original;
  byId('source').href=src.original||'';
  byId('mp4').href=src.media;
  if(!dialog.open)dialog.showModal();
  const seek=partNumber===undefined?Math.max(part.skip,target-part.offset):part.skip;
  video.onloadedmetadata=()=>{
    video.currentTime=Math.min(seek,Math.max(0,video.duration-.05));
    video.play().catch(()=>{if(playingPart===src && dialog.open)byId('error').textContent='请点播放继续。'});
  };
  video.onended=()=>{if(dialog.open && !manage.open && playingPart===src && j+1<parts.length)play(i,undefined,j+1)};
  video.onerror=()=>{byId('error').textContent='浏览器无法播放，请打开 MP4 或原片。'};
  video.src=src.media;
}
byId('next').onclick=()=>play(index+1);
byId('prev').onclick=()=>play(index-1);
byId('begin').onclick=()=>play(index,0);
byId('close').onclick=()=>dialog.close();
dialog.onclose=()=>{video.pause();video.onerror=null;video.onended=null;video.onloadedmetadata=null;video.removeAttribute('src');video.load()};

const cameraBase=(location.pathname||'').match(/^\/c\/c[a-f0-9]{12}\//)?.[0]||'/';
const videoApi=cameraBase+'api/video';
const manage=byId('manage');
let actionTarget=null;
let submitting=false;
function information(message){byId('notice').textContent=message}
function lockAction(lock){
  submitting=lock;
  byId('confirm').disabled=lock;
  byId('cancel').disabled=lock;
}
async function ask(e,action){
  const deleting=action==='trash';
  const selected={name:e.name,action,revision:trash.revision};
  actionTarget=selected;
  if(dialog.open)video.pause();
  byId('actionTitle').textContent=deleting?'删除这段视频？':'恢复这段视频？';
  byId('which').textContent=e.date+' '+e.time+'　·　'+clock(e.duration)+(e.label?'　·　'+e.label:'');
  byId('effect').textContent=deleting?
    '整段视频将从所有设备的列表和相关档案移除，统计随之更新。原片和预览保留在本机，可在回收站恢复。':
    '这段视频将重新加入所有设备的列表、档案和统计。';
  byId('confirm').textContent=deleting?'移入回收站':'确认恢复';
  byId('confirm').className=deleting?'danger':'';
  byId('confirm').hidden=false;
  byId('confirm').disabled=true;
  byId('access').hidden=true;
  byId('pin').value='';
  information('');
  manage.showModal();
  if(location.protocol==='file:'){
    byId('confirm').hidden=true;
    information('离线页面仅供查看，请在电脑上运行 birdview serve 后打开本机网页管理视频。');
    return;
  }
  try{
    const reply=await fetch(videoApi,{cache:'no-store'});
    if(!reply.ok)throw Error();
    const settings=await reply.json();
    if(selected!==actionTarget)return;
    byId('access').hidden=!settings.needsCode;
    byId('confirm').disabled=false;
  }catch{information('无法连接档案服务，请刷新重试。')}
}
byId('removePlaying').onclick=()=>ask(playingPart,'trash');
byId('cancel').onclick=()=>manage.close();
manage.oncancel=event=>{if(submitting)event.preventDefault()};
manage.onclose=()=>{actionTarget=null;byId('pin').value=''};
byId('confirm').onclick=async()=>{
  if(!actionTarget||submitting)return;
  const code=byId('pin').value;
  if(!byId('access').hidden&&!/^\d{8}$/.test(code)){information('请输入 8 位管理码。');return}
  lockAction(true);
  information('正在更新档案和统计…');
  try{
    const reply=await fetch(videoApi,{method:'POST',referrerPolicy:'same-origin',headers:{
      'Content-Type':'application/json','X-Bird-Journal':'manage'
    },body:JSON.stringify({...actionTarget,code})});
    byId('pin').value='';
    if(reply.ok){
      if(actionTarget.action==='trash' && person && items.length===1)location.replace('#time');
      location.reload();return;
    }
    const messages={401:'管理码不正确。',403:'该页面无操作权限，请从服务地址重新进入。',
      404:'视频已不在当前列表，请刷新。',409:'列表已发生变化，请刷新后再操作。',410:'预览文件缺失，暂时无法恢复。',
      423:'另一项操作正在进行，请稍后重试。',429:'尝试次数过多，请稍后再试。',503:'更新失败。请关闭正在编辑的统计表，再重试。'};
    information(messages[reply.status]||'更新失败，请刷新后检查。');
  }catch{information('连接中断，请刷新后检查操作结果。')}
  lockAction(false);
};
function recycle(){
  const bin=byId('bin');bin.replaceChildren();
  const bar=build('div',bin,'','bar');
  build('h2',bar,'视频回收站');
  const tools=build('div',bar,'','tools');
  sortControl(tools,'trash',recycle);
  anchor(tools,'← 返回全部录像','#time');
  build('p',bin,'回收站中的视频不计入档案和统计。原片与预览仍保存在本机，可随时恢复。','summary');
  const deleted=ordered(Object.values(trash.items),'trash',e=>e.removed,e=>e.date+' '+e.time);
  if(!deleted.length)build('p',bin,'回收站为空。');
  for(const e of deleted){
    const row=build('div',bin,'','row trash-row'),text=build('div',row);
    build('strong',text,e.date+'　'+e.time+'　·　'+clock(e.duration));
    build('small',text,'删除于 '+e.removed);
    button(row,'恢复',()=>ask(e,'restore'),'filter');
  }
}
function marks(body,e,i){
  if(!e.birds.length){build('small',body,'未形成连续记录');return}
  const marksByTime=ordered(e.birds,person?'clips':'time',b=>b.at);
  const brief=marksByTime.filter(b=>!b.long);
  const jumpTo=b=>play(i,Math.max(0,b.at-(b.long ? .3 : 1)));
  for(const b of marksByTime.filter(b=>b.long)){
    button(body,human(b.id)+'　'+clock(b.at),()=>jumpTo(b),b.id===person?'jump active':'jump');
  }
  if(!brief.length)return;
  const more=build('details',body,null,'passes');
  more.open=brief.length===e.birds.length||brief.some(b=>b.id===person);
  build('summary',more,'短暂入镜 · '+brief.length+' 次');
  for(const b of brief){
    const line=build('div',more,null,'pass');
    button(line,'▶ '+clock(b.at),()=>jumpTo(b),b.id===person?'jump active':'jump');
    build('span',line,human(b.id)+' · '+(b.seconds===undefined?'短暂入镜':lengthText(b.seconds)));
    if(b.shot){
      const a=anchor(line,'看截图',b.shot);a.target='_blank';a.rel='noopener';
    }
  }
  if(brief.length>1)build('small',more,'同一只鸟可能多次入镜。');
}

// Reorder existing rows, retaining expanded details and both statistics modes.
function orderStats(scope){
  const containers=scope==='days'?document.querySelectorAll('#stats tbody'):[byId('visitRows')];
  for(const container of containers){
    const width=scope==='days'?10:19;
    const rows=ordered(container.children,scope,row=>row.firstElementChild.textContent.trim().slice(0,width));
    container.replaceChildren(...rows);
  }
}
for(const [scope,parent] of [['days','dayTools'],['details','detailTools']]){
  sortControl(byId(parent),scope,()=>orderStats(scope));
  orderStats(scope);
}
function showStats(onlyLong){
  byId('allDays').hidden=onlyLong;byId('longDays').hidden=!onlyLong;
  byId('stats').className=onlyLong?'stays-only':'';
  pressed(byId('allStats'),!onlyLong);pressed(byId('longStats'),onlyLong);
}
byId('allStats').onclick=()=>showStats(false);
byId('longStats').onclick=()=>showStats(true);
byId('refresh').onclick=()=>location.reload();
showStats(true);
function render(){
  if(dialog.open)dialog.close();
  const hash=location.hash.slice(1),time=hash==='time';
  person=people.includes(hash)?hash:'';
  list.hidden=!(time||person);
  home.hidden=!list.hidden||hash==='stats'||hash==='trash';
  byId('bin').hidden=hash!=='trash';
  if(hash==='trash')recycle();
  byId('stats').hidden=hash!=='stats';
  document.querySelectorAll('nav a').forEach(a=>{
    if(a.hash==='#'+(time||hash==='trash'?'time':hash==='stats'?'stats':'profiles'))a.setAttribute('aria-current','page');
    else a.removeAttribute('aria-current');
  });
  list.replaceChildren();
  if(!home.hidden){
    pending=hash==='pending';
    group=pending?'all':Object.hasOwn(groups,hash)?hash:'profiles';
    cards();
  }
  if(list.hidden)return;
  if(person)profileDetail(person);
  const scope=person?'clips':'time';
  const all=ordered(person?listing().filter(e=>e.birds.some(b=>b.id===person)):listing(),scope,e=>e.start);
  items=all.filter(e=>!dateFilter||e.date===dateFilter);
  const top=build('div',list,'','bar');
  build('h2',top,(time?'全部鸟类录像':human(person)+'的录像')+' · '+items.length+' 段');
  const tools=build('div',top,'','tools');
  button(tools,splitView?'合并播放':'查看原始分段',()=>{splitView=!splitView;render()},'filter');
  const select=build('select',tools);select.setAttribute('aria-label','筛选日期');
  select.add(new Option('全部日期',''));
  for(const d of new Set(all.map(e=>e.date)))select.add(new Option(d,d));
  select.value=dateFilter;select.onchange=()=>{dateFilter=select.value;render()};
  sortControl(tools,scope,render);
  binLink(tools);
  build('small',list,time?'停留超过 5 秒的单独显示。展开短暂入镜可看截图，次数不代表鸟的只数。':'点击录像直接播放对应个体。一次来访可能跨多段录像。');
  let day='',grid;
  if(!items.length)build('p',list,'暂无相关录像。');
  items.forEach((e,i)=>{
    if(day!==e.date){
      day=e.date;build('div',list,day,'day');grid=build('section',list,'','grid');
    }
    const card=build('article',grid);
    const cover=build('button',card,'','preview');
    cover.setAttribute('aria-label','播放 '+e.date+' '+e.time+' '+e.label);
    const img=build('img',cover);img.alt='';img.loading='lazy';img.src=e.image;
    build('span',cover,'▶','play');build('span',cover,clock(e.duration),'badge');
    cover.onclick=()=>play(i);
    const body=build('div',card,'','jumps'),row=build('div',body,'','row');
    build('strong',row,e.time);
    if(e.parts){
      const gaps=e.parts.filter(p=>p.gap);
      build('span',row,e.parts.length+' 段合并'+(gaps.length?' · '+gaps.length+' 处缺口':' · 连续'),gaps.length?'gap':'chip');
      const actions=build('div',body,null,'series');
      if(e.combined?.path)anchor(actions,'下载合并原片',e.combined.path);
      button(actions,'从头连播',()=>play(i,0),'jump');
      if(gaps.length)build('small',body,gaps.map(p=>clock(p.begin)+' 处缺约 '+p.gap+' 秒').join(' · '),'gap');
    }else{
      const remove=button(row,'删除',()=>ask(e,'trash'),'remove');
      remove.setAttribute('aria-label','删除 '+e.date+' '+e.time+' 的视频');
    }
    marks(body,e,i);
  });
}
window.onhashchange=()=>{dateFilter='';render();scrollTo(0,0)};
render();
// Compare the published page version while viewing the roster. Never reload
// a player, confirmation dialog, or another page in the middle of an action.
if(location.protocol==='http:'||location.protocol==='https:'){
  let edition='',checking=false;
  async function refreshRoster(){
    if(checking||document.hidden||(edition&&home.hidden))return;
    checking=true;
    try{
      const response=await fetch(location.pathname,{method:'HEAD',cache:'no-store'});
      const tag=response.ok&&response.headers.get('etag');
      if(!tag)return;
      if(!edition)edition=tag;
      else if(edition!==tag&&!home.hidden&&!document.hidden&&!dialog.open&&!manage.open)location.reload();
    }catch{/* An offline viewer keeps its last working snapshot. */}
    finally{checking=false}
  }
  refreshRoster();
  window.setInterval(refreshRoster,30000);
  document.addEventListener('visibilitychange',refreshRoster);
  window.addEventListener('hashchange',refreshRoster);
}
