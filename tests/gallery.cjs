// Offline unit tests of gallery handlers, no browser or media engine.
const fs = require('node:fs');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const html = fs.readFileSync(process.argv[2],'utf8');
const script = html.split('<script>')[1].split('</script>')[0];
class Element {
  constructor(tag){ this.tag=tag; this.children=[]; }
  append(e){this.children.push(e)}
  replaceChildren(){this.children=[]}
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
const env=vm.createContext({document:{getElementById:get,createElement:t=>new Element(t),querySelectorAll:()=>[]},
  location:{hash:''},window:{},scrollTo(){},Option:class{}});
vm.runInContext(script,env);
const run=s=>vm.runInContext(s,env);
const goto=hash=>{env.location.hash=hash;env.window.onhashchange()};
const items=()=>run('items');
const allUnder=(el)=>[el,...(el.children||[]).flatMap(allUnder)];
const find=(el,name)=>allUnder(el).find(x=>x.className===name);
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
goto('#time');
const all=items();
assert.ok(all.length>=1);
assert.ok(all.every((v,i)=>!i||v.start>=all[i-1].start));
const select=get('list').children[0].children[1];
select.value=all[0].date;select.onchange();
assert.ok(items().length && items().every(v=>v.date===select.value));
for(const who of Object.keys(profileData)){
  goto('#'+who);
  const group=items();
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
  console.log('OK',all.length,'videos,',qualified.length,'stay profiles,',brief.length,'brief only');
}
testDialog().catch(err=>{console.error(err);process.exitCode=1});
