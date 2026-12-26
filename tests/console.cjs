// Exercise the real console handlers without a camera, browser account or network.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const code = fs.readFileSync(path.join(__dirname,'../src/birdview/web/static/console.js'),'utf8');
const controls = new Map();
function get(id) {
  if (!controls.has(id)) controls.set(id, {
    hidden:true, textContent:'', reset(){},add(){},append(){},replaceChildren(){},setAttribute(){}, classList:{toggle(){}}, lastElementChild:{},
    removeAttribute(name) {delete this[name];}, scrollIntoView(){}
  });
  return controls.get(id);
}
let state={mode:'start',note:'录像中',ready:true,frame:1};
let posts=0,offline=false,holdImage=false,staged;
let nextTimer=0;
const timers=new Map();
function expire(delay){
  const matching=[...timers.entries()].filter(([,event])=>event.delay===delay);
  assert.equal(matching.length,1);
  for(const [id,event] of matching){timers.delete(id);event.fn();}
}
class MockImage {
  set src(value){this.path=value;staged=this;if(!holdImage)queueMicrotask(()=>this.onload?.());}
  get src(){return this.path;}
  removeAttribute(){this.path=undefined;}
  replaceWith(img){controls.set('still',img);}
  hidden=false;
}
get('still').replaceWith=img=>controls.set('still',img);
const context=vm.createContext({
  document:{getElementById:get,createElement:()=>({append(){},setAttribute(){}})},innerWidth:1280,window:{},setInterval(){},Option:class{},
  Image:MockImage,
  setTimeout(fn,delay){const id=++nextTimer;timers.set(id,{fn,delay});return id;},
  clearTimeout(id){timers.delete(id);},location:{reload(){}},
  fetch:async (url,options)=>{
    if(options.method==='POST')posts++;
    if(offline)throw Error('simulated polling interruption');
    const replies={'/api/access':{mode:'open'},'/api/status':state,'/api/settings':{},'/api/cameras':{cameras:[]},'/api/cities':{}};
    return {ok:true,status:200,json:async()=>replies[url]};
  }
});
const run=expr=>vm.runInContext(expr,context);
const tick=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
  run(code);
  await tick();
  assert.equal(get('still').src,'/api/frame?v=1');
  assert.equal(get('still').id,'still');
  assert.equal(get('still').hidden,false);
  assert.equal(get('preview').disabled,false);
  state.frame++;
  await run('refresh()');
  assert.equal(get('still').src,'/api/frame?v=2');
  offline=true;
  await run('refresh()');
  assert.equal(get('still').hidden,false);
  assert.match(get('message').textContent,/上一帧/);
  offline=false;
  holdImage=true;
  state.frame=3;
  await run('refresh()');
  staged.onerror();
  assert.equal(get('still').src,'/api/frame?v=2');
  await run('refresh()');
  const pending=staged;
  state.frame=4;
  await run('refresh()');
  assert.equal(staged,pending);
  expire(2500);
  await run('refresh()');
  staged.onload();
  assert.equal(get('still').src,'/api/frame?v=4');
  offline=true;
  await run('refresh()');
  expire(3000);
  assert.equal(get('still').hidden,true);
  offline=false;
  state.frame=5;
  await run('refresh()');
  const late=staged.onload;
  get('preview').onclick();
  await tick();
  assert.equal(get('still').hidden,true);
  assert.equal(get('still').src,undefined);
  late();
  assert.equal(get('still').hidden,true);
  holdImage=false;
  state.frame++;
  get('preview').onclick();
  await tick();
  assert.equal(get('still').src,'/api/frame?v=6');
  assert.equal(get('start').textContent,'停止并保存');
  assert.equal(posts,0,'Hiding a monitor frame must not change the camera state');
  state.frame=0;
  state.note='待机 · 60 秒后复查';
  await run('refresh()');
  assert.equal(get('still').hidden,true);
  assert.equal(get('badge').lastElementChild.textContent,'光线待机');
  console.log('Console monitor controls OK');
})().catch(error=>{console.error(error);process.exitCode=1;});
