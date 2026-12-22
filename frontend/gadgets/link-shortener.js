(async()=>{
const el=id=>document.getElementById(id), key='utilityhub.savedShortLinks.v1';
let current=null, saved=[];
const status=s=>el('shortStatus').textContent=s;
let store;
try{store=await UHPreferences('shortlinks',key,status);
let v=store.value;if(store.mode==='cloud'&&v===null&&store.legacy&&confirm('Import saved links from this browser privately?')){v=store.legacy;await store.save(v);}
if(Array.isArray(v))saved=v.filter(x=>x&&typeof x.original==='string'&&/^https:\/\/is\.gd\/[A-Za-z0-9_]+$/.test(x.short));
}catch(e){status('Could not load saved links: '+e.message);return}
function persist(){store.save(saved);return true;}
function show(item){current=item;el('shortUrl').value=item.short;el('shortResult').hidden=false;}
function qr(url){el('type').value='website';el('type').dispatchEvent(new Event('change'));el('url').value=url;el('form').requestSubmit();el('result').scrollIntoView({behavior:'smooth'});}
async function copy(url){try{await navigator.clipboard.writeText(url);status('Link copied.');}catch{el('shortUrl').focus();el('shortUrl').select();status('Select and copy the link manually.');}}
function renderSaved(){const root=el('savedLinks');root.replaceChildren();if(!saved.length){root.textContent='No saved links yet.';return;}saved.forEach((item,i)=>{const row=document.createElement('div');row.style.marginTop='12px';const text=document.createElement('p');text.style.overflowWrap='anywhere';text.textContent=item.short+' → '+item.original;row.append(text);const actions=document.createElement('div');actions.className='actions';for(const [label,fn] of [['Load',()=>{el('longUrl').value=item.original;el('alias').value='';show(item);status('Saved link loaded.');}],['Copy',()=>{show(item);copy(item.short);}],['QR',()=>qr(item.short)],['Remove',()=>{saved.splice(i,1);persist();renderSaved();}]]){const b=document.createElement('button');b.textContent=label;b.onclick=fn;actions.append(b);}row.append(actions);root.append(row);});}
el('shortForm').onsubmit=async e=>{e.preventDefault();const original=el('longUrl').value.trim(),alias=el('alias').value.trim();current=null;el('shortResult').hidden=true;el('shorten').disabled=true;status('Creating link…');try{const r=await fetch('/api/links/shorten',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:original,alias})});const data=await r.json();if(!r.ok||!data.short_url)throw Error(data.error||'Unable to shorten link.');show({original,short:data.short_url});status('Link created. Test it before sharing.');}catch(e){status(e.message||'Unable to reach service.');}finally{el('shorten').disabled=false;}};
el('copyLink').onclick=()=>current&&copy(current.short);el('useShort').onclick=()=>current&&qr(current.short);el('useOriginal').onclick=()=>current&&qr(current.original);el('saveLink').onclick=()=>{if(!current)return;if(!saved.some(x=>x.short===current.short)){saved.unshift({...current});if(persist())status('Link saved.');renderSaved();}else status('Link already saved.');};renderSaved();
})();
