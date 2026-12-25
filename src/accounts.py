"""The sign-ins this program borrows, Claude Code's and Codex's. They sign people in themselves, in a window of their own and in the browser.

Here they are only asked whether somebody is signed in, and started when he clicks "Sign in". No password, code or key ever passes through here.
"""
import os
import shutil
import subprocess
import threading
import winreg
from pathlib import Path

import parts

NAMES = dict(claude="Claude", chatgpt="ChatGPT")
PROGRAMS = dict(claude="Claude Code", chatgpt="Codex")


def find(name):
    """Also when it was installed a minute ago: an open terminal still has the old list of folders, and what starts from it too."""
    found = shutil.which(name)
    if found or os.name != "nt":
        return found
    folders = []
    for root, key in ((winreg.HKEY_CURRENT_USER, "Environment"), (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        try:
            with winreg.OpenKey(root, key) as k:
                folders.append(os.path.expandvars(str(winreg.QueryValueEx(k, "Path")[0])))
        except OSError:
            pass
    return shutil.which(name, path=os.pathsep.join(folders)) if folders else None


def program(who):
    """The program itself, or None. Claude Code: never claude.cmd, which starts it through a shell and loses the pipes."""
    if who == "claude":
        npm = Path(os.environ.get("APPDATA", "")) / "npm/node_modules/@anthropic-ai/claude-code/bin/claude.exe"
        return next((str(p) for p in (npm, Path.home() / ".local/bin/claude.exe", Path(find("claude.exe") or "-")) if p.is_file()), None)
    return find("codex.exe") or find("codex")


def env():
    """This PC's environment for Claude Code, without what a Claude Code that started TerpPilot left in it. Every way to sign in stays: to take one away is not ours to do."""
    off = {"CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_SSE_PORT"}
    return {k: v for k, v in os.environ.items() if k not in off}


def billed(setup=None):
    """Claude Code takes a key in Windows before the plan he is signed in with, and then every call costs money though he chose his plan. He has to know that, and decides himself.
    Not with an address of his own for the service: the key belongs to that one."""
    s, have = setup or parts.now(), env()
    chosen = "ANTHROPIC_API_KEY" in (s["brain"].get("key"), s["thinker"].get("key"))         # its agents may run on that then, too
    return bool(have.get("ANTHROPIC_API_KEY")) and (have.get("ANTHROPIC_BASE_URL") or "api.anthropic.com").split("//", 1)[-1].startswith("api.anthropic.com") and bool("claude" in used(s) or parts.addons(["workers"], s) and not chosen)


BILLED = "Claude 走你的 API 密钥计费，不走套餐"
HOW = "Windows 里 ANTHROPIC_API_KEY 有密钥，Claude Code 会先用它。想用套餐，删掉那个变量（在 Windows 里搜「环境变量」），再重新启动我"


def state(who):
    """in, out, key (Codex with an API key, which would be billed), missing, or unknown when the program itself does not say."""
    exe = program(who)
    if not exe:
        return "missing"
    try:
        r = subprocess.run([exe, *(("auth", "status") if who == "claude" else ("login", "status"))], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", stdin=subprocess.DEVNULL, timeout=20, creationflags=0x08000000)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    if who == "claude":
        return "in" if r.returncode == 0 else "out"
    said = (r.stdout + r.stderr).lower()
    return "in" if "chatgpt" in said else "out" if "not logged in" in said else "key" if "api key" in said else "unknown"


def used(s=None):
    s = s or parts.now()
    out = [s[role]["use"] for role in ("brain", "thinker") if s[role]["use"] in NAMES]
    return sorted(set(out + (["chatgpt"] if s["voice"]["use"] == "chatgpt" else [])))


def wanting():
    """[(who, state)] for every sign-in that is needed and not there. Both are asked at once: about a third of a second."""
    found = {}
    threads = [threading.Thread(target=lambda w=w: found.update({w: state(w)}), daemon=True) for w in used()]
    [t.start() for t in threads]
    [t.join(25) for t in threads]
    return [(w, found[w]) for w in sorted(found) if found[w] not in ("in", "unknown")]


def words(who, how):
    """(what the bar says, the line under it, is there something to click)."""
    if how == "missing":
        return f"{PROGRAMS[who]} is missing", "Run install.cmd again, then start me", False
    if how == "key":
        return f"用 {NAMES[who]} 登录", "Codex 现在有 API 密钥，按次收费", True
    return f"登录 {NAMES[who]}", "在它自己的窗口里登一次。然后我启动", True


def login(who):
    return [program(who), *(("auth", "login") if who == "claude" else ("login",))]


def start(who):
    """Its own sign-in, in a window he can see. It opens his browser."""
    if program(who):
        subprocess.Popen(login(who), cwd=Path.home(), env=os.environ | parts.way_out(), creationflags=0x10)
    return bool(program(who))


if __name__ == "__main__":              # for the installer: accounts.py claude [--sign-in]
    import sys
    if "--sign-in" in sys.argv and program(sys.argv[1]):
        subprocess.run(login(sys.argv[1]))
    print(state(sys.argv[1]))
