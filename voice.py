"""내 목소리 복제 - 구글 코랩 무료 GPU를 명령어로 빌려서 전부 자동으로 해요.

  uv run voice.py login                       구글 로그인 (처음 한 번, 로그인 창이 열려요)
  uv run voice.py check                       로그인 됐는지 확인
  uv run voice.py make 녹음.m4a 대사.txt      대사 한 줄 = 음성 파일 하나
                                              (녹음.txt 에 녹음에서 한 말을 그대로 적어 두세요)
  uv run voice.py stop                        빌린 GPU 끄기

make 옵션: --out 폴더(기본 내목소리)  --language ko  --keep(끝나도 GPU 켜 두기, 이어서 더 만들 때)
"""
import argparse, json, os, shutil, subprocess, sys, tempfile, time, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = "voicekit"
JOB = "/content/voice_job"
KINDS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".mp4", ".mov", ".webm"}
ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
if os.name == "nt":  # 윈도우에서 긴 구글 로그인도 저장되게
    ENV["PYTHONPATH"] = os.pathsep.join(x for x in (str(HERE / "winlogin"), os.environ.get("PYTHONPATH")) if x)
    ENV["PYTHON_KEYRING_BACKEND"] = "split_keyring.SplitKeyring"
for s in (sys.stdout, sys.stderr):
    s.reconfigure(encoding="utf-8", errors="replace")


def die(msg):
    sys.exit("❌ " + msg)


def colab_bin():
    hit = os.environ.get("COLAB_BIN") or shutil.which("colab")
    if not hit:
        name = "colab.exe" if os.name == "nt" else "colab"
        local = Path.home() / ".local" / "bin" / name
        hit = str(local) if local.exists() else None
    return hit or die("colab 명령이 없어요. 먼저 실행: uv tool install google-colab-cli")


def colab(*args, code=None, timeout=300):
    """결과를 (성공 여부, 글)로 돌려줘요. 로그인 질문에서 멈추지 않게 입력은 닫아 둬요."""
    try:
        r = subprocess.run([colab_bin(), *args], input=code or "", capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=ENV, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, f"{timeout}초 동안 답이 없어요"
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def logged_in():
    ok, text = colab("sessions", timeout=90)
    return ok and "authorization code" not in text, text


def need(result, what):
    ok, text = result
    if not ok:
        die(f"{what} 실패\n{text[-1500:]}")
    return text


def colab_python():
    """코랩 도구가 설치된 곳의 파이썬"""
    exe = "python.exe" if os.name == "nt" else "python"
    spots = [Path(colab_bin()).resolve().parent / exe]
    if shutil.which("uv"):
        d = subprocess.run(["uv", "tool", "dir"], capture_output=True, text=True).stdout.strip()
        spots.append(Path(d) / "google-colab-cli" / ("Scripts" if os.name == "nt" else "bin") / exe)
    for x in spots:
        if x.exists() and subprocess.run([str(x), "-c", "import colab_cli"], capture_output=True).returncode == 0:
            return str(x)
    die("코랩 도구를 못 찾았어요. 먼저 실행: uv tool install google-colab-cli==0.8.1")


def login(_):
    if logged_in()[0]:
        return print("✅ 이미 로그인돼 있어요")
    print("로그인 창을 열었어요. 브라우저에서 허용 → 코드 복사 → 창의 완료 버튼", flush=True)
    r = subprocess.run([colab_python(), str(HERE / "login_window.py")], env=ENV)
    print("✅ 로그인됐어요" if r.returncode == 0 and logged_in()[0] else "아직 로그인 전이에요. 다시 하려면: uv run voice.py login")


def check(_):
    ok, text = logged_in()
    print("✅ 로그인됨" if ok else "아직 로그인 전이에요: uv run voice.py login")
    sys.exit(0 if ok else 1)


def stop(_):
    print(need(colab("stop", "-s", NAME), "GPU 끄기"))


def make(a):
    ref, src = Path(a.ref), Path(a.lines)
    if not ref.is_file(): die(f"녹음 파일이 없어요: {ref}")
    if ref.suffix.lower() not in KINDS: die(f"못 읽는 녹음 형식이에요: {ref.suffix}")
    if not src.is_file(): die(f"대사 파일이 없어요: {src}")
    lines = [x.strip() for x in src.read_text(encoding="utf-8-sig").splitlines() if x.strip()]
    if not lines: die("대사 파일이 비어 있어요")
    if not logged_in()[0]: die("구글 로그인이 필요해요: uv run voice.py login")
    # 녹음에서 한 말을 모르면 견본 말이 매 문장에 새어 나와요. 그래서 꼭 받아요
    memo = ref.with_suffix(".txt")
    if not memo.is_file() or memo.resolve() == src.resolve():
        die(f"녹음에서 한 말을 글자 그대로 적은 파일이 필요해요: {memo}")
    said = " ".join(memo.read_text(encoding="utf-8-sig").split())
    if not said: die(f"녹음에서 한 말이 비어 있어요: {memo}")
    t0, mine = time.time(), False
    try:
        if not colab("status", "-s", NAME)[0]:
            print("GPU 빌리는 중 ...", flush=True)
            need(colab("new", "--gpu", "T4", "-s", NAME), "GPU 빌리기")
        mine = True
        need(colab("exec", "-s", NAME, code=f"import os; os.makedirs('{JOB}', exist_ok=True)", timeout=180), "작업 폴더 만들기")
        with tempfile.TemporaryDirectory() as tmp:
            job, rname, z = Path(tmp) / "job.json", "ref" + ref.suffix.lower(), Path(tmp) / "result.zip"
            job.write_text(json.dumps({"ref": rname, "ref_text": said, "lines": lines, "language": a.language}, ensure_ascii=False), encoding="utf-8")
            need(colab("upload", "-s", NAME, str(ref), f"{JOB}/{rname}"), "녹음 올리기")
            need(colab("upload", "-s", NAME, str(job), f"{JOB}/job.json"), "대사 올리기")
            print("목소리 만드는 중 ... (처음엔 1~3분)", flush=True)
            _, log = colab("exec", "-s", NAME, "-f", str(HERE / "remote.py"), "--timeout", "0", timeout=1800)
            print("\n".join(x for x in log.splitlines() if x.lstrip().startswith("[") and "/3]" in x or ".mp3" in x or "견본" in x))
            if "VOICE_KIT_OK" not in log: die("만들기 실패\n" + log[-2500:])
            need(colab("download", "-s", NAME, f"{JOB}/result.zip", str(z)), "내려받기")
            out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
            if any(out.glob("*.mp3")):  # 전에 만든 건 덮어쓰지 않아요
                out = out / time.strftime("%m%d-%H%M%S"); out.mkdir()
            with zipfile.ZipFile(z) as f: f.extractall(out)
        print(f"✅ {len(list(out.glob('*.mp3')))}개 완성 ({time.time()-t0:.0f}초) → {out.resolve()}")
    finally:
        if mine and not a.keep:
            ok, text = colab("stop", "-s", NAME)
            print("GPU를 껐어요" if ok else "⚠️ GPU가 안 꺼졌어요. 실행: uv run voice.py stop\n" + text[-300:])


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sub = p.add_subparsers(dest="cmd", required=True)
for name, fn in (("login", login), ("check", check), ("stop", stop)):
    sub.add_parser(name).set_defaults(fn=fn)
m = sub.add_parser("make"); m.add_argument("ref"); m.add_argument("lines")
m.add_argument("--out", default="내목소리"); m.add_argument("--language", default="ko"); m.add_argument("--keep", action="store_true")
m.set_defaults(fn=make)
args = p.parse_args(); args.fn(args)
