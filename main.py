from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent/".env", override=False)
from cloud_storage import cloud, mongo, initialize, health
import base64, hmac
from urllib.parse import quote
import json, threading, webbrowser, subprocess, sys, shutil, re, uuid, time, os, io, tempfile
from html import unescape
from email.parser import BytesParser
from email.policy import default
from decimal import Decimal
from urllib.parse import urlsplit
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent
FRONTEND = BASE / "frontend"
VERSION = "0.18.1-backblaze-full"
SETTINGS = BASE / "settings.json"
PORT = int(os.environ.get("PORT", "8080" if os.environ.get("RAILWAY_ENVIRONMENT") else "3000"))
JOBS = {}
JOBS_LOCK = threading.Lock()
MAX_JOBS = 100
CONVERTER_TTL=30*60
CLOUD_MAX_BYTES=100*1024*1024
SIGN_TOKENS = {}
SIGN_LOCK = threading.Lock()
SIGN_ATTEMPTS = []

def allowed_url(value):
    try:
        u = urlsplit(value)
        return u.scheme == "https" and (u.hostname or "").lower() in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"} and bool(u.path.strip("/")) and not u.username and not u.password and not u.port
    except ValueError:
        return False

def dependency_status():
    try:
        check = subprocess.run([sys.executable, "-m", "yt_dlp", "--version"], capture_output=True, text=True, timeout=8)
        ytdlp = check.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ytdlp = False
    return {"yt_dlp": ytdlp, "ffmpeg": shutil.which("ffmpeg") is not None}

def update_job(job_id, **values):
    with JOBS_LOCK:
        JOBS[job_id].update(values)
        if values.get("status") in ("complete","failed"):JOBS[job_id]["finished"]=time.monotonic()

def prune_converter_jobs():
    with JOBS_LOCK:
        for job_id,j in list(JOBS.items()):
            if j.get("finished") and time.monotonic()-j["finished"]>CONVERTER_TTL and not j.get("readers"):
                if j.get("temp_dir"):shutil.rmtree(j["temp_dir"],ignore_errors=True)
                JOBS.pop(job_id,None)

def converter_reaper():
    while True:
        time.sleep(60)
        prune_converter_jobs()
        from lease_renewal_reminders import routes
        with routes.LOCK:routes.prune()
        with SIGN_LOCK:
            for k,v in list(SIGN_TOKENS.items()):
                if v[0]<=time.monotonic():SIGN_TOKENS.pop(k,None)


def run_conversion(job_id, url, fmt, quality, folder):
    out = str(folder / "%(title).180B [%(id)s].%(ext)s")
    cmd = [sys.executable, "-m", "yt_dlp", "--no-playlist", "--newline", "--no-overwrites", "--restrict-filenames", "--windows-filenames", "--max-filesize", "100M" if cloud() else "2G", "--print", "after_move:FILE:%(filepath)s", "-o", out]
    if fmt == "mp3":
        cmd += ["-x", "--audio-format", "mp3", "--audio-quality", "0"]
    else:
        height = {"best": "1080", "720": "720", "480": "480"}[quality]
        cmd += ["-f", f"bv*[height<={height}]+ba/b[height<={height}]/best", "--merge-output-format", "mp4", "--recode-video", "mp4"]
    cmd += ["--", url]
    proc=None; timer=None
    try:
        update_job(job_id, status="running", message="Downloading…")
        last = []
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if cloud():
            timer=threading.Timer(900,lambda:proc.kill() if proc.poll() is None else None);timer.daemon=True;timer.start()
        for raw in proc.stdout:
            line = raw.strip()
            if not line: continue
            if line.startswith("FILE:"):
                update_job(job_id, file=Path(line[5:]).name)
            m = re.search(r"\[download\]\s+([\d.]+)%", line)
            if m: update_job(job_id, progress=min(99, float(m.group(1))), message="Downloading…")
            elif "[ExtractAudio]" in line: update_job(job_id, message="Converting to MP3…")
            elif "[VideoConvertor]" in line or "[Merger]" in line: update_job(job_id, message="Processing MP4…")
            last.append(line[:300]); last = last[-8:]
        code = proc.wait()
        if code == 0:
            if cloud():
                with JOBS_LOCK:name=JOBS[job_id]["file"]
                f=folder/name
                if not name or not f.is_file() or f.stat().st_size>CLOUD_MAX_BYTES:
                    update_job(job_id,status="failed",message="Output missing or exceeds the 100 MB cloud limit.")
                else:update_job(job_id,status="complete",progress=100,message="Ready to download (30 minutes).")
            else:update_job(job_id,status="complete",progress=100,message="Saved to "+str(folder))
        else:update_job(job_id,status="failed",message="Conversion failed. The media service may restrict hosted downloads." if cloud() else "Conversion failed. "+" ".join(last)[-700:])
    except Exception:
        update_job(job_id,status="failed",message="Could not run converter.")
    finally:
        if timer:timer.cancel()
        if proc and proc.poll() is None:proc.kill()
        if cloud():
            with JOBS_LOCK:failed=JOBS.get(job_id,{}).get("status")=="failed"
            if failed:shutil.rmtree(folder,ignore_errors=True)

# Keep the API inventory aligned with the dashboard card order. The legacy C&H
# source is deliberately archived outside the served frontend.
GADGETS = [
    {"id":"rent-roll-auditor","name":"Rent Roll Auditor","path":"/gadgets/rent-roll-auditor.html","status":"ready"},
    {"id":"ten-day-notices","name":"10-Day Notices","path":"/gadgets/ten-day-notices.html","status":"ready"},
    {"id":"payment-plan","name":"Payment Plan","path":"/gadgets/payment-plan.html","status":"ready"},
    {"id":"move-calculator","name":"Move-In & Move-Out Calculator","path":"/gadgets/move-calculator.html","status":"ready"},
    {"id":"lease-renewals","name":"Lease Renewal Notices","path":"/gadgets/lease-renewals.html","status":"ready"},
    {"id":"vendor-invoice","name":"Vendor Invoice Generator","path":"/gadgets/vendor-invoice.html","status":"ready"},
    {"id":"qr-code","name":"QR Code & URL Shortener","path":"/gadgets/qr-code.html","status":"ready"},
    {"id":"welcome-letter","name":"Welcome Letter Generator","path":"/gadgets/welcome-letter.html","status":"ready"},
    {"id":"resident-ledger-lookup","name":"Resident Ledger Lookup","path":"/gadgets/resident-ledger/index.html","status":"ready"},
    {"id":"serv-generator","name":"SERV Generator","path":"/gadgets/serv-generator/index.html","status":"ready"},
    {"id":"lease-renewal-reminders","name":"Lease Renewal Reminders","path":"/gadgets/lease-renewal-reminders/index.html","status":"ready"},
    {"id":"video-converter","name":"MP3 / MP4 Converter","path":"/converter.html","status":"ready"},
    {"id":"connection-test","name":"Connection Test","path":None,"status":"ready"},
]

def verify_dashboard():
    """Fail startup if the deployment is incomplete or contains the wrong root page."""
    markup=(FRONTEND/"index.html").read_text(encoding="utf-8")
    names=[unescape(x) for x in re.findall(r'<span class="gadget-name">(.*?)</span>',markup)]
    if names != [g["name"] for g in GADGETS] or "UtilityHub — Dashboard" not in markup:
        raise RuntimeError("Wrong or incomplete Toolkit dashboard. Deploy the complete application folder.")
    for gadget in GADGETS:
        path=gadget["path"]
        if not path: continue
        target=FRONTEND/path.lstrip("/")
        if target.is_dir():target=target/"index.html"
        if not target.is_file() or f'href="{path}"' not in markup:
            raise RuntimeError("Missing Toolkit gadget: "+gadget["name"])

def read_settings():
    defaults = {"display_name": "UtilityHub", "download_folder": "" if cloud() else str(Path.home() / "Downloads")}
    if cloud():
        row=mongo().settings.find_one({"_id":"application"}) or {}
        return {**defaults, "display_name":row.get("display_name",defaults["display_name"]),"storage_mode":"cloud"}
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
        return {**defaults, **{k: v for k, v in data.items() if k in defaults and isinstance(v, str)}, "storage_mode":"local"}
    except (OSError, ValueError):
        return {**defaults,"storage_mode":"local"}

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(FRONTEND), **kwargs)

    def parse_request(self):
        if not super().parse_request():
            return False
        if self.command not in ("GET", "HEAD", "OPTIONS"):
            origin = self.headers.get("Origin")
            if self.headers.get("Sec-Fetch-Site") == "cross-site" or (origin and urlsplit(origin).netloc.lower() != self.headers.get("Host", "").lower()):
                self.send_error(403, "Cross-origin requests are not allowed.")
                return False
        from access import gate
        return gate(self)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def respond(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def list_directory(self,path):
        self.send_error(403,"Directory listings disabled.")
        return None

    def log_message(self, format, *args):
        pass  # Do not log resident searches or credentials.

    def do_GET(self):
        route = urlparse(self.path).path
        if route.startswith("/api/private-files/"):
            from private_files import handle
            return handle(self,self.command)
        if route.startswith("/api/preferences/"):
            from preferences import get,save
            key=route.rsplit("/",1)[-1]
            try:
                if self.command=="GET":return self.respond(200,get(self.role,key))
                from access import read
                data=read(self,150000);result=save(self.role,key,data.get("value"),data.get("revision"))
                return self.respond(200,result) if result is not None else self.respond(409,{"error":"Changed on another device. Reload before saving."})
            except (ValueError,TypeError,KeyError):return self.respond(400,{"error":"Invalid preference."})
            except Exception:return self.respond(503,{"error":"Preference storage unavailable."})
        if route.startswith("/api/lease-renewal-reminders/"):
            from lease_renewal_reminders.routes import handle
            return handle(self,self.command)
        if route.startswith("/api/serv/"):
            from serv_generator.service import handle
            return handle(self,self.command)
        if route.startswith("/api/ch-invoices/"):
            return self.respond(404,{"error":"Legacy gadget retired."})
        if route.startswith("/api/ledgers/"):
            from resident_ledger_lookup.service import handle
            return handle(self,self.command)
        if route == "/api/move/rate":
            try:
                from move_rates import rate
                from urllib.parse import parse_qs
                return self.respond(200, rate(int(parse_qs(urlparse(self.path).query)["year"][0])))
            except Exception:
                return self.respond(503, {"error":"Treasury rate unavailable; verify with Maryland DHCD."})
        if route == "/api/health":
            # Public liveness only; no credential or private-storage details.
            return self.respond(200, {"ok": True, "app":"UtilityHub","version":VERSION,"gadget_count":len(GADGETS)})
        if route == "/api/storage/status":
            value=health()
            return self.respond(200 if "unavailable" not in value.values() else 503,value)
        if route == "/api/gadgets":
            return self.respond(200, {"gadgets": GADGETS})
        if route == "/api/settings":
            try:return self.respond(200, read_settings())
            except Exception:return self.respond(503,{"error":"Settings storage unavailable."})
        if route == "/api/converter/dependencies":
            return self.respond(200, dependency_status())
        if route.startswith("/api/converter/jobs/"):
            prune_converter_jobs()
            parts=route.split("/")
            jid=parts[4] if len(parts)>=5 else ""
            downloading=len(parts)==6 and parts[5]=="download"
            with JOBS_LOCK:
                job=JOBS.get(jid)
                if not job or job["owner"]!=self.session_token:return self.respond(404,{"error":"Job not found"})
                if not downloading:return self.respond(200,{k:v for k,v in job.items() if k not in ("owner","temp_dir","finished","readers")})
                if not cloud() or job["status"]!="complete":return self.respond(404,{"error":"File unavailable."})
                path=Path(job["temp_dir"])/job["file"]
                if not path.is_file():return self.respond(404,{"error":"File expired."})
                job["readers"]=job.get("readers",0)+1
            try:
                with path.open("rb") as f:
                    self.send_response(200);self.send_header("Content-Type","application/octet-stream")
                    self.send_header("Content-Length",str(path.stat().st_size))
                    self.send_header("Content-Disposition","attachment; filename*=UTF-8''"+quote(path.name,safe=""))
                    self.end_headers();shutil.copyfileobj(f,self.wfile,1024*1024)
            except (BrokenPipeError,ConnectionResetError):pass
            finally:
                with JOBS_LOCK:
                    if jid in JOBS:JOBS[jid]["readers"]-=1
            return
        if route.startswith("/api/"):
            return self.respond(404, {"error": "Unknown API endpoint"})
        return super().do_GET()

    def do_POST(self):
        route = urlparse(self.path).path
        if route.startswith("/api/private-files/"):
            from private_files import handle
            return handle(self,self.command)
        if route.startswith("/api/preferences/"):
            from preferences import get,save
            key=route.rsplit("/",1)[-1]
            try:
                if self.command=="GET":return self.respond(200,get(self.role,key))
                from access import read
                data=read(self,150000);result=save(self.role,key,data.get("value"),data.get("revision"))
                return self.respond(200,result) if result is not None else self.respond(409,{"error":"Changed on another device. Reload before saving."})
            except (ValueError,TypeError,KeyError):return self.respond(400,{"error":"Invalid preference."})
            except Exception:return self.respond(503,{"error":"Preference storage unavailable."})
        if route.startswith("/api/lease-renewal-reminders/"):
            from lease_renewal_reminders.routes import handle
            return handle(self,self.command)
        if route.startswith("/api/serv/"):
            from serv_generator.service import handle
            return handle(self,self.command)
        if route.startswith("/api/ch-invoices/"):
            return self.respond(404,{"error":"Legacy gadget retired."})
        if route.startswith("/api/ledgers/"):
            from resident_ledger_lookup.service import handle
            return handle(self,self.command)
        if route == "/api/welcome-letter/generate":
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=16000: return self.respond(400,{'error':'Invalid request size.'})
                from welcome_letter.generator import generate
                content, filename=generate(json.loads(self.rfile.read(length)))
                self.send_response(200)
                self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.wordprocessingml.document')
                self.send_header('Content-Disposition',f'attachment; filename="{filename}"')
                self.send_header('Content-Length',str(len(content)))
                self.end_headers(); self.wfile.write(content)
            except (ValueError, TypeError, AttributeError) as exc: return self.respond(400,{'error':str(exc)[:300]})
            except Exception: return self.respond(500,{'error':'Unable to generate welcome letter.'})
            return
        if route == "/api/notices/authorize":
            from access import authorize_signature
            return authorize_signature(self)
        if route == "/api/links/shorten":
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 24000:
                    return self.respond(413, {'error':'Invalid request size.'})
                if not self.headers.get('Content-Type','').startswith('application/json'):
                    return self.respond(400, {'error':'JSON required.'})
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict): raise ValueError('Invalid request.')
                from link_shortener import shorten
                return self.respond(200, shorten(data.get('url',''), data.get('alias','')))
            except ValueError as exc:
                return self.respond(400, {'error':str(exc)})
            except Exception:
                return self.respond(503, {'error':'Shortening service unavailable. Try again later.'})
        if route == "/api/notices/generate":
            try:
                if int(self.headers.get('Content-Length','0')) > 18_000_000:
                    return self.respond(413, {'error':'Upload too large (18 MB limit).'})
                if not self.headers.get('Content-Type','').startswith('multipart/form-data'):
                    return self.respond(400, {'error':'Upload an Excel workbook.'})
                length=int(self.headers.get('Content-Length','0'))
                if length<=0 or length>18_000_000:return self.respond(413,{'error':'Invalid upload size.'})
                raw=self.rfile.read(length)
                message=BytesParser(policy=default).parsebytes(b'Content-Type: '+self.headers['Content-Type'].encode()+b'\r\nMIME-Version: 1.0\r\n\r\n'+raw)
                fields={}
                for part in message.iter_parts():
                    key=part.get_param('name',header='content-disposition')
                    if key:fields[key]=part.get_payload(decode=True) if key=='file' else part.get_content().strip()
                data=fields.get('file',b'')
                if not data or len(data)>18_000_000:return self.respond(400,{'error':'Select a valid .xlsx report (18 MB max).'})
                if fields.get('sign_notice','no') == 'yes':
                    token = self.headers.get('X-Signature-Authorization','')
                    with SIGN_LOCK:
                        expiry, owner, signature = SIGN_TOKENS.pop(token, (0, None, None))
                    if expiry <= time.monotonic() or owner != self.session_token:
                        return self.respond(403, {'error':'Admin authorization required. Toggle signature on and log in again.'})
                from notice_generator import generate
                rate=Decimal(fields.get('late_rate','5'))
                if not (Decimal('0')<=rate<=Decimal('10')):raise ValueError('Late fee rate must be between 0 and 10%.')
                zip_bytes,summary=generate(data,fields.get('report_month',''),fields.get('notice_date',''),rate,fields.get('fee_included','no')=='yes',fields.get('service','pending'),fields.get('sign_notice','no')=='yes', signature if fields.get('sign_notice','no')=='yes' else None)
                self.send_response(200)
                self.send_header('Content-Type','application/zip')
                self.send_header('Content-Disposition','attachment; filename="10-Day_Notices_Batch.zip"')
                self.send_header('X-Notices-Generated',str(summary['qualified_and_generated']))
                self.send_header('Content-Length',str(len(zip_bytes)))
                self.end_headers();self.wfile.write(zip_bytes)
            except Exception as exc:
                return self.respond(400,{'error':str(exc)[:500]})
            return

        if route == "/api/renewals/single":
            try:
                from access import read
                from renewal_generator import generate_single
                fields = read(self, 8192)
                data, filename = generate_single(str(fields.get('unit','')), str(fields.get('name','')), str(fields.get('rent','')), str(fields.get('effective_date','')))
                self.send_response(200)
                self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.wordprocessingml.document')
                self.send_header('Content-Disposition',f'attachment; filename="{filename}"')
                self.send_header('Content-Length',str(len(data)))
                self.end_headers(); self.wfile.write(data)
            except Exception as exc:
                return self.respond(400, {'error':str(exc)[:500]})
            return

        if route in ("/api/renewals/generate", "/api/renewals/combined"):
            try:
                if int(self.headers.get('Content-Length','0')) > 18_000_000:
                    return self.respond(413, {'error':'Upload too large (18 MB limit).'})
                if not self.headers.get('Content-Type','').startswith('multipart/form-data'):
                    return self.respond(400, {'error':'Upload an Excel workbook.'})
                length=int(self.headers.get('Content-Length','0'))
                if length<=0 or length>18_000_000:return self.respond(413,{'error':'Invalid upload size.'})
                raw=self.rfile.read(length)
                message=BytesParser(policy=default).parsebytes(b'Content-Type: '+self.headers['Content-Type'].encode()+b'\r\nMIME-Version: 1.0\r\n\r\n'+raw)
                fields={}
                for part in message.iter_parts():
                    key=part.get_param('name',header='content-disposition')
                    if key:fields[key]=part.get_payload(decode=True) if key=='file' else part.get_content().strip()
                data=fields.get('file',b'')
                if not data or len(data)>18_000_000:return self.respond(400,{'error':'Select a valid .xlsx report (18 MB max).'})
                from renewal_generator import generate, generate_combined
                combined = route.endswith("/combined")
                zip_bytes,count,skipped=(generate_combined if combined else generate)(data,fields.get('effective_date',''))
                self.send_response(200)
                self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.wordprocessingml.document' if combined else 'application/zip')
                self.send_header('Content-Disposition','attachment; filename="Lease_Renewal_Notices.'+('docx' if combined else 'zip')+'"')
                self.send_header('X-Notices-Generated',str(count))
                self.send_header('X-Renewal-Skipped',str(skipped))
                self.send_header('Content-Length',str(len(zip_bytes)))
                self.end_headers();self.wfile.write(zip_bytes)
            except Exception as exc:
                return self.respond(400,{'error':str(exc)[:500]})
            return

        if route not in ("/api/settings", "/api/gadgets/connection-test", "/api/converter/start"):
            return self.respond(404, {"error": "Unknown API endpoint"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 <= size <= 8192:
                return self.respond(413, {"error": "Request too large"})
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Expected an object")
        except (ValueError, UnicodeDecodeError):
            return self.respond(400, {"error": "Invalid JSON"})
        if route.endswith("connection-test"):
            status=health();ok="unavailable" not in status.values()
            return self.respond(200 if ok else 503, {"ok":ok, "message":"Dashboard and storage connected." if ok else "Cloud storage unavailable.", "error":"Cloud storage unavailable." if not ok else "", "storage":status})
        if route == "/api/converter/start":
            url, fmt, quality = data.get("url"), data.get("format"), data.get("quality", "best")
            if not isinstance(url, str) or len(url) > 2048 or not allowed_url(url):
                return self.respond(400, {"error": "Enter a valid HTTPS YouTube video URL."})
            if fmt not in ("mp3", "mp4") or quality not in ("best", "720", "480"):
                return self.respond(400, {"error": "Invalid format or quality."})
            deps = dependency_status()
            if not deps["yt_dlp"] or not deps["ffmpeg"]:
                return self.respond(409, {"error": "Missing dependencies: " + ", ".join(k for k,v in deps.items() if not v) + ". See setup instructions."})
            prune_converter_jobs()
            folder = Path(tempfile.gettempdir()) if cloud() else Path(read_settings()["download_folder"]).expanduser()
            try:
                folder.mkdir(parents=True, exist_ok=True)
                if not folder.is_dir(): raise OSError("Not a folder")
            except OSError as exc:
                return self.respond(400, {"error": "Cannot use download folder: " + str(exc)})
            with JOBS_LOCK:
                if sum(j["status"] in ("queued", "running") for j in JOBS.values()) >= (1 if cloud() else 2):
                    return self.respond(429, {"error": "Converter busy. Please wait."})
                if len(JOBS) >= MAX_JOBS:
                    for key in list(JOBS):
                        if JOBS[key]["status"] not in ("queued", "running") and not JOBS[key].get("readers"):
                            if JOBS[key].get("temp_dir"):shutil.rmtree(JOBS[key]["temp_dir"],ignore_errors=True)
                            del JOBS[key]
                            break
                    if len(JOBS)>=MAX_JOBS:return self.respond(429,{"error":"Job capacity reached."})
                job_id = uuid.uuid4().hex
                if cloud():folder=Path(tempfile.mkdtemp(prefix="utilityhub-convert-"))
                JOBS[job_id] = {"id": job_id, "status": "queued", "progress": 0, "message": "Queued", "file": "", "owner":self.session_token,"temp_dir":str(folder) if cloud() else None,"downloadable":cloud()}
            threading.Thread(target=run_conversion, args=(job_id,url,fmt,quality,folder), daemon=True).start()
            return self.respond(202, {"id": job_id})
        allowed = ("display_name", "download_folder")
        if any(k not in allowed or not isinstance(v, str) or len(v) > 500 for k, v in data.items()):
            return self.respond(400, {"error": "Invalid settings"})
        try:
            if cloud():
                # Browser download location is managed by the browser, not the hosted server.
                if "display_name" in data:mongo().settings.update_one({"_id":"application"},{"$set":{"display_name":data["display_name"]}},upsert=True)
            else:
                settings = {**read_settings(), **data}; settings.pop("storage_mode",None)
                fd,tmp=tempfile.mkstemp(dir=SETTINGS.parent)
                try:
                    with os.fdopen(fd,"w",encoding="utf-8") as f:json.dump(settings,f,indent=2)
                    os.replace(tmp,SETTINGS)
                finally:
                    if os.path.exists(tmp):os.unlink(tmp)
            return self.respond(200, {"ok": True, "settings":read_settings()})
        except Exception:return self.respond(503,{"error":"Settings could not be saved."})

if __name__ == "__main__":
    try:
        verify_dashboard()
    except (OSError,RuntimeError) as exc:
        print(f"Toolkit dashboard validation failed: {exc}",flush=True)
        raise SystemExit(1)
    try:
        initialize()
    except Exception:
        print("Cloud initialization failed. Verify Toolkit environment, database credentials/IP access and private bucket settings. No local fallback.",flush=True)
        raise SystemExit(1)
    try:
        server = ThreadingHTTPServer(("0.0.0.0" if os.environ.get("PORT") or os.environ.get("RAILWAY_ENVIRONMENT") else "127.0.0.1", PORT), Handler)
    except OSError as exc:
        print(f"Unable to start UtilityHub on port {PORT}: {exc}", flush=True)
        raise SystemExit(1)
    threading.Thread(target=converter_reaper,daemon=True).start()
    print(f"UtilityHub {VERSION} running at http://localhost:{PORT} — {len(GADGETS)} gadgets loaded", flush=True)
    if not os.environ.get("RAILWAY_ENVIRONMENT") and not os.environ.get("PORT"):
        threading.Timer(1, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
