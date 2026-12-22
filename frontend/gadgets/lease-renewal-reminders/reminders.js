'use strict';
const $=id=>document.getElementById(id), api='/api/lease-renewal-reminders/';
let job='',records=[],mapping={},info={},selected=new Set(),overrides=new Set(),addresses={},generated=new Set(),delivered=new Set(),blob=null,filename='',previewURL='',previewBlob=null,busy=false,dirty=false;
const required=['unit','name','expiration','rent'];
function today(){const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')}
$('issue').value=$('deliveredDate').value=today();
function text(id,msg,err=false){$(id).textContent=msg;$(id).classList.toggle('error',err)}
function el(tag,txt,cls){const e=document.createElement(tag);if(txt!=null)e.textContent=txt;if(cls)e.className=cls;return e}
async function post(action,payload={},binary=false){
 const res=await fetch(api+action,{method:'POST',headers:{'Content-Type':'application/json'},credentials:'same-origin',body:JSON.stringify({job,...payload})});
 if(!res.ok){let msg='Request failed ('+res.status+')';try{msg=(await res.json()).error||msg}catch{}throw Error(msg)}
 if(!binary)return res.json();
 const disp=res.headers.get('Content-Disposition')||'';let name=(disp.match(/filename\*=UTF-8''([^;]+)/)||[])[1];
 return {blob:await res.blob(),name:name?decodeURIComponent(name):'download'};
}
async function run(fn){if(busy)return;busy=true;document.body.style.cursor='progress';try{await fn()}catch(e){text('status',e.message,true)}finally{busy=false;document.body.style.cursor=''}}
function option(value,label){const o=el('option',label);o.value=value;return o}
function loadInfo(obj){
 info={...info,...obj};mapping={...(obj.mapping||mapping)};
 $('sheet').replaceChildren(...info.sheets.map(s=>option(s,s)));$('sheet').value=info.sheet;$('header').value=info.header;
 $('mapping').replaceChildren();
 for(const [key,label] of Object.entries(info.fields)){
  const l=el('label',label+(required.includes(key)?' *':'')),s=el('select');s.dataset.key=key;s.append(option('','Not mapped'),...info.columns.map(c=>option(c.number,c.label)));s.value=mapping[key]||'';l.append(s);$('mapping').append(l);
 }
 $('mappingPanel').hidden=false;
}
function setData(obj,resetSelection=false){
 records=obj.records||[];generated=new Set(obj.generated||[]);delivered=new Set(obj.delivered||[]);
 if(resetSelection){selected=new Set(records.filter(r=>r.eligible).map(r=>r.row));overrides.clear();addresses={};blob=null;$('download').disabled=true}
 $('workspace').hidden=records.length===0;
 $('metrics').replaceChildren(...Object.entries(obj.summary||{}).map(([k,v])=>{const d=el('div',null,'metric');d.append(el('small',k),el('strong',v));return d}));
 const old=$('filter').value;$('filter').replaceChildren(option('','All statuses'),...[...new Set(records.map(r=>r.category))].map(c=>option(c,c)));$('filter').value=old;
 render();
}
function settings(){return {issue:$('issue').value,effective:$('effective').value,personalized:$('wording').value==='personal',resident_dates:$('residentDates').checked,phone:$('phone').value,email:$('email').value,manager_email:$('manager_email').value}}
function effective(r){return $('residentDates').checked&&r.effective?r.effective:$('effective').value}
function warnings(r){
 const w=[...(r.warnings||[])],eff=effective(r);
 if(eff&&r.effective&&eff!==r.effective)w.push('Batch date differs from approved date');
 if(eff&&r.expiration&&/^\d{4}-\d{2}-\d{2}$/.test(r.expiration)){const expected=new Date(Date.parse(r.expiration+'T00:00:00Z')+86400000).toISOString().slice(0,10);if(expected!==eff)w.push('Effective date differs from day after expiration')}
 return w;
}
function visible(){const q=$('search').value.toLowerCase().replace(/[\s-]/g,'');return records.filter(r=>(!q||(r.name+' '+r.unit).toLowerCase().replace(/[\s-]/g,'').includes(q))&&(!$('filter').value||r.category===$('filter').value)&&(!$('expiryFilter').value||(r.expiration&&r.expiration<=$('expiryFilter').value))&&(!$('lastFilter').value||!r.last||r.last<=$('lastFilter').value)&&(!$('pendingFilter').checked||['Sent, unsigned','Partially signed'].includes(r.category)))}
function locked(r){return r.duplicate||['Completed','Confirmed month-to-month','Notice to vacate','Excluded'].includes(r.category)}
function updateCount(){$('selectionCount').textContent=selected.size+' selected · '+generated.size+' generated · '+delivered.size+' delivered'}
function render(){
 const rows=visible();$('rows').replaceChildren();$('empty').hidden=rows.length!==0;
 for(const r of rows){
 const tr=el('tr'),cell=()=>{const td=el('td');tr.append(td);return td};
 let td=cell(),check=el('input');check.type='checkbox';check.checked=selected.has(r.row);check.disabled=locked(r);check.setAttribute('aria-label','Select row '+r.row);
 check.onchange=()=>{if(check.checked){if(!r.eligible){if(!confirm('Manually include row '+r.row+'? Verify the renewal is incomplete and the address is correct.')){check.checked=false;return}overrides.add(r.row)}selected.add(r.row)}else{selected.delete(r.row);overrides.delete(r.row)}updateCount()};td.append(check);
 td=cell();td.append(el('strong',r.unit||'Missing unit'),el('small','Row '+r.row+(r.source_rows.length>1?' · rows '+r.source_rows.join(', '):'')));
 td=cell();td.append(el('strong',r.name||'Missing name'));const a=el('input',null,'address');a.value=addresses[r.row]??r.address;a.placeholder='Building street Apt unit Essex, MD 21221';a.setAttribute('aria-label','Verified address row '+r.row);a.oninput=()=>{addresses[r.row]=a.value};td.append(a);
 td=cell();td.append(el('div',r.expiration||'N/A'),el('small','Effective: '+(effective(r)||'Set date')));
 td=cell();td.append(el('div',r.rent||'N/A'),el('small','12 mo: '+(r.proposed||'N/A')),el('small','MTM: '+(r.mtm||'N/A')));
 td=cell();td.append(el('div',r.selection||'No recorded selection'),el('small','Sent: '+(r.sent||r.sent_date||'Unknown')),el('small','Signing: '+(r.signing||'Unknown')));
 td=cell();td.append(el('div',r.last||'Not recorded'),el('small','Count: '+r.count));if(generated.has(r.row))td.append(el('small',delivered.has(r.row)?'✓ Delivered this session':'Generated this session'));
 td=cell();td.append(el('span',r.category,'badge '+(r.eligible?'eligible':r.category==='Manual review'?'review':'excluded')),el('small',r.reason));
 for(const w of warnings(r))td.append(el('small',w,'warning'));
 td=cell();const b=el('button','Preview');b.disabled=locked(r);b.onclick=()=>run(()=>preview([r.row]));td.append(b);
 $('rows').append(tr)}
 updateCount();
}
async function clearJob(){if(job){try{await post('reset')}catch{}job=''}records=[];selected.clear();overrides.clear();addresses={};generated.clear();delivered.clear();blob=null;dirty=false;$('download').disabled=true;$('workspace').hidden=true;$('mappingPanel').hidden=true;closePreview()}
async function upload(file){
 if(!file)return;if(!file.name.toLowerCase().endsWith('.xlsx'))throw Error('Choose an .xlsx file.');
 if(file.size>15*1024*1024)throw Error('Workbook exceeds 15 MB.');
 if(dirty&&!confirm('Discard unsaved tracking changes? Download the updated tracker first if needed.'))return;
 await clearJob();text('status','Reading workbook…');text('fileName',file.name);
 const data=await new Promise((resolve,reject)=>{const fr=new FileReader();fr.onload=()=>resolve(String(fr.result).split(',')[1]);fr.onerror=reject;fr.readAsDataURL(file)});
 const obj=await post('upload',{filename:file.name,file:data});job=obj.job;loadInfo(obj);setData(obj,true);
 if(obj.error){$('mappingPanel').open=true;text('status',obj.error,true)}else text('status','Workbook loaded. Confirm mapping and review eligible residents.');
}
$('file').onchange=e=>run(()=>upload(e.target.files[0]));const drop=$('drop');
drop.ondragover=e=>{e.preventDefault();drop.classList.add('drag')};drop.ondragleave=()=>drop.classList.remove('drag');drop.ondrop=e=>{e.preventDefault();drop.classList.remove('drag');run(()=>upload(e.dataTransfer.files[0]))};
function chosenMap(){return Object.fromEntries([...$('mapping').querySelectorAll('select')].filter(s=>s.value).map(s=>[s.dataset.key,Number(s.value)]))}
$('applyMap').onclick=()=>run(async()=>{const m=chosenMap();const obj=await post('map-columns',{sheet:$('sheet').value,header:Number($('header').value),mapping:m});if($('remember').checked){const store=await UHPreferences('reminder_mapping','uh-reminder-column-numbers',msg=>text('status',msg));await store.save(m)}loadInfo(obj);setData(obj,true);text('status','Column mapping applied. Review the updated selection.');});
$('detect').onclick=()=>run(async()=>{const obj=await post('map-columns',{sheet:$('sheet').value,detect:true});loadInfo(obj);setData(obj,true);text('status',obj.error||'Columns detected. Review the mapping.',Boolean(obj.error));});
$('remembered').onclick=async()=>{try{const store=await UHPreferences('reminder_mapping','uh-reminder-column-numbers',msg=>text('status',msg));let m=store.value||{};if(store.mode==='cloud'&&!store.value&&store.legacy&&confirm('Import remembered column mapping from this browser?')){m=store.legacy;await store.save(m)}for(const s of $('mapping').querySelectorAll('select'))s.value=m[s.dataset.key]||'';text('status','Remembered column numbers filled in. Confirm before applying.')}catch{text('status','No saved mapping available.',true)}};
for(const id of ['search','filter','expiryFilter','lastFilter','pendingFilter','effective','residentDates'])$(id).addEventListener('input',render);
$('selectAll').onclick=()=>{visible().filter(r=>r.eligible).forEach(r=>selected.add(r.row));render()};
$('deselect').onclick=()=>{selected.clear();overrides.clear();render()};
$('previewResidents').onclick=()=>{$('rows').closest('.table-wrap').scrollIntoView({block:'start',behavior:'smooth'});render();text('status',visible().length+' records in current view.')};
function data(ids){return {rows:ids,overrides:[...overrides],addresses,settings:settings(),confirm_warnings:$('confirmWarnings').checked}}
function save(file,name){const url=URL.createObjectURL(file),a=el('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)}
function closePreview(){if($('previewDialog').open)$('previewDialog').close();$('previewFrame').src='about:blank';if(previewURL)URL.revokeObjectURL(previewURL);previewURL='';previewBlob=null}
async function preview(ids){
 if(ids.length!==1)throw Error('Select exactly one resident to preview, or use the Preview button in their row.');
 const r=records.find(r=>r.row===ids[0]);if(!r.eligible&&!overrides.has(r.row))throw Error('Confirm manual inclusion for this row first.');
 text('status','Preparing notice preview…');const p=await post('preview',data(ids),true);closePreview();previewBlob=p.blob;previewURL=URL.createObjectURL(p.blob);$('previewFrame').src=previewURL;$('previewDialog').showModal();text('status','Preview ready. No delivery has been recorded.');
}
$('closePreview').onclick=closePreview;$('previewDialog').addEventListener('cancel',e=>{e.preventDefault();closePreview()});$('previewDownload').onclick=()=>{if(previewBlob)save(previewBlob,'EVMG_Lease_Renewal_Reminder_Preview.pdf')};
$('preview').onclick=()=>run(()=>preview([...selected]));
async function generate(ids){
 if(!ids.length)throw Error('Select at least one resident.');
 text('status','Generating '+ids.length+' notices…');const p=await post('generate',{...data(ids),format:$('format').value},true);
 blob=p.blob;filename=p.name;$('download').disabled=false;dirty=true;
 const obj=await post('analyze');setData(obj);save(blob,filename);text('status',ids.length+' notice(s) generated and downloaded. Delivery has not been recorded.');}
$('generateSelected').onclick=()=>run(()=>generate([...selected]));
$('generateAll').onclick=()=>run(async()=>{const ids=records.filter(r=>r.eligible).map(r=>r.row);if(!ids.length)throw Error('No automatically eligible residents.');if(confirm('Generate all '+ids.length+' eligible notices, including any hidden by filters?')){selected=new Set(ids);render();await generate(ids)}});
$('download').onclick=()=>{if(blob)save(blob,filename)};
$('mark').onclick=()=>run(async()=>{const ids=[...selected];if(!ids.length)throw Error('Select generated notices that were actually delivered.');if(!confirm('Confirm actual delivery for '+ids.length+' selected household(s)?'))return;const obj=await post('mark-delivered',{rows:ids,method:$('method').value,delivered_date:$('deliveredDate').value,followup:$('followup').value,notes:$('notes').value});setData(obj);dirty=true;text('status',obj.marked+' delivered reminder(s) recorded. Duplicate confirmations were not counted. Download the updated tracker.');});
$('tracker').onclick=()=>run(async()=>{const p=await post('export-tracker',{issue:$('issue').value},true);save(p.blob,p.name);dirty=false;text('status','Updated copy downloaded. Original workbook is unchanged.')});
$('reset').onclick=()=>run(async()=>{if(dirty&&!confirm('Discard unsaved tracker changes?'))return;await clearJob();$('file').value='';text('fileName','No workbook uploaded');$('issue').value=$('deliveredDate').value=today();$('effective').value='';$('followup').value='';$('notes').value='';$('search').value='';$('expiryFilter').value='';$('lastFilter').value='';$('pendingFilter').checked=false;$('confirmWarnings').checked=false;$('residentDates').checked=true;$('wording').value='standard';$('format').value='pdf';$('phone').value='(410) 686-5952';$('email').value='essexvillagemarlyngardens@storkpm.com';$('manager_email').value='freddy@storkpm.com';text('status','Gadget reset.');});
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});

// Explicit opt-in. Generating reminders or uploading a workbook does not archive it.
(async()=>{try{const me=await (await fetch('/api/me')).json();if(me.storage_mode!=='cloud')return;
const b=document.createElement('button');b.type='button';b.textContent='Save tracker privately';$('tracker').after(b);
b.onclick=()=>run(async()=>{if(!job)throw Error('Upload a tracker first.');if(!confirm('Retain the updated tracker with resident data in your private Toolkit file library?'))return;const p=await post('export-tracker',{issue:$('issue').value},true);await UHFiles.upload(new File([p.blob],p.name,{type:p.blob.type}));dirty=false;text('status','Updated tracker saved in Settings → Private Files.');});
}catch{}})();
