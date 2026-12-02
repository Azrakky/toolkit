'use strict';
function invoiceNumber(vendor, amount, service) {
  const prefix=vendor.normalize('NFKD').replace(/[^a-zA-Z]/g,'').slice(0,3).toUpperCase();
  const match=String(amount).match(/^(\d+)(?:\.(\d{1,2}))?$/);
  if (!prefix || !match || !/^\d{4}-\d{2}-\d{2}$/.test(service)) return '';
  const dollars=BigInt(match[1]).toString(), cents=(match[2]||'').padEnd(2,'0');
  if (dollars==='0' && cents==='00') return '';
  const [y,m,d]=service.split('-');
  return prefix+dollars+(cents==='00'?'':'-'+cents)+'-'+m+d+y;
}
if(typeof module!=='undefined') module.exports={invoiceNumber};
if(typeof document!=='undefined') {
 const $=id=>document.getElementById(id), f=$('form');
 const money=new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'});
 const date=v=>v?new Date(v+'T12:00:00').toLocaleDateString('en-US',{year:'numeric',month:'long',day:'numeric'}):'—';
 function update(){
  const v=$('vendor').value.trim(), a=$('amount').value, s=$('service').value, d=$('due').value;
  const n=invoiceNumber(v,a,s); $('pv').textContent=v||'—'; $('pn').textContent=n||'—'; $('ps').textContent=date(s); $('pd').textContent=date(d); $('px').textContent=$('description').value.trim()||'Vendor services'; $('pa').textContent=$('pt').textContent=a&&Number.isFinite(Number(a))?money.format(Number(a)):'—'; return n;
 }
 f.addEventListener('input',()=>{$('status').textContent='';update()});
 f.addEventListener('reset',()=>setTimeout(()=>{$('status').textContent='';update()},0));
 f.addEventListener('submit',e=>{e.preventDefault();const n=update();if(!n){$('status').textContent='Enter a company name containing letters and a valid payment amount.';return}if($('due').value<$('service').value){$('status').textContent='Payment due date cannot precede the service date.';return}document.title=n;window.print();});
 update();
}
