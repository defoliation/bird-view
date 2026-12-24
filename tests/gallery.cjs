// Offline unit tests of gallery handlers, no browser or media engine.
const fs = require('node:fs');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const html = fs.readFileSync(process.argv[2],'utf8');
const script = html.split('<script>')[1].split('</script>')[0];
class Element {
  constructor(tag){ this.tag=tag; this.children=[]; }
  append(e){this.children.push(e)}
  replaceChildren(...rows){this.children=rows}
  setAttribute(k,v){this[k]=v}
  querySelector(k){return get(k)}
  add(o){this.append(o)}
  showModal(){this.open=true}
  close(){this.open=false;this.onclose()}
  play(){return Promise.resolve()}
  pause(){}
  removeAttribute(k){delete this[k]}
  load(){}
}
const elements = new Map();
function get(id){
  if(!elements.has(id)) elements.set(id,new Element(id));
  return elements.get(id);
}
const saved=new Map();
const tables=Array.from(html.matchAll(/<tbody>([\s\S]*?)<\/tbody>/g),([,body])=>{
  const el=new Element('tbody');
  for(const [,date] of body.matchAll(/<tr><td>([\d-]+)<\/td>/g))el.append({firstElementChild:{textContent:date}});
  return el;
});
for(const [,textContent] of html.matchAll(/<details class="(?:stay|brief)"><summary>([\d: -]+)/g)){
  get('visitRows').append({firstElementChild:{textContent},open:false});
}
const env=vm.createContext({document:{getElementById:get,createElement:t=>new Element(t),querySelectorAll:q=>q==='#stats tbody'?tables:[]},
  location:{hash:''},window:{localStorage:{getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)}},scrollTo(){},Option:class{constructor(label,value){this.textContent=label;this.value=value}}});
vm.runInContext(script,env);
const run=s=>vm.runInContext(s,env);
const goto=hash=>{env.location.hash=hash;env.window.onhashchange()};
const items=()=>run('items');
const allUnder=(el)=>[el,...(el.children||[]).flatMap(allUnder)];
const find=(el,name)=>allUnder(el).find(x=>x.className===name);
function sortBy(parent,value){
  const control=find(get(parent),'time-sort');
  assert.ok(control.children.some(o=>o.value===value));
  control.value=value;control.onchange();
}
const profileData=run('profiles');
assert.ok(!get('profiles').hidden);
const visibleIDs=()=>find(get('profiles'),'cards').children.filter(c=>c.tag==='article').map(c=>find(c,'item').href.slice(1));
const ids=Object.keys(profileData).sort();
const qualified=ids.filter(id=>profileData[id].long>0);
const brief=ids.filter(id=>!profileData[id].long);
assert.deepEqual(visibleIDs().sort(),qualified);
assert.equal(get('profiles').children[0].children[0].textContent,'停留个体 · '+qualified.length);
assert.equal(get('stats').className,'stays-only');
goto('#brief');assert.deepEqual(visibleIDs().sort(),brief);
goto('#all');assert.deepEqual(visibleIDs().sort(),ids);
const leaders=find(get('profiles'),'cards').children;
assert.equal(leaders.length,Object.keys(profileData).length);
assert.ok(leaders.length>=1);
for(const card of leaders){
  const href=find(card,'item').href;
  const id=href.slice(1),p=profileData[id];
  assert.ok(p.first<=p.last && p.hours.reduce((a,b)=>a+b)===p.total && p.shot);
  const controls=find(card,'switch').children;
  const image=find(card,'visual').children[0];
  assert.equal(image.src,p.art);
  controls[1].onclick();assert.equal(image.src,p.shot);
  controls[0].onclick();assert.equal(image.src,p.art);
}
sortBy('profiles','other-asc');
assert.equal(saved.get('birdview.order.profiles'),'other-asc');
goto('#time');
const merged=items();
assert.equal(merged.reduce((n,e)=>n+(e.parts?.length||1),0),run('entries.length'));
assert.ok(merged.every((v,i)=>!i||v.start<=merged[i-1].start));
for(const [i,e] of merged.entries()){
  if(!e.parts)continue;
  run('play('+i+',0)');
  let duration=0;
  for(const [j,part] of e.parts.entries()){
    if(j)get('video').onended();
    assert.equal(get('video').src,part.e.media);
    assert.equal(get('source').href,part.e.original);
    get('video').duration=part.e.lengthMs/1000;
    get('video').onloadedmetadata();
    assert.ok(Math.abs(get('video').currentTime-part.skip)<.002);
    if(part.gap)assert.ok(get('cut').textContent.includes(String(part.gap)));
    duration+=get('video').duration-part.skip;
  }
  assert.ok(Math.abs(duration-e.duration)<.002);
  get('begin').onclick();
  assert.equal(get('video').src,e.parts[0].e.media);
  for(const b of e.birds){
    run('play('+i+','+b.at+')');
    get('video').duration=Infinity;
    get('video').onloadedmetadata();
    const part=e.parts.find(p=>p.e.media===get('video').src);
    assert.ok(Math.abs(get('video').currentTime+part.offset-b.at)<.002);
  }
  get('close').onclick();
  assert.equal(get('video').onended,null);
}
if(process.argv[3]==='joins'){
  assert.ok(merged.some(e=>e.parts?.some(p=>p.skip>0)));
  assert.ok(merged.some(e=>e.parts?.some(p=>p.gap>0)));
}
allUnder(get('list')).find(el=>el.textContent==='查看原始分段').onclick();
sortBy('list','asc');
const all=items();
assert.ok(all.length>=1);
assert.ok(all.every((v,i)=>!i||v.start>=all[i-1].start));
const select=allUnder(get('list')).find(el=>el['aria-label']==='筛选日期');
select.value=all[0].date;select.onchange();
assert.ok(items().length && items().every(v=>v.date===select.value));
for(const who of Object.keys(profileData)){
  goto('#'+who);
  const group=items();
  sortBy('list','asc');
  assert.ok(items().every((v,i)=>!i||v.start>=items()[i-1].start));
  sortBy('list','desc');
  assert.equal(saved.get('birdview.order.time'),'asc');
  const record=find(get('list'),'record');
  assert.equal(find(record,'name').textContent,profileData[who].name);
  if(profileData[who].species){
    const panel=find(record,'ai-result');
    assert.ok(panel);
    const texts=allUnder(panel).map(el=>el.textContent);
    assert.ok(texts.includes(profileData[who].species.evidence));
    assert.ok(texts.some(txt=>txt?.includes(profileData[who].species.model)));
    assert.ok(!('samples' in profileData[who].species));
  }
  assert.equal(find(get('list'),'hours').children.length,24);
  const controls=find(record,'switch').children;
  controls[1].onclick();assert.equal(find(record,'visual').href,profileData[who].shot);
  controls[0].onclick();assert.equal(find(record,'visual').href,profileData[who].art);
  assert.ok(group.length>0);
  assert.equal(group.length,all.filter(v=>v.birds.some(b=>b.id===who)).length);
  assert.ok(group.every((v,i)=>v.birds.some(b=>b.id===who)&&(!i||v.start<=group[i-1].start)));
  const cover=get('list').children.find(c=>c.className==='grid').children[0].children[0];
  cover.onclick();
  assert.equal(get('video').src,group[0].media);
  get('video').duration=group[0].duration;
  get('video').onloadedmetadata();
  const target=group[0].birds.find(b=>b.id===who).at;
  assert.ok(Math.abs(get('video').currentTime-target)<1);
  if(group.length>1){
    get('next').onclick();assert.equal(get('video').src,group[1].media);
    get('prev').onclick();assert.equal(get('video').src,group[0].media);
  }
  get('close').onclick();

}
goto('#stats');assert.ok(!get('stats').hidden&&get('list').hidden);
get('longStats').onclick();assert.ok(get('allDays').hidden&&!get('longDays').hidden);
get('allStats').onclick();assert.ok(!get('allDays').hidden&&get('longDays').hidden);
assert.equal(get('stats').className,'');
goto('#pending');
assert.equal(find(get('profiles'),'cards').children.length,Object.values(profileData).filter(p=>p.tentative).length);
sortBy('dayTools','asc');sortBy('detailTools','asc');
const dates=el=>el.children.map(row=>row.firstElementChild.textContent);
for(const table of [...tables,get('visitRows')])assert.deepEqual(dates(table),dates(table).slice().sort());
goto('#trash');sortBy('bin','other-desc');
assert.equal(saved.get('birdview.order.trash'),'other-desc');
async function testDialog(){
  const calls=[];
  env.fetch=async(url,opts)=>{
    assert.equal(url,'/api/video');
    if(opts.method==='POST')calls.push(JSON.parse(opts.body));
    return {ok:true,json:async()=>({needsCode:false})};
  };
  env.location.protocol='http:';
  env.location.reload=()=>{};
  goto('#time');
  const card=find(get('list'),'grid').children[0],remove=find(card,'remove');
  await remove.onclick();
  assert.equal(get('manage').open,true);
  assert.ok(get('effect').textContent.includes('原片'));
  get('cancel').onclick();
  assert.equal(calls.length,0);
  await remove.onclick();await get('confirm').onclick();
  assert.equal(calls[0].action,'trash');
  assert.equal(calls[0].name,all[0].name);
// Simulate another load on the same origin. Storage may be unavailable offline.
for(const storage of [env.window.localStorage,{getItem(){throw Error()},setItem(){throw Error()}}]){
  const ctx=vm.createContext({...env,window:{localStorage:storage},location:{hash:'#time'}});
  vm.runInContext(script,ctx);
  assert.equal(vm.runInContext('preferences.time',ctx),storage===env.window.localStorage?'asc':'desc');
}
  console.log('OK',all.length,'videos,',qualified.length,'stay profiles,',brief.length,'brief only');
}
testDialog().catch(err=>{console.error(err);process.exitCode=1});
