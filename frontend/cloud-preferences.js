/* Server-side versioned preferences; no silent cloud->browser fallback. */
window.UHPreferences=async function(key,legacyKey,report){
 const read=()=>{try{return JSON.parse(localStorage.getItem(legacyKey)||'null')}catch{return null}};
 const request=async(method='GET',body)=>{const r=await fetch('/api/preferences/'+key,{method,headers:{'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{})});const v=await r.json();if(!r.ok)throw Error(v.error||'Preference storage unavailable');return v};
 const info=await request();let revision=info.revision,queue=Promise.resolve(),blocked=false;
 return {mode:info.mode,value:info.mode==='local'?read():info.value,
 legacy:read(),save(value){const snapshot=JSON.parse(JSON.stringify(value));
 if(info.mode==='local'){try{localStorage.setItem(legacyKey,JSON.stringify(snapshot));return Promise.resolve(true)}catch(e){report('Browser storage unavailable.');return Promise.resolve(false)}}
 queue=queue.then(async()=>{if(blocked)return false;try{const v=await request('POST',{revision,value:snapshot});revision=v.revision;report('Saved privately in Toolkit.');return true}catch(e){blocked=true;report(e.message+' Unsaved changes remain in this page; reload after copying them.');return false}});return queue}};
};
