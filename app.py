"""내 목소리 복제 - 버튼 화면.  실행: uv run app.py

브라우저에 화면이 열려요. 이 컴퓨터에서만 열리고, 창을 닫으면 빌린 GPU까지 알아서 꺼요.
실제 일은 voice.py 가 해요.
"""
import base64, json, os, secrets, subprocess, sys, tempfile, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

HERE = Path(__file__).resolve().parent
OUT = HERE / "내목소리"
MINE = OUT / "내녹음"                    # 마지막으로 쓴 녹음. 이 컴퓨터에만 남아요
KEY = secrets.token_urlsafe(16)          # 다른 사이트가 몰래 부르지 못하게 하는 열쇠
KINDS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".mp4", ".mov", ".webm"}
IDLE, GONE = 600, 300                    # 10분 안 쓰면 GPU 끄기, 화면이 5분 안 보이면 끝내기
ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
for s in (sys.stdout, sys.stderr):
    if s: s.reconfigure(encoding="utf-8", errors="replace")

lock = threading.Lock()
S = {"login": "checking", "busy": False, "log": "", "error": "", "files": [], "folder": "", "gpu": False, "t0": 0, "saved": ""}
seen = used = time.time()


def saved():
    """기억해 둔 녹음 파일 (없으면 None)"""
    return next((x for x in MINE.glob("ref.*") if x.suffix in KINDS and x.with_suffix(".txt").is_file()), None)


def remember(ref, said):
    MINE.mkdir(parents=True, exist_ok=True)
    for x in MINE.glob("ref.*"): x.unlink()
    (MINE / ("ref" + ref[0])).write_bytes(ref[1]); (MINE / "ref.txt").write_text(said, encoding="utf-8")
    S["saved"] = said


def voice(*args, live=None):
    """voice.py 실행. 나오는 글은 live 로 한 줄씩 넘겨요."""
    p = subprocess.Popen([sys.executable, "-u", str(HERE / "voice.py"), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=ENV, cwd=HERE)
    text = ""
    for line in p.stdout:
        text += line
        if live and line.strip(): live(line.strip())
    return p.wait() == 0, text.strip()


def login(open_window):
    if open_window: voice("login")
    ok, text = voice("check")
    S["error"] = "" if ok or "로그인 전" in text else text[-600:]
    S["login"] = "yes" if ok else "no"


def gpu_off():
    ok, text = voice("stop")
    S["gpu"] = not ok
    return ok


def make(ref, said, lines):
    global used
    try:
        with tempfile.TemporaryDirectory() as tmp:
            r, d = Path(tmp) / ("ref" + ref[0]), Path(tmp) / "lines.txt"
            r.write_bytes(ref[1]); r.with_suffix(".txt").write_text(said, encoding="utf-8"); d.write_text(lines, encoding="utf-8")
            out = OUT / time.strftime("%m%d-%H%M%S")
            S["gpu"] = True
            ok, text = voice("make", str(r), str(d), "--out", str(out), "--keep", live=lambda x: S.update(log=x))
            files = sorted(x.name for x in out.glob("*.mp3")) if ok else []
            if files:
                S.update(files=files, folder=out.name); remember(ref, said)
            else: S["error"] = text[-900:] or "만들지 못했어요. 다시 눌러 주세요."
    except Exception as e:
        S["error"] = str(e)
    finally:
        used = time.time(); S.update(busy=False, log="")


def show(folder):
    if os.name == "nt": os.startfile(folder)
    else: subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, code, body, kind="application/json; charset=utf-8", **head):
        if not isinstance(body, bytes): body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in {"Content-Type": kind, "Content-Length": len(body), "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", **head}.items():
            self.send_header(k, str(v))
        self.end_headers(); self.wfile.write(body)

    def allowed(self, key):
        return self.headers.get("Host") == f"127.0.0.1:{PORT}" and secrets.compare_digest((key or "").encode(), KEY.encode())

    def do_GET(self):
        global seen
        u = urlparse(self.path)
        if not self.allowed(parse_qs(u.query).get("k", [""])[0]): return self.send(403, {"error": "주소가 달라요"})
        if u.path == "/": return self.send(200, (HERE / "app.html").read_bytes(), "text/html; charset=utf-8")
        if u.path == "/state":
            seen = time.time()
            return self.send(200, {**S, "sec": int(seen - S["t0"]) if S["busy"] else 0})
        if u.path == "/mine" and saved(): return self.send(200, saved().read_bytes(), "application/octet-stream")
        if u.path.startswith("/f/"):
            name = unquote(u.path[3:])
            if name in S["files"]: return self.send(200, (OUT / S["folder"] / name).read_bytes(), "audio/mpeg")
        self.send(404, {"error": "없어요"})

    def do_POST(self):
        if not self.allowed(self.headers.get("X-Key")): return self.send(403, {"error": "주소가 달라요"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > 60_000_000: return self.send(413, {"error": "녹음 파일이 너무 커요. 10초 안팎으로 녹음해 주세요."})
        try: b = json.loads(self.rfile.read(n) or b"{}")
        except ValueError: return self.send(400, {"error": "다시 눌러 주세요."})
        if self.path == "/login":
            with lock:
                if S["login"] == "no":
                    S["login"] = "open"; threading.Thread(target=login, args=(True,), daemon=True).start()
        elif self.path == "/make":
            ext, said, lines = str(b.get("ext", "")).lower(), " ".join(str(b.get("said", "")).split()), str(b.get("lines", "")).strip()
            old = saved() if not b.get("audio") and b.get("again") is True else None  # 지난번 녹음 그대로 쓰기
            if old: ext = old.suffix
            bad = ("구글 로그인을 먼저 해 주세요." if S["login"] != "yes" else "목소리를 녹음하거나 파일을 올려 주세요." if not b.get("audio") and not old
                   else "이 녹음 파일은 읽을 수 없어요." if ext not in KINDS else "녹음에서 한 말을 적어 주세요." if not said
                   else "만들고 싶은 대사를 적어 주세요." if not lines else "'본인이나 허락받은 목소리예요' 칸에 체크해 주세요." if b.get("mine") is not True else "")
            if bad: return self.send(400, {"error": bad})
            with lock:
                if S["busy"]: return self.send(409, {"error": "지금 만드는 중이에요."})
                S.update(busy=True, error="", files=[], log="준비 중", t0=time.time())
            threading.Thread(target=make, args=((ext, old.read_bytes() if old else base64.b64decode(b["audio"])), said, lines), daemon=True).start()
        elif self.path == "/open":
            if S["folder"]: show(OUT / S["folder"])
        else: return self.send(404, {"error": "없어요"})
        self.send(200, {"ok": True})


def watch():
    """안 쓰면 GPU를 끄고, 화면을 닫았으면 프로그램도 끝내요."""
    while True:
        time.sleep(5)
        if S["busy"] or S["login"] == "open": continue
        with lock:
            gone = time.time() - seen > GONE
            off = S["gpu"] and (gone or time.time() - used > IDLE)
            if off: S.update(busy=True, log="GPU 끄는 중", t0=time.time())
        if off:
            gpu_off(); S.update(busy=False, log="")
        if gone: return server.shutdown()


server = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("VOICE_KIT_PORT", 0))), H)
PORT = server.server_address[1]
if __name__ == "__main__":
    url = f"http://127.0.0.1:{PORT}/?k={KEY}"
    if saved(): S["saved"] = (MINE / "ref.txt").read_text(encoding="utf-8")
    print("버튼 화면을 열었어요. 안 보이면 이 주소를 여세요:", url, flush=True)
    threading.Thread(target=login, args=(False,), daemon=True).start()
    threading.Thread(target=watch, daemon=True).start()
    if not os.environ.get("VOICE_KIT_NO_BROWSER"): webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        if S["gpu"]: print("GPU를 껐어요" if gpu_off() else "⚠️ GPU가 안 꺼졌어요. 실행: uv run voice.py stop")
