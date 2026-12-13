from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import base64, hmac
import json, threading, webbrowser, subprocess, sys, shutil, re, uuid, time, os, io
from email.parser import BytesParser
from email.policy import default
from decimal import Decimal
from urllib.parse import urlsplit
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent
FRONTEND = BASE / "frontend"
SETTINGS = BASE / "settings.json"
PORT = int(os.environ.get("PORT", "8080" if os.environ.get("RAILWAY_ENVIRONMENT") else "3000"))
JOBS = {}
JOBS_LOCK = threading.Lock()
MAX_JOBS = 100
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

def run_conversion(job_id, url, fmt, quality, folder):
    out = str(folder / "%(title).180B [%(id)s].%(ext)s")
    cmd = [sys.executable, "-m", "yt_dlp", "--no-playlist", "--newline", "--no-overwrites", "--restrict-filenames", "--windows-filenames", "--max-filesize", "2G", "--print", "after_move:FILE:%(filepath)s", "-o", out]
    if fmt == "mp3":
        cmd += ["-x", "--audio-format", "mp3", "--audio-quality", "0"]
    else:
        height = {"best": "1080", "720": "720", "480": "480"}[quality]
        cmd += ["-f", f"bv*[height<={height}]+ba/b[height<={height}]/best", "--merge-output-format", "mp4", "--recode-video", "mp4"]
    cmd += ["--", url]
    try:
        update_job(job_id, status="running", message="Downloading…")
        last = []
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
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
        if code == 0: update_job(job_id, status="complete", progress=100, message="Saved to " + str(folder))
        else: update_job(job_id, status="failed", message="Conversion failed. " + " ".join(last)[-700:])
    except Exception as exc:
        update_job(job_id, status="failed", message=f"Could not run converter: {exc}")

GADGETS = [
    {"id":"move-calculator","name":"Move-In & Move-Out Calculator","status":"ready"},
    {"id": "qr-code", "name": "QR Code & URL Shortener", "description": "Generate QR codes and short links.", "status": "ready"},
    {"id": "vendor-invoice", "name": "Vendor Invoice Generator", "description": "Create printable vendor invoices.", "status": "ready"},
    {"id": "connection-test", "name": "Backend Connection Test", "description": "Verify that the dashboard can communicate with Python.", "status": "ready"},
    {"id": "video-converter", "name": "Video Converter", "description": "Download and convert authorized YouTube videos to MP3 / MP4.", "status": "ready"},
    {"id": "pdf-toolkit", "name": "PDF Toolkit", "description": "PDF utilities (planned).", "status": "planned"},
]

def read_settings():
    defaults = {"display_name": "UtilityHub", "download_folder": str(Path.home() / "Downloads")}
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
        return {**defaults, **{k: v for k, v in data.items() if k in defaults and isinstance(v, str)}}
    except (OSError, ValueError):
        return defaults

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
        return True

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

    def log_message(self, format, *args):
        if not urlparse(getattr(self,"path","")).path.startswith("/api/ledgers"):
            super().log_message(format,*args)

    def do_GET(self):
        route = urlparse(self.path).path
        if route.startswith("/api/ch-invoices/"):
            from ch_invoice.service import handle
            return handle(self,self.command)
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
            return self.respond(200, {"ok": True, "app": "UtilityHub", "version": "0.12-ch-invoices", "backend": "Python standard library", "signing_config": {"username_set": bool(os.environ.get("UTILITYHUB_USERNAME", "").strip()), "password_valid_length": len(os.environ.get("UTILITYHUB_PASSWORD", "")) >= 16, "signature_set": bool(os.environ.get("NOTICE_SIGNATURE_BASE64", "").strip())}})
        if route == "/api/gadgets":
            return self.respond(200, {"gadgets": GADGETS})
        if route == "/api/settings":
            return self.respond(200, read_settings())
        if route == "/api/converter/dependencies":
            return self.respond(200, dependency_status())
        if route.startswith("/api/converter/jobs/"):
            job_id = route.rsplit("/", 1)[-1]
            with JOBS_LOCK:
                job = JOBS.get(job_id)
                return self.respond(200, dict(job)) if job else self.respond(404, {"error": "Job not found"})
        if route.startswith("/api/"):
            return self.respond(404, {"error": "Unknown API endpoint"})
        return super().do_GET()

    def do_POST(self):
        route = urlparse(self.path).path
        if route.startswith("/api/ch-invoices/"):
            from ch_invoice.service import handle
            return handle(self,self.command)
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
            user = os.environ.get("UTILITYHUB_USERNAME", "")
            password = os.environ.get("UTILITYHUB_PASSWORD", "")
            if not user.strip():
                return self.respond(503, {"error":"Railway configuration: UTILITYHUB_USERNAME is missing or empty in the running service."})
            if not password:
                return self.respond(503, {"error":"Railway configuration: UTILITYHUB_PASSWORD is missing or empty in the running service."})
            if len(password) < 16:
                return self.respond(503, {"error":"Railway configuration: UTILITYHUB_PASSWORD must contain at least 16 characters. Update the service variable and deploy."})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 4096 or not self.headers.get("Content-Type", "").startswith("application/json"):
                    return self.respond(400, {"error":"Invalid authorization request."})
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict): raise ValueError()
                u, pw = data.get("username"), data.get("password")
                if not isinstance(u, str) or not isinstance(pw, str): raise ValueError()
            except Exception:
                return self.respond(400, {"error":"Invalid authorization request."})
            with SIGN_LOCK:
                now = time.monotonic()
                SIGN_ATTEMPTS[:] = [t for t in SIGN_ATTEMPTS if now-t < 60]
                for key in list(SIGN_TOKENS):
                    if SIGN_TOKENS[key] <= now: del SIGN_TOKENS[key]
                if len(SIGN_ATTEMPTS) >= 10:
                    return self.respond(429, {"error":"Too many login attempts. Wait one minute."})
                SIGN_ATTEMPTS.append(now)
                valid = hmac.compare_digest(u.encode(), user.encode()) & hmac.compare_digest(pw.encode(), password.encode())
                if not valid:
                    return self.respond(403, {"error":"Incorrect admin credentials."})
                import secrets
                token = secrets.token_urlsafe(32)
                SIGN_TOKENS[token] = now + 600
            return self.respond(200, {"token":token})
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
                        expiry = SIGN_TOKENS.pop(token, 0)
                    if expiry <= time.monotonic():
                        return self.respond(403, {'error':'Admin authorization required. Toggle signature on and log in again.'})
                from notice_generator import generate
                rate=Decimal(fields.get('late_rate','5'))
                if not (Decimal('0')<=rate<=Decimal('10')):raise ValueError('Late fee rate must be between 0 and 10%.')
                zip_bytes,summary=generate(data,fields.get('report_month',''),fields.get('notice_date',''),rate,fields.get('fee_included','no')=='yes',fields.get('service','pending'),fields.get('sign_notice','no')=='yes')
                self.send_response(200)
                self.send_header('Content-Type','application/zip')
                self.send_header('Content-Disposition','attachment; filename="10-Day_Notices_Batch.zip"')
                self.send_header('X-Notices-Generated',str(summary['qualified_and_generated']))
                self.send_header('Content-Length',str(len(zip_bytes)))
                self.end_headers();self.wfile.write(zip_bytes)
            except Exception as exc:
                return self.respond(400,{'error':str(exc)[:500]})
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
            return self.respond(200, {"ok": True, "message": "Dashboard → Python backend → Dashboard: successful!"})
        if route == "/api/converter/start":
            url, fmt, quality = data.get("url"), data.get("format"), data.get("quality", "best")
            if not isinstance(url, str) or len(url) > 2048 or not allowed_url(url):
                return self.respond(400, {"error": "Enter a valid HTTPS YouTube video URL."})
            if fmt not in ("mp3", "mp4") or quality not in ("best", "720", "480"):
                return self.respond(400, {"error": "Invalid format or quality."})
            deps = dependency_status()
            if not deps["yt_dlp"] or not deps["ffmpeg"]:
                return self.respond(409, {"error": "Missing dependencies: " + ", ".join(k for k,v in deps.items() if not v) + ". See setup instructions."})
            folder = Path(read_settings()["download_folder"]).expanduser()
            try:
                folder.mkdir(parents=True, exist_ok=True)
                if not folder.is_dir(): raise OSError("Not a folder")
            except OSError as exc:
                return self.respond(400, {"error": "Cannot use download folder: " + str(exc)})
            with JOBS_LOCK:
                if sum(j["status"] in ("queued", "running") for j in JOBS.values()) >= 2:
                    return self.respond(429, {"error": "Two conversions are already running. Please wait."})
                if len(JOBS) >= MAX_JOBS:
                    for key in list(JOBS):
                        if JOBS[key]["status"] not in ("queued", "running"):
                            del JOBS[key]
                            break
                job_id = uuid.uuid4().hex
                JOBS[job_id] = {"id": job_id, "status": "queued", "progress": 0, "message": "Queued", "file": ""}
            threading.Thread(target=run_conversion, args=(job_id,url,fmt,quality,folder), daemon=True).start()
            return self.respond(202, {"id": job_id})
        allowed = ("display_name", "download_folder")
        if any(k not in allowed or not isinstance(v, str) or len(v) > 500 for k, v in data.items()):
            return self.respond(400, {"error": "Invalid settings"})
        settings = {**read_settings(), **data}
        SETTINGS.write_text(json.dumps(settings, indent=2), encoding="utf-8")
        return self.respond(200, {"ok": True, "settings": settings})

if __name__ == "__main__":
    try:
        server = ThreadingHTTPServer(("0.0.0.0" if os.environ.get("RAILWAY_ENVIRONMENT") else "127.0.0.1", PORT), Handler)
    except OSError as exc:
        print(f"Unable to start UtilityHub on port {PORT}: {exc}", flush=True)
        raise SystemExit(1)
    print(f"UtilityHub v0.9 running at http://localhost:{PORT}", flush=True)
    if not os.environ.get("RAILWAY_ENVIRONMENT"):
        threading.Timer(1, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
