# 코랩 GPU에서 도는 부분. voice.py 가 알아서 올리고 실행해요.
import json, os, shutil, subprocess, sys, time, traceback
JOB = "/content/voice_job"
try:
    import torch
    assert torch.cuda.is_available(), "GPU가 안 잡혔어요"
    try:
        import omnivoice
    except ImportError:
        print("[1/3] AI 모델 준비 중 (처음 한 번)", flush=True)
        subprocess.run([sys.executable, "-m", "pip", "-q", "install", "omnivoice==0.2.1"], check=True)
    import soundfile as sf
    from omnivoice import OmniVoice
    if "voice_model" not in globals():
        voice_model = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="cuda:0", dtype=torch.float16)
    job = json.load(open(f"{JOB}/job.json", encoding="utf-8"))
    print("[2/3] 목소리 익히는 중", flush=True)
    wav = f"{JOB}/ref.wav"
    src = f"{JOB}/{job['ref']}"
    secs = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src], capture_output=True, text=True, check=True).stdout)
    if not 3 <= secs <= 20:
        raise RuntimeError(f"녹음이 {secs:.0f}초예요. 10초 안팎(3~20초)으로 다시 녹음해 주세요.")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-ac", "1", "-ar", "24000", wav], check=True)
    print(f"  견본 {secs:.1f}초", flush=True)
    prompt = voice_model.create_voice_clone_prompt(ref_audio=wav, ref_text=job["ref_text"])
    print("[3/3] 대사 만드는 중", flush=True)
    out = f"{JOB}/out"
    shutil.rmtree(out, ignore_errors=True); os.makedirs(out)
    for i, text in enumerate(job["lines"], 1):
        t = time.time()
        a = voice_model.generate(text=text, language=job["language"], voice_clone_prompt=prompt, num_step=32)[0]
        if hasattr(a, "cpu"):
            a = a.float().cpu().numpy()
        sf.write(f"{JOB}/line.wav", a.squeeze(), 24000)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", f"{JOB}/line.wav", "-b:a", "192k", f"{out}/{i:02d}.mp3"], check=True)
        print(f"  {i:02d}.mp3  {time.time()-t:.1f}초  {text}", flush=True)
    shutil.make_archive(f"{JOB}/result", "zip", out)
    print("VOICE_KIT_OK", flush=True)
except Exception:
    traceback.print_exc()
    print("VOICE_KIT_FAIL", flush=True)
