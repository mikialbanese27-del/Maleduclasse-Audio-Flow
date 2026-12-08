"""Regression: v0.7 startup cannot fail before a project opens."""
from pathlib import Path
import re
import shutil
import subprocess

STATIC = Path(__file__).resolve().parents[1] / 'static'


def test_sync_stamp_initialized_before_user_can_open_project():
    js = (STATIC / 'app.js').read_text(encoding='utf-8')
    assert js.count('var mafSyncStamp=null,mafSyncPollBusy=false;') == 1
    assert js.index('var mafSyncStamp=null,mafSyncPollBusy=false;') < js.index('async function openProject(')


def test_removed_zoom_slider_has_no_unconditional_handler():
    js = (STATIC / 'app.js').read_text(encoding='utf-8')
    html = (STATIC / 'index.html').read_text(encoding='utf-8')
    assert 'id="zoom"' not in html
    assert "$('#zoom').oninput=" not in js
    assert "$('#timelineScroller').addEventListener('wheel'" in js


def test_javascript_startup_smoke(tmp_path):
    node = shutil.which('node')
    if not node:
        return  # Other tests still verify the exact original regression.
    js = STATIC / 'app.js'
    html = (STATIC / 'index.html').read_text(encoding='utf-8')
    ids = re.findall(r'id="([^"]+)"', html)
    harness = r'''
const fs=require('fs'), vm=require('vm');
const text=fs.readFileSync(process.argv[2],'utf8');
const ids=new Set(JSON.parse(process.argv[3]));
const elements=new Map();
function el(id){
 if(!elements.has(id))elements.set(id,{
    hidden:false, value:'', textContent:'', innerHTML:'', style:{}, dataset:{},
    addEventListener(){}, click(){}, focus(){}, setSelectionRange(){},
    classList:{add(){},remove(){},toggle(){}},
    getBoundingClientRect(){return {left:0,right:100,top:0,bottom:100}},
    scrollLeft:0,scrollTop:0,querySelectorAll(){return []}
 });
 return elements.get(id);
}
const context={console,Set,Map,Date,Math,JSON,Promise,URLSearchParams,
  ResizeObserver:class {observe(){}},
  setTimeout(){return 1},clearTimeout(){},setInterval(){},
  localStorage:{getItem(){return null},setItem(){}},
  prompt(){return 'Test'},
  window:{addEventListener(){}},
  document:{hidden:false,activeElement:null,
   querySelector(s){const id=s.startsWith('#')?s.slice(1):'';return ids.has(id)?el(id):null},
   querySelectorAll(){return []},addEventListener(){},body:{dataset:{}}},
  fetch:async url=>({ok:true,headers:{get(){return 'application/json'}},json:async()=>
    String(url).endsWith('/projects')?[]:String(url).endsWith('/preferences')?{}:{} })
};
vm.createContext(context);
vm.runInContext(text,context,{filename:'app.js'});
(async()=>{
 await vm.runInContext(`(async()=>{
   stopPlayback=()=>{};
   refresh=async()=>{};
   projects=async()=>{};
   setView=()=>{};
   mafSyncStamp='before';
   await openProject('test-project');
   if(mafSyncStamp!==null)throw Error('sync cursor not reset');
 })()`,context);
 console.log('STARTUP_OPEN_PROJECT_OK');
})().catch(e=>{console.error(e);process.exitCode=1});
'''
    script = tmp_path / 'smoke.js'
    script.write_text(harness, encoding='utf-8')
    import json
    p = subprocess.run([node, str(script), str(js), json.dumps(ids)], capture_output=True, text=True, timeout=10)
    assert p.returncode == 0, p.stdout + p.stderr
    assert 'STARTUP_OPEN_PROJECT_OK' in p.stdout
