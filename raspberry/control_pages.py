"""Settings and actor override pages served by the Pi on the home network."""

from __future__ import annotations


NAV_CSS = (
    ".pi-nav{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 20px;font:600 14px Arial,sans-serif}"
    ".pi-nav a{padding:10px 14px;border:1px solid #385046;border-radius:6px;color:#c2d0c8;"
    "text-decoration:none}"
    ".pi-nav a[aria-current=page]{background:#1c3029;border-color:#a7d879;color:#a7d879}"
)


def navigation(current: str) -> str:
    """Render the links shared by all Pi pages."""
    links = (("/", "Live readings"), ("/settings", "Terrarium Settings"), ("/override", "Actor Override"))
    items = "".join(
        f'<a href="{path}"{" aria-current=page" if path == current else ""}>{label}</a>'
        for path, label in links
    )
    return f'<nav class="pi-nav">{items}</nav>'


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark">
<title>__TITLE__</title>
<style>
:root{color-scheme:dark;font-family:Arial,sans-serif}
*{box-sizing:border-box}
body{margin:0;padding:20px;background:#101b18;color:#f2f5ef}
main{width:min(820px,100%);margin:0 auto}
h1{font:400 28px Georgia,serif;margin:0 0 16px}
.note{color:#9eafa5;font-size:14px;line-height:1.5}
.message{min-height:20px;color:#a7d879;font-weight:600}
.message.error{color:#ff9b89}
details,.actor{margin:10px 0;padding:14px;background:#1c3029;border:1px solid #385046;border-radius:8px}
details details{background:#172721;margin:8px 0 0}
summary{cursor:pointer;font-weight:600;text-transform:capitalize}
.field{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-top:10px;font-size:14px}
.field>span:first-child{text-transform:capitalize}
.unused{margin-left:8px;color:#d8a95b;font-size:11px;text-transform:none}
input,select,button{font:16px Arial,sans-serif;color:#f2f5ef;background:#101b18;border:1px solid #50624b;border-radius:6px;padding:8px}
input[type=number],input[type=time],input[type=text]{width:150px}
input[type=checkbox]{width:22px;height:22px}
input[type=range]{width:100%;padding:0}
button{cursor:pointer;font-weight:600;padding:10px 16px}
button.primary{background:#3d5a2e;border-color:#a7d879}
button:disabled{opacity:.5;cursor:default}
.bar{position:sticky;bottom:0;display:flex;gap:10px;padding:12px 0;background:#101b18}
.actors{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:10px}
.actors .actor{margin:0;display:flex;flex-direction:column;gap:10px}
.actor header,.row{display:flex;justify-content:space-between;align-items:center;gap:8px}
.actor.manual{border-color:#f2cd73}
.state{font-size:13px;color:#9eafa5}
__NAV_CSS__
</style>
</head>
<body>
<main>
__NAV__
<h1>__TITLE__</h1>
__BODY__
</main>
<script>
__SCRIPT__
</script>
</body>
</html>"""


def _page(path: str, title: str, body: str, script: str) -> str:
    return (
        _PAGE.replace("__TITLE__", title)
        .replace("__NAV_CSS__", NAV_CSS)
        .replace("__NAV__", navigation(path))
        .replace("__BODY__", body)
        .replace("__SCRIPT__", script)
    )


_SETTINGS_BODY = """<p class="note">Saved on the Pi and applied immediately. Fields marked
<span class="unused">no effect yet</span> are stored but not used by the controller.</p>
<p id="message" class="message" role="status"></p>
<form id="form">
<div id="season-picker" class="actor"></div>
<div id="fields"></div>
<div class="bar"><button id="save" class="primary" type="submit" disabled>Save settings</button>
<button id="reload" type="button">Discard changes</button></div>
</form>"""


_SETTINGS_SCRIPT = r"""
const form=document.querySelector('#form');
const fields=document.querySelector('#fields');
const picker=document.querySelector('#season-picker');
const message=document.querySelector('#message');
const save=document.querySelector('#save');
const USED=[/^schedule\.(sunrise|sunset)$/,/^seasons\.[^.]+\.(day|night)\.(temperature|humidity)\./,
 /^seasons\.rainy\.rainstorm\./,/^fan_control\.fan_levels_percent\.(low|medium|high|max)$/,
 /^lighting\.dawn_dusk_transition_minutes$/,/^aquarium\./,/^(waterfall|orchid_dripper)\./,
 /^safety\.(temperature_too_low_c|temperature_too_high_c|sensor_stale_timeout_sec|no_heartbeat_timeout_sec)$/];
let draft=null;
function el(tag,text){const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node;}
function label(key){return String(key).replace(/_/g,' ');}
function show(text,isError){message.textContent=text;message.classList.toggle('error',Boolean(isError));}
function field(parent,key,path){
 const value=parent[key];
 if(value!==null&&typeof value==='object'){
  const group=el('details');
  group.append(el('summary',label(key)));
  for(const child of Object.keys(value)){
   if(path.length===2&&path[0]==='seasons'&&child==='active')continue;
   group.append(field(value,Array.isArray(value)?Number(child):child,path.concat(child)));
  }
  return group;
 }
 const row=el('label');row.className='field';
 const name=el('span',label(key));
 if(!USED.some(pattern=>pattern.test(path.join('.')))){const tag=el('span','no effect yet');tag.className='unused';name.append(tag);}
 const input=el('input');
 if(typeof value==='boolean'){input.type='checkbox';input.checked=value;input.onchange=()=>parent[key]=input.checked;}
 else if(typeof value==='number'){input.type='number';input.step='any';input.required=true;input.value=value;
  input.oninput=()=>{if(input.value!=='')parent[key]=Number(input.value);};}
 else{input.type=/^\d{2}:\d{2}$/.test(value)?'time':'text';input.required=input.type==='time';input.value=value??'';
  input.oninput=()=>parent[key]=input.value;}
 row.append(name,input);
 return row;
}
function renderSeasonPicker(){
 const seasons=draft.seasons||{};
 const names=Object.keys(seasons);
 picker.replaceChildren();
 picker.hidden=!names.length;
 if(!names.length)return;
 const row=el('label');row.className='field';
 const select=el('select');
 for(const name of names){const option=el('option',label(name));option.value=name;select.append(option);}
 select.value=names.includes('rainy')&&seasons.rainy.active?'rainy':names.find(name=>seasons[name].active)||'rainy';
 select.onchange=()=>{for(const name of names)seasons[name].active=name===select.value;};
 row.append(el('span','Active season'),select);
 picker.append(row);
}
async function load(){
 save.disabled=true;show('Loading...');
 try{
  const response=await fetch('/api/settings',{cache:'no-store'});
  if(!response.ok)throw new Error(response.statusText);
  draft=(await response.json()).settings;
  renderSeasonPicker();
  fields.replaceChildren(...Object.keys(draft).filter(key=>key!=='ui'&&key!=='version').map(key=>field(draft,key,[key])));
  save.disabled=false;show('');
 }catch(error){show(`Could not load settings: ${error.message}`,true);}
}
form.addEventListener('invalid',event=>{let node=event.target.closest('details');while(node){node.open=true;node=node.parentElement.closest('details');}},true);
form.onsubmit=async event=>{
 event.preventDefault();save.disabled=true;show('Saving...');
 try{
  const response=await fetch('/api/settings',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(draft)});
  if(!response.ok)throw new Error(response.statusText);
  show('Settings saved and applied.');
 }catch(error){show(`Not saved: ${error.message}`,true);}
 save.disabled=false;
};
document.querySelector('#reload').onclick=load;
load();
"""


_OVERRIDE_BODY = """<p class="note">A manual override wins over automatic control until it expires or you
choose Auto. The leak alarm always switches water and heat outputs off.</p>
<p id="message" class="message" role="status"></p>
<div id="actors" class="actors"></div>"""


_OVERRIDE_SCRIPT = r"""
const LONG=[30,60,120,240];
const ACTORS=[
 ...[1,2,3,4,5,6].map(n=>({id:`fan-${n}`,type:'Fan',name:`Fan ${n}`,level:true,minutes:LONG})),
 ...[1,2,3,4].map(n=>({id:`led-${n}`,type:'LED',name:`LED ${n}`,level:true,minutes:LONG})),
 {id:'heat-lamp',type:'Heat Lamp',name:'Heat lamp (DO6)',output:6,minutes:[15,30,60]},
 {id:'mistmaker',type:'Mist Maker',name:'Mist maker (DO5)',output:5,minutes:[5,10,30]},
 {id:'irrigation',type:'Pump',name:'Irrigation pump (DO4)',output:4,minutes:[0.5,1,2,5]},
 {id:'waterfall',type:'Pump',name:'Waterfall pump (DO10)',output:10,minutes:LONG}
];
const message=document.querySelector('#message');
function el(tag,text){const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node;}
function show(text,isError){message.textContent=text;message.classList.toggle('error',Boolean(isError));}
function duration(minutes){
 if(minutes<1)return `${minutes*60} seconds`;
 const [amount,unit]=minutes<60?[minutes,'minute']:[minutes/60,'hour'];
 return `${amount} ${unit}${amount===1?'':'s'}`;
}
async function send(actor,body){
 try{
  const response=await fetch('/api/override',{method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({actor_type:actor.type,actor_name:actor.id,...body})});
  if(!response.ok)throw new Error(response.statusText);
  show(`${actor.name}: ${body.mode==='auto'?'back to automatic':'override applied'}.`);
  await refresh();
 }catch(error){show(`${actor.name}: ${error.message}`,true);}
}
for(const actor of ACTORS){
 const card=el('section');card.className='actor';
 const header=el('header');actor.current=el('span','--');actor.current.className='state';
 header.append(el('strong',actor.name),actor.current);
 actor.mode=el('div','Automatic');actor.mode.className='state';
 const select=el('select');select.setAttribute('aria-label',`${actor.name} duration`);
 for(const minutes of actor.minutes){const option=el('option',duration(minutes));option.value=minutes;select.append(option);}
 const manual=(state,intensity)=>send(actor,{mode:'manual',state,intensity,duration_minutes:Number(select.value)});
 const buttons=el('div');buttons.className='row';
 const on=el('button','On'),off=el('button','Off'),auto=el('button','Auto');
 let slider=null;
 on.onclick=()=>manual(true,slider?Number(slider.value):100);
 off.onclick=()=>manual(false,0);
 auto.onclick=()=>send(actor,{mode:'auto'});
 buttons.append(on,off,auto);
 card.append(header,actor.mode);
 if(actor.level){
  slider=el('input');slider.type='range';slider.min=0;slider.max=100;slider.value=50;
  const value=el('span','50%');slider.oninput=()=>value.textContent=`${slider.value}%`;
  const row=el('div');row.className='row';row.append(el('span','Level'),value);
  card.append(row,slider);
 }
 card.append(select,buttons);
 actor.card=card;
 document.querySelector('#actors').append(card);
}
function currentState(actor,status){
 const commands=status.commands||{};
 if(actor.level){
  const fan=actor.type==='Fan';
  const command=commands[fan?'esp32/cmd/fans':'esp32/cmd/lights']||{};
  const value=(fan?command.channels:command.leds)?.[actor.id.replace('-','')];
  return typeof value==='number'?`${value}%`:'--';
 }
 const feedback=status.moxa?.outputs?.[`DO@DO-${String(actor.output).padStart(2,'0')}`];
 if(feedback===0||feedback===1||typeof feedback==='boolean')return feedback?'ON':'OFF';
 return commands['moxa/cmd/output']?.[`do${actor.output}`]||'--';
}
async function refresh(){
 try{
  const response=await fetch('/api/status',{cache:'no-store'});
  if(!response.ok)throw new Error(response.statusText);
  const status=await response.json();
  for(const actor of ACTORS){
   const override=status.control?.overrides?.[actor.id];
   actor.current.textContent=currentState(actor,status);
   actor.card.classList.toggle('manual',Boolean(override));
   if(!override){actor.mode.textContent='Automatic';continue;}
   const value=override.state??`${override.level}%`;
   const until=override.expires_at?` until ${new Date(override.expires_at*1000).toLocaleTimeString()}`:'';
   actor.mode.textContent=`Manual ${value}${until}`;
  }
 }catch{show('Pi status unavailable',true);}
}
refresh();
window.setInterval(refresh,3000);
"""


SETTINGS_HTML = _page("/settings", "Terrarium Settings", _SETTINGS_BODY, _SETTINGS_SCRIPT)
OVERRIDE_HTML = _page("/override", "Actor Override", _OVERRIDE_BODY, _OVERRIDE_SCRIPT)
