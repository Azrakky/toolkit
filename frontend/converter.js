const $ = id => document.getElementById(id);
async function api(path, options={}) {const response=await fetch(path,{...options,headers:{'Content-Type':'application/json',...(options.headers||{})}});const data=await response.json();if(!response.ok)throw new Error(data.error||'Request failed');return data;}
async function checkDependencies() {
  try {
    const deps=await api('/api/converter/dependencies');
    $('dependency-result').textContent=`yt-dlp: ${deps.yt_dlp?'Ready':'Not installed'} | FFmpeg: ${deps.ffmpeg?'Ready':'Not installed'}`;
    if(!deps.yt_dlp||!deps.ffmpeg) $('dependency-result').textContent+=' — See README.txt for setup instructions.';
  } catch(e) { $('dependency-result').textContent='Dependency check failed: '+e.message; }
}
$('video-format').addEventListener('change', e => {
  $('video-quality').disabled=e.target.value==='mp3';
});
$('video-quality').disabled=$('video-format').value==='mp3';
let polling=null;
$('converter-form').addEventListener('submit', async e => {
  e.preventDefault();
  const result=$('conversion-result'),button=$('convert-button'),progress=$('conversion-progress');
  if(polling) { clearInterval(polling);polling=null; }
  button.disabled=true;$('conversion-download').hidden=true;
  progress.style.width='0%';
  result.textContent='Starting…';
  try {
    const job=await api('/api/converter/start',{method:'POST',body:JSON.stringify({
      url:$('video-url').value.trim(),format:$('video-format').value,quality:$('video-quality').value
    })});
    async function refresh(){
      try{
        const state=await api('/api/converter/jobs/'+job.id);
        progress.style.width=state.progress+'%';
        result.textContent=state.message+(state.file?' | File: '+state.file:'');
        if(state.status==='complete'&&state.downloadable){$('conversion-download').href='/api/converter/jobs/'+job.id+'/download';$('conversion-download').hidden=false;}
        if(state.status==='complete'||state.status==='failed'){
          clearInterval(polling);polling=null;button.disabled=false;
        }
      }catch(err){
        clearInterval(polling);polling=null;button.disabled=false;
        result.textContent='Could not check progress: '+err.message;
      }
    }
    await refresh();
    if(button.disabled) polling=setInterval(refresh,1000);
  }catch(err){result.textContent=err.message;button.disabled=false;}
});

checkDependencies();
