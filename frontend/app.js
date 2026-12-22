const $ = id => document.getElementById(id);
const nav = document.querySelectorAll('[data-page]');
nav.forEach(button => button.addEventListener('click', () => {
  nav.forEach(b => b.classList.toggle('active', b === button));
  document.querySelectorAll('.page').forEach(page => page.classList.toggle('hidden', page.id !== button.dataset.page));
}));
async function api(path, options={}) {
  const response = await fetch(path, {...options, headers: {'Content-Type':'application/json', ...(options.headers||{})}});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Request failed');
  return data;
}
$('run-connection-test').addEventListener('click', async () => {
  $('gadget-result').textContent='Checking connection…';
  try {
    const result = await api('/api/gadgets/connection-test',{method:'POST',body:'{}'});
    $('gadget-result').textContent=result.message || 'Connection successful.';
  } catch(e) { $('gadget-result').textContent='Connection failed: '+e.message; }
});
async function initialize(){
  try {
    await api('/api/health');
    $('gadget-result').textContent='';
  } catch(e) {
    $('gadget-result').textContent='Backend disconnected: '+e.message;
  }
  try {
    const settings=await api('/api/settings');
    $('display-name').value=settings.display_name||'UtilityHub';
    $('download-folder').value=settings.download_folder||'';if(settings.storage_mode==='cloud'){$('download-folder-label').hidden=true;$('download-folder').required=false;$('cloud-download-help').hidden=false;}
  } catch(e) {
    $('settings-result').textContent='Could not load settings: '+e.message;
  }
}
$('settings-form').addEventListener('submit', async e => {
  e.preventDefault();
  try {
    await api('/api/settings',{method:'POST',body:JSON.stringify({
      display_name:$('display-name').value,
      download_folder:$('download-folder').value
    })});
    $('settings-result').textContent='Settings saved successfully.';
  } catch(err) { $('settings-result').textContent='Save failed: '+err.message; }
});
initialize();
if(location.hash==='#settings'){document.querySelector('[data-page="settings"]').click();}
