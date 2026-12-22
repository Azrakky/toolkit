window.UHFiles={
 async request(action,method='GET',data){
  const r=await fetch('/api/private-files/'+action,{method,headers:{'Content-Type':'application/json'},...(data?{body:JSON.stringify(data)}:{})});const v=await r.json();if(!r.ok)throw Error(v.error||'Private file operation failed');return v;
 },
 async upload(file,category='documents',label=''){
  if(!file||file.size>20*1024*1024)throw Error('Choose a file up to 20 MB.');
  const data=await new Promise((yes,no)=>{const fr=new FileReader();fr.onload=()=>yes(String(fr.result).split(',')[1]);fr.onerror=no;fr.readAsDataURL(file)});
  return this.request('upload','POST',{name:file.name,category,label,data});
 },
 url(id,inline=false){return '/api/private-files/download?id='+encodeURIComponent(id)+(inline?'&inline=1':'')}
};
(async()=>{
 const panel=document.getElementById('private-files-panel');if(!panel)return;
 const s=document.getElementById('private-file-status'),list=document.getElementById('private-file-list'),form=document.getElementById('private-file-form');
 try{const me=await (await fetch('/api/me')).json();if(me.storage_mode!=='cloud')return;panel.hidden=false;
 async function refresh(){const v=await UHFiles.request('list?category=documents');list.replaceChildren();for(const f of v.files){const row=document.createElement('li'),a=document.createElement('a'),del=document.createElement('button');a.href=UHFiles.url(f.id);a.textContent=f.name+' ('+Math.ceil(f.size/1024)+' KB)';del.type='button';del.className='subtle-button';del.textContent='Remove';del.onclick=async()=>{if(!confirm('Remove this saved file?'))return;try{const r=await UHFiles.request('delete','POST',{id:f.id});s.textContent=r.warning||'File removed.';await refresh()}catch(e){s.textContent=e.message}};row.append(a,' ',del);list.append(row)}if(!v.files.length)list.textContent='No saved files yet.';}
 form.onsubmit=async e=>{e.preventDefault();const btn=form.querySelector('button');btn.disabled=true;try{s.textContent='Saving privately…';await UHFiles.upload(document.getElementById('private-file-input').files[0]);form.reset();s.textContent='File saved.';await refresh()}catch(e){s.textContent=e.message}finally{btn.disabled=false}};
 await refresh();
 const importer=document.getElementById('browser-import-button');
 if(importer)importer.onclick=async()=>{const f=document.getElementById('browser-import-input').files[0];if(!f||f.size>12*1024*1024){s.textContent='Choose a browser preference JSON export under 12 MB.';return;}
 if(!confirm('Import old preferences into this account? Existing cloud values will be left unchanged.'))return;
 importer.disabled=true;
 try{const data=JSON.parse(await f.text());let count=0;
 for(const [key,legacy] of [['overview','utilityhub.overview.v1'],['shortlinks','utilityhub.savedShortLinks.v1'],['reminder_mapping','uh-reminder-column-numbers']]){if(data[legacy]==null)continue;const store=await UHPreferences(key,legacy,msg=>s.textContent=msg);if(store.value!==null)continue;const value=typeof data[legacy]==='string'?JSON.parse(data[legacy]):data[legacy];if(await store.save(value))count++;}
 const old=data['utilityhub.communityLogos.v1'];if(old){const oldLogos=typeof old==='string'?JSON.parse(old):old;const existing=(await UHFiles.request('list?category=logos')).files;
 for(const logo of oldLogos){if(existing.some(x=>x.label.toLowerCase()===String(logo.name).toLowerCase()))continue;if(!/^data:image\/(png|jpeg|gif|webp);base64,/.test(logo.data))continue;await UHFiles.request('upload','POST',{name:logo.filename,category:'logos',label:logo.name,data:logo.data.split(',')[1]});count++;}}
 s.textContent='Imported '+count+' preference group(s)/logos. Reload the dashboard. Existing cloud values were preserved.';
 }catch(e){s.textContent='Import stopped: '+e.message+'; previous successful imports are retained.'}finally{importer.disabled=false}};
 }catch(e){s.textContent=e.message;}
})();
