"""구글 로그인 창. 브라우저를 자동으로 열고, 복사한 코드를 버튼 하나로 받아요.
로그인 정보는 이 컴퓨터의 비밀번호 보관함에만 저장돼요. (구글 코랩 도구가 쓰는 자리와 같아요)"""
import json, os, re, sys, tkinter as tk, webbrowser
from importlib import resources
from urllib.parse import unquote
from colab_cli import auth
from google_auth_oauthlib.flow import InstalledAppFlow

config = json.loads(resources.files("colab_cli").joinpath("oauth_config.json").read_text())
flow = InstalledAppFlow.from_client_config(config, auth.PUBLIC_SCOPES)
flow.redirect_uri = auth.REMOTE_REDIRECT_URI
url, _ = flow.authorization_url(prompt="consent", token_usage="remote")


def clean(text):
    """앞뒤 글자나 줄바꿈이 섞여도 코드만 골라내요."""
    text = unquote(re.sub(r"\s+", "", text or ""))
    hit = re.search(r"4/[\w\-]{20,}", text)
    return hit.group(0) if hit else None


if __name__ == "__main__":
    w = tk.Tk(); w.title("코랩 로그인"); w.geometry("460x330"); w.attributes("-topmost", True); w.configure(bg="#F7F0EA")
    font = "Malgun Gothic" if os.name == "nt" else "Apple SD Gothic Neo"
    say = lambda t, size=12, bold=False: tk.Label(w, text=t, bg="#F7F0EA", fg="#110C14", justify="left", wraplength=410, font=(font, size, "bold" if bold else "normal"))
    say("브라우저에서 이렇게 해주세요", 15, True).pack(anchor="w", padx=24, pady=(20, 8))
    say("1. 구글 계정을 고르고 허용 누르기\n2. 화면에 나온 코드를 복사하기\n3. 여기로 돌아와 아래 버튼 누르기").pack(anchor="w", padx=24)
    msg = say(""); done = []

    def finish():
        try: code = clean(w.clipboard_get())
        except tk.TclError: code = None
        if not code:
            return msg.config(text="아직 코드가 복사되지 않았어요. 브라우저에서 코드 복사 버튼을 누르고 다시 눌러주세요.")
        try:
            flow.oauth2session.scope = None
            token = flow.fetch_token(code=code)
            flow.oauth2session.scope = token.get("scope")
            auth._save_token_to_keyring(flow.credentials.to_json())
            w.clipboard_clear()
        except Exception as e:
            return msg.config(text=f"안 됐어요. '로그인 다시 열기'부터 다시 해주세요.\n({type(e).__name__}: {str(e)[:120]})")
        done.append(1); msg.config(text="✅ 로그인됐어요! 이 창은 저절로 닫혀요."); w.after(2000, w.destroy)

    tk.Button(w, text="코드 복사했어요 → 완료", command=finish, bg="#F2603C", fg="#110C14", font=(font, 14, "bold"), relief="solid", bd=2).pack(fill="x", padx=24, pady=(18, 8), ipady=6)
    tk.Button(w, text="로그인 다시 열기", command=lambda: webbrowser.open(url), bg="#BFE0EE", fg="#110C14", font=(font, 11), relief="solid", bd=2).pack(fill="x", padx=24)
    msg.pack(anchor="w", padx=24, pady=8)
    w.after(600, lambda: webbrowser.open(url)); w.mainloop()
    sys.exit(0 if done else 1)
