(async()=>{
const el=id=>document.getElementById(id), key='utilityhub.overview.v1';
let state={occupied:'',pending:'',target:92,notes:[],links:[],activity:[],collapsed:false};
let store;
try{store=await UHPreferences('overview',key,msg=>el('overview-status').textContent=msg);Object.assign(state,store.value||{});
if(store.mode==='cloud'){el('overview-status').textContent='Private cloud preferences; avoid entering resident information in quick notes.';
if(store.value===null&&store.legacy&&confirm('Import existing dashboard preferences stored in this browser into your private Toolkit account?')){Object.assign(state,store.legacy);await store.save(state);}}
}catch(e){el('overview-status').textContent='Cannot load preferences: '+e.message;return;}
function save(){store.save(state);}
function activity(message){state.activity.unshift({message,date:new Date().toLocaleString()});state.activity=state.activity.slice(0,10);save();renderActivity();}
function removeButton(fn){const b=document.createElement('button');b.type='button';b.className='overview-remove';b.textContent='×';b.setAttribute('aria-label','Remove item');b.onclick=fn;return b;}
function renderStats(){for(const k of ['occupied','pending','target'])el(k).value=state[k];el('overview-occupancy').textContent=state.occupied===''?'—':(Number(state.occupied)/350*100).toFixed(1)+'%';el('stats-summary').textContent=(state.occupied===''?'Vacant: not entered':'Vacant: '+(350-Number(state.occupied)))+' · Target: '+state.target+'%';}
function renderNotes(){const list=el('notes-list');list.replaceChildren();state.notes.forEach((n,i)=>{const li=document.createElement('li'),check=document.createElement('input'),span=document.createElement('span');check.type='checkbox';check.checked=n.done;check.setAttribute('aria-label','Complete task');span.textContent=n.text;span.classList.toggle('overview-done',n.done);check.onchange=()=>{n.done=check.checked;save();renderNotes();};li.append(check,span,removeButton(()=>{state.notes.splice(i,1);save();renderNotes();}));list.append(li);});}
function renderLinks(){const list=el('links-list');list.replaceChildren();state.links.forEach((n,i)=>{const li=document.createElement('li'),a=document.createElement('a');a.textContent=n.name;try{const u=new URL(n.url);if(!['https:','http:'].includes(u.protocol))return;a.href=u.href;}catch(e){return;}a.target='_blank';a.rel='noopener noreferrer';li.append(a,removeButton(()=>{state.links.splice(i,1);save();renderLinks();}));list.append(li);});}
function renderActivity(){const list=el('activity-list');list.replaceChildren();if(!state.activity.length){const li=document.createElement('li');li.textContent='No recent activity yet.';list.append(li);}state.activity.forEach(n=>{const li=document.createElement('li');li.textContent=n.message+' · '+n.date;list.append(li);});}
function collapse(){el('dashboard-layout').classList.toggle('overview-collapsed',state.collapsed);el('overview-toggle').textContent=state.collapsed?'Expand':'Collapse';el('overview-toggle').setAttribute('aria-expanded',String(!state.collapsed));}
el('overview-toggle').onclick=()=>{state.collapsed=!state.collapsed;save();collapse();};
el('stats-form').onsubmit=e=>{e.preventDefault();for(const k of ['occupied','pending','target'])state[k]=el(k).value;renderStats();activity('Community statistics updated');};
el('note-form').onsubmit=e=>{e.preventDefault();const text=el('note-input').value.trim();if(!text)return;state.notes.push({text,done:false});el('note-input').value='';save();renderNotes();};
el('link-form').onsubmit=e=>{e.preventDefault();const url=new URL(el('link-url').value);if(!['http:','https:'].includes(url.protocol)){el('overview-status').textContent='Use an HTTP or HTTPS website address.';return;}state.links.push({name:el('link-name').value.trim(),url:url.href});e.target.reset();save();renderLinks();};
el('clear-activity').onclick=()=>{state.activity=[];save();renderActivity();};
document.querySelectorAll('#dashboard .gadget-card a').forEach(a=>a.addEventListener('click',()=>activity('Opened '+a.closest('.gadget-card').querySelector('.gadget-name').textContent)));
renderStats();renderNotes();renderLinks();renderActivity();collapse();
})();
