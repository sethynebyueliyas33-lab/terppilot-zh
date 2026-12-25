"""The settings page's other half: what TerpPilot can run on, what of that is on this PC, and changing it while it runs.

Nothing is switched blind. The new part is built and has answered a real question first; only then is it written into data/setup.toml and put
in the place of the old one. If anything goes wrong on the way, the old one was never gone. A key is only ever a name here: its value
goes to the service it belongs to and is never shown or kept.
"""
import base64
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import threading
import time
import tomllib
import urllib.request
import wave
from urllib.parse import urlsplit

import numpy as np
import psutil

import accounts
import brain as brains
import ears
import extras
import light
import line
import nearby
import parts
import pc
import scribe
import speech
from host import ADDONS
from voice import VOICES

SERVERS = {"http://127.0.0.1:11434/v1": "Ollama", "http://127.0.0.1:1234/v1": "LM Studio", "http://127.0.0.1:8080/v1": "llama.cpp", "http://127.0.0.1:8000/v1": "vLLM"}
KEYS = dict(ANTHROPIC_API_KEY=("Anthropic", {}), OPENAI_API_KEY=("OpenAI", dict(maker="openai")),       # the names to look for, and what else belongs into the setup
            OPENROUTER_API_KEY=("OpenRouter", dict(maker="openai", address="https://openrouter.ai/api/v1")),
            AIMLAPI_API_KEY=("AI/ML API", dict(maker="openai", address="https://api.aimlapi.com/v1")))
CHAT = "openai/chat-completions"   # AI/ML API says for each model which protocol it speaks, such as openai/image-generations. Only these are chat models
ROOM = 32768                    # tokens. The rules alone are about 12,000
OWN = "terppilot-"              # what the copies with more room are called in Ollama, the same as in configure.py
SPEECH = [f"http://127.0.0.1:{port}/v1" for port in (5001, 8000, 8004, 8080, 8880)]          # where speech servers usually are: KoboldCpp, Speaches, Chatterbox, LocalAI, Kokoro-FastAPI
SENTENCE, SOUNDS = "Open the calculator.", "Hi, this is Terp. This is how I would sound."
QUESTION, RULES = "Why is the sky blue?", "You are TerpPilot, a voice assistant on somebody's PC. Answer in one short sentence, as you would say it out loud."
WAITS = dict(local=240, claude=45, chatgpt=45, api=45, speech=120)          # seconds a trial may take. A model at home is read from disk first
EARS = [("auto", "这台电脑最好", "有显卡用大模型，没有用小模型"), ("large", "大", "最准。想要显卡"), ("small", "小", "任何电脑都快"),
        ("tiny", "最小", "给慢电脑"), ("elevenlabs", "ElevenLabs", "认识你屏幕上的名字。通话时你的声音和前面窗口的名字会发到 ElevenLabs，用你自己的密钥"), ("off", "关", "短指令等实时语音")]
OURS = "# Written by the settings page. setup.example.toml shows everything that can stand here.\n"
PARTS = dict(tunes=("音乐", "找歌放歌，不打断你正在做的事"),
             draw=("绘图", "在屏幕上画圈、画图、讲解"), strokes=("在应用里拖拽绘图", "滑杆、地图、绘图应用里的形状"),
             agents=("给 AI 应用发消息", "给你的其他 AI 应用写消息，读它们的回答"), workers=("后台智能体", "你继续忙，它做研究、写作和代码，由 Claude 干"),
             pdfform=("PDF 表单", "按你说的或屏幕上的，填一份 PDF 表单副本"),
             meetings=("视频通话", "静音、关摄像头、离开通话。通话中改打字代替说话"),
             fixit=("修电脑", "找打印机、Wi-Fi、声音或更新为什么坏、电脑为什么慢，你点头后修"), space=("磁盘和开机", "什么占磁盘、文件副本、什么随 Windows 启动"), system=("Windows 和文件", "排窗口、找文件、剪贴板、截图"), habits=("例行任务", "一句话多步、盯着事情、计时器"),
             guide=("教我怎么做", "一步步指给你，等你做"), lesson=("讲解", "把你演示的做成给别人的文件，还有别人做的讲解"), follow=("陪你看视频", "YouTube 讲解每一步停下，等你做完"), media=("视频和文件", "剪切、字幕、转换"), obs=("OBS", "场景、来源、麦克风、片段和直播"),
             listen=("朗读", "读页面给你听。打开下面那个后，也听电脑播放的声音"), hello=("你能说什么", "告诉你在这里什么能说，偶尔给个提示"),
             privacy=("忘掉", "你让忘就忘，删旧通话记录。你设为私密的应用一直私密"),
             hearsay=("听名字", "电脑播放你的名字或你等的话时告诉你，再慢放最后几秒。只有你问了才行，胶囊条会显示"),
             styles=("听写按程序来", "聊天、邮件、搜索、代码各写各的，还有保存的文本"),
             inbox=("通知", "我错过了什么、谁写了。下面有它自己的开关"),
             teach=("看你做一遍学", "你做一次它看着，就变成例行任务"), rest=("剩下的你做", "它看着时把清单一行填进表单，你点头后它做剩下的行"), pickers=("日期、颜色和文件", "日历、长清单、颜色框和附件"),
             office=("Word、Excel、LibreOffice", "在程序本身里干，所以大活要等一会儿"), bulk=("整份清单", "一次归档、勾选或回答很多，先让你看有多少"),
             count=("出声数数", "你念名字和数字，它填清单再念回来"), across=("从一个应用到另一个", "在页面、表格和表单之间复制名字、价格和行"), gdocs=("Google 表格和文档", "在浏览器里读全部内容，填格子和文字"), surf=("浏览器", "标签页、Cookie 提示、缩放、返回"),
             servers=("连接的服务器", "用 data/setup.toml 里写的 MCP 服务器。发送或更改前先问"),
             chores=("图片、回收站、蓝牙", "图片变小、转 JPG 或合成一个 PDF，回收站、蓝牙和 Wi-Fi。你的原图不动"),
             narrate=("再说一遍", "重复自己、你打断后继续、告诉你它做了什么和屏幕上有什么。下面有它自己的开关"),
             lists=("清单和笔记", "购物、待办和随手记，纯文本文件"),
             weather=("天气", "你城镇或别处的预报。只有城镇名发出去。天气数据来自 Open-Meteo.com"),
             reader=("读页面", "回答页面说了什么，包括你看不到的部分"), redpen=("发送前检查", "标出你写的东西里的错日期、错算数、错名字和错别字"), papers=("你的文档", "从你的 PDF、信件和表格里回答，带页码。文字留在这台电脑上"), agenda=("你的日历", "有什么安排、什么时候有空、你一天的总结。只读"), memory=("记忆", "你让它记住的，还有它学的快捷办法"),
             pins=("便利贴", "名字、错误或页面出现时，旁边贴一张小纸条"),
             tweaks=("Windows 别烦人", "关广告和提示、显示文件后缀、旧右键菜单。先问，每项都能改回"),
             programs=("安装程序", "按名字安装、更新和移除程序。总是先问"),
             skills=("你的技能", "你点名时，按这台电脑上 Claude Code 和 Codex 的技能干活"),
             java=("Java 程序", "你要在 Java 程序里做事时，打开 Java 自己的桥。先问"),
             gaming=("游戏和直播", "它说话时游戏小声点，你直播时不弹窗"),
             gamefeed=("游戏里的你的数字", "Counter-Strike 2 和 Dota 2 自己的血量、钱和比分"),
             handover=("你来那一步", "你登录或输验证码时它等着，然后自己继续"))
PARTS["mailweb"] = "网页邮件和日历", "在浏览器里找、回、清 Gmail 或 Outlook 邮件，加到日历。删除或结束前先问"
PARTS["meter"] = "用量", "回答你用了多少，你说时设定上限"      # not in the list above: every lane writes there
PARTS["react"] = "时机刚好", "网页上的东西一出现就按，还能玩 2048"


PARTS["digits"] = ("按钮上的数字", "说显示数字，再点 14。没有按钮的地方用网格")


def part(name):
    """What the settings call an add-on. A new one without a line above is not a reason for an empty page."""
    return PARTS.get(name, (name.capitalize(), ""))


class No(RuntimeError):
    """Why it was not switched. The text is for him."""


# ---- what is there ----------------------------------------------------------
class Stay(urllib.request.HTTPRedirectHandler):
    """A server on this PC cannot send what it is asked on to another one."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, newurl) if parts.at_home(dict(address=newurl)) else None


def get(url, send=None, wait=2, key=""):
    ask = urllib.request.Request(url, json.dumps(send).encode() if send is not None else None, {"Content-Type": "application/json"})
    if key:
        ask.add_unredirected_header("Authorization", "Bearer " + os.environ[key])          # a redirect to somewhere else does not take the key along
    way = [urllib.request.ProxyHandler({})] if not key or parts.at_home(dict(address=url)) else []       # what is on this PC or one nearby never goes through a proxy
    way += [Stay()] if parts.at_home(dict(address=url)) else []
    with urllib.request.build_opener(*way).open(ask, timeout=wait) as r:
        return json.loads(r.read(1 << 24) or b"{}")         # a list never is that long. What never ends does, in the middle


def models(address, key="", wait=2):
    """The chat models a service has, or None if nothing answers."""
    try:
        u = urlsplit(address)
        if not line.reaches(u.hostname, u.port or (443 if u.scheme == "https" else 80), .7 if not key else 4):        # Windows itself waits two seconds for a port where nobody is
            return None
        return chats(get(address + "/models", wait=wait, key=key))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def chats(said):
    """The chat models in what a service says it has."""
    return list(dict.fromkeys(m["id"] for m in said.get("data") or [] if not re.search(r"(?i)embed|rerank|whisper|moderation|dall-e|tts|image|sora", m["id"])
                              and not ("/" in str(m.get("type") or "") and m["type"] != CHAT)))      # the same model can stand there once for each protocol


def strangers(known):
    """Model servers on this PC at a port nobody named: {address: its chat models}. Every program of his that listens is asked the one question such a server answers, and little of what comes back
    is read, for a short time: behind a port can be anything. Windows' own programs are left alone."""
    ours, ports = os.environ.get("SystemRoot", r"C:\Windows").lower() + "\\", set()
    try:
        open_ = psutil.net_connections("tcp")
    except (psutil.Error, OSError):
        return {}
    for c in open_:
        if c.status != psutil.CONN_LISTEN or c.laddr.port < 1024 or str(c.laddr.port) in known or c.laddr.ip not in ("127.0.0.1", "0.0.0.0", "::") or c.pid in (None, 0, os.getpid()):
            continue
        try:
            path = psutil.Process(c.pid).exe().lower()
            if path and not path.startswith(ours):          # Windows itself has none
                ports.add(c.laddr.port)
        except psutil.Error:                    # gone again, or not for us to see
            pass

    def ask(port):
        way = http.client.HTTPConnection("127.0.0.1", port, timeout=1.5)          # by itself this goes through no proxy and follows no redirect
        try:
            way.request("GET", "/v1/models")
            r, said, end = way.getresponse(), b"", time.monotonic() + 3
            if r.status != 200 or not (r.getheader("Content-Type") or "").startswith("application/json"):
                return None
            while len(said) < 1 << 20 and time.monotonic() < end and (more := r.read1(1 << 16)):
                said += more
            said = json.loads(said)
            return chats(said) if isinstance(said.get("data"), list) else None
        finally:
            way.close()
    found = together(**{str(p): lambda p=p: ask(p) for p in sorted(ports)})
    return {f"http://127.0.0.1:{p}/v1": have for p, have in found.items() if have is not None}


def base(address):
    """What people type, as the address of an OpenAI-style service."""
    address = address.strip() if "://" in address else "http://" + address.strip()
    u = urlsplit(address)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.query:
        raise No("That is not an address. It looks like http://other-pc:8080")
    return address.rstrip("/") if u.path.strip("/") else address.rstrip("/") + "/v1"


def card():
    """What is free on the graphics card and what it has, in GB: a voice, the ears and a model at home share it. None without a card of NVIDIA's."""
    try:
        import pynvml as n
        n.nvmlInit()
        m = max((n.nvmlDeviceGetMemoryInfo(n.nvmlDeviceGetHandleByIndex(i)) for i in range(n.nvmlDeviceGetCount())), key=lambda m: m.total)
        return [round(m.free / 2 ** 30, 1), round(m.total / 2 ** 30)]
    except Exception:
        return None


def heard_by(use):
    """Is the speech model for this on the PC? None are downloaded here. ElevenLabs needs his key instead."""
    if use == "elevenlabs":
        return bool(os.environ.get(scribe.KEY))
    download_model = light.whisper(".utils").download_model
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    for name in dict(auto=("distil-large-v3", "base.en")).get(use) or (ears.MODELS[use],):
        try:
            download_model(name, local_files_only=True)
            return True
        except Exception:
            pass
    return False


def together(**jobs):
    """All of them at once. One that fails gives None."""
    out = {}

    def one(name, do):
        try:
            out[name] = do()
        except Exception:
            out[name] = None
    threads = [threading.Thread(target=one, args=x, daemon=True) for x in jobs.items()]
    [t.start() for t in threads]
    [t.join(25) for t in threads]
    return {n: out.get(n) for n in jobs}


# ---- the file ---------------------------------------------------------------
def raw():
    """What the file says, without anything filled in. None if it cannot be read."""
    try:
        said = tomllib.loads(parts.FILE.read_text("utf-8-sig"))
        parts.read(said=said)
        return {t: dict(v) for t, v in said.items()}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, parts.Wrong):
        return None


def written(v):
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{json.dumps(k)} = {written(x)}" for k, x in v.items()) + " }"
    return "[" + ", ".join(map(written, v)) + "]" if isinstance(v, list) else json.dumps(v, ensure_ascii=False)


def edited(text, said):
    """The setup file with these tables. The other tables stay as he wrote them, and so do his notes."""
    said = {t: v for t, v in said.items() if v}
    lines = lambda t: "".join(f"{k} = {written(v)}\n" for k, v in said.get(t, {}).items())
    try:
        now, out = tomllib.loads(text), text if text.endswith("\n") or not text else text + "\n"
        for t in parts.FIELDS:
            if said.get(t, {}) == now.get(t, {}):
                continue
            put = lambda m: m[1] + lines(t) + "".join(x for x in m[2].splitlines(True) if not x.strip() or x.lstrip().startswith("#"))
            out, n = re.subn(rf"(?ms)^(\[{t}\][^\n]*\n)(.*?)(?=^\[|\Z)", put, out)
            out += "" if n else f"\n[{t}]\n{lines(t)}"
        if {t: v for t, v in tomllib.loads(out).items() if v} == said:
            return out
    except ValueError:
        pass
    return OURS + "".join(f"\n[{t}]\n{lines(t)}" for t in said)      # written in some other way than ours


# ---- a model on his own PC --------------------------------------------------
def copy_of(model):
    return OWN + re.sub(r"[^a-z0-9._-]+", "-", model.lower().removesuffix(":latest")).strip("-")


def fitted(m):
    """What this local model needs to plan well. Ollama gives a model 4,000 tokens on most cards and silently cuts off the rest, so there it gets a
    second name with enough room: the same files, no more space. And a few models plan better without thinking first."""
    root, m = m["address"].removesuffix("/v1"), dict(m)
    try:
        if "version" in get(root + "/api/version"):
            m["sees"] = "vision" in (get(root + "/api/show", dict(model=m["model"])).get("capabilities") or [])
            if not m["model"].startswith(OWN):
                get(root + "/api/create", dict(model=copy_of(m["model"]), **{"from": m["model"]}, parameters=dict(num_ctx=ROOM), stream=False), wait=120)
                m["model"] = copy_of(m["model"])
    except (OSError, ValueError):
        pass                                    # another server: its owner sets the room there, and the planner notices if it is too small
    if re.search(r"(?i)qwen[-_ .]?3[\W_]?\d?.*?(?<!\d)(?:2[7-9]|3[0-2])b(?!-a\d)", m["model"]):        # measured, see docs/MODELS.md
        try:
            said = get(m["address"] + "/chat/completions", dict(model=m["model"], messages=[dict(role="user", content="Reply with the one word: ready")], max_tokens=30, reasoning_effort="none"), wait=180)["choices"][0]["message"]
            if "ready" in (said.get("content") or "").lower() and "<think" not in said["content"] and not (said.get("reasoning_content") or said.get("reasoning")):
                m["effort"] = "none"
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            pass
    return m


# ---- trying -----------------------------------------------------------------
def why(e):
    text = str(e) if isinstance(e, No) else brains.plainly(e)
    if text.startswith("My brain stopped"):
        text = f"It did not answer: {str(e)[:160]}"
    return re.sub(r"\bsk[-_]\S+", "(a key)", text).replace(parts.FILE.name + ": ", "")


def wait(threads, seconds, halt):
    """Until all of them are through. Says so if they are not: it took too long, or he stopped it."""
    end = time.time() + seconds
    while any(t.is_alive() for t in threads):
        if halt.is_set() or time.time() > end:
            return No("Stopped. Nothing was changed." if halt.is_set() else "It took too long to answer.")
        time.sleep(.05)


def trial(role, m, halt):
    """One real question to this model: dict(said, ms). A program has to start first, which it does once and not at every question, so that is not counted."""
    out, held = {}, []

    def ask():
        try:
            held.append(brains.make(role, RULES, setup={role: m}))
            if out:                             # nobody waits for it any more
                return held[0].kill()
            if m["use"] != "api":               # with a key every question costs, and nothing has to start
                held[0].ask("Say only: ready.")
            r = held[0].ask(QUESTION)
            out.update(said=r["final"].strip()[:200], ms=r["total"])
        except Exception as e:
            out.setdefault("wrong", e)
    t = threading.Thread(target=ask, daemon=True)
    t.start()
    if late := wait([t], WAITS[m["use"]], halt):
        out["wrong"] = late
        for _ in range(10):                     # it is started once more by itself when it dies at the first question
            held and held[0].kill()
            t.join(.5)
    if held:
        threading.Thread(target=held[0].close, daemon=True).start()         # some take seconds to end politely
    if out.get("wrong") or not out.get("said"):
        raise out.get("wrong") or No("It gave no answer.")
    return dict(out)


def spoken():
    """The sentence that a speech server has to write down, in one of Windows' voices. Without one it is quiet, which at least shows whether it answers."""
    try:
        with wave.open(io.BytesIO(speech.Engine().wav(SENTENCE))) as f:
            sound, rate = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(np.float32) / 32768, f.getframerate()
        gap = np.zeros(nearby.RATE // 4, np.float32)
        return np.concatenate((gap, np.interp(np.arange(0, len(sound), rate / nearby.RATE), np.arange(len(sound)), sound).astype(np.float32), gap)), True
    except Exception:
        return np.zeros(nearby.RATE, np.float32), False


def hearing(want, halt):
    """One real sentence to a speech server: dict(said: what it wrote down, ms). The first time does not count, many load the model then."""
    far = nearby.Hears(want)

    def ask():
        sound, words = spoken()
        far.ask(sound, "en", WAITS["speech"])
        start = time.perf_counter()
        said = " ".join(p.text.strip() for p in far.ask(sound, "en")[0]).strip()
        if words and not re.search(r"\w", said):
            raise No("It answers, but wrote down nothing of a clear sentence. Is that a model that hears?")
        return dict(said=said[:200] if words else "It answers", ms=round(1000 * (time.perf_counter() - start)))
    return given(ask, far.close, halt)


def talking(want, halt):
    """One sentence from a voice on a speech server: dict(said, ms, wav)."""
    far = speech.Server(want)

    def ask():
        far.says.ask("Ready.", WAITS["speech"])
        start = time.perf_counter()
        wav = speech.Reader.wav(far, SOUNDS)            # without anybody who stands in for it
        return dict(said=SOUNDS, ms=round(1000 * (time.perf_counter() - start)), wav=wav)
    return given(ask, far.close, halt)


def given(ask, close, halt):
    """What it gives, unless that takes too long or he stops it."""
    out = {}

    def go():
        try:
            got = ask()
            out.setdefault("got", got)
        except Exception as e:
            out.setdefault("got", e)
    t = threading.Thread(target=go, daemon=True)
    t.start()
    late = wait([t], WAITS["speech"], halt)
    close()
    got = late or out["got"]
    if isinstance(got, (OSError, nearby.Failed)):
        text = nearby.plainly(got)
        raise No(text[:1].upper() + text[1:])
    if isinstance(got, Exception):
        raise got
    return got


# ---- switching --------------------------------------------------------------
def idle(s):
    """Between two requests nobody is in the middle of a conversation with the old one."""
    while s.active:
        time.sleep(.1)


def wanted(setup):
    return [*parts.addons(ADDONS, setup), *(n for n in setup["addons"].get("extra", []) if n not in ADDONS)]


def anew(h, setup):
    """Add-ons somebody else wrote that he has just switched on again, after their files had changed."""
    return [n for n in setup["addons"].get("extra", []) if n not in h.failed and getattr(h.addons.get(n), "prints", None) != (extras.switched(h.data) or {}).get(n)]


def refit(s, new, halt):
    """Builds what this setup needs and the old one does not have. Gives the function that puts it in force; until that is called, nothing has changed."""
    old, h, made = parts.now(), s.host, []
    plans = any(new[r] != old[r] for r in ("brain", "thinker"))
    speaks = new["voice"] != old["voice"]
    hears = new["ears"] != old["ears"] or (new["voice"]["use"] == "local") != s.alone
    want = wanted(new)
    again = anew(h, old)
    was = [n for n in wanted(old) if n not in again]
    adds = want != was
    mine = planner = thinker = listens = voice = None
    try:
        if adds:
            if at := next((n for n, a in h.addons.items() if (n not in want or n in again) and working(a)), None):
                raise No(f"{title(at)}: something is still running. Stop it, or let it finish first.")
            mine = {n: a for n, a in h.addons.items() if n in want and n not in again}
            h.fill(mine, ADDONS, new)
            made += [a for n, a in mine.items() if h.addons.get(n) is not a]
            if at := next((n for n in want if n not in mine and n not in was), None):
                raise No(f"{title(at)} did not start: {h.failed.get(at, '')}")
            if "listen" in mine and s.shell_pid:
                mine["listen"].skip = s.shell_pid           # the voice comes out of that window; it must not hear itself
            mine = {n: mine[n] for n in want if n in mine}          # in their order: the first one that is sure of a request gets it
        if plans or adds:
            got, wrong, late = {}, [], None

            def build(name, do):
                try:
                    got[name] = do()
                    got[name].close() if late else made.append(got[name])
                except Exception as e:
                    wrong.append(e)
            both = [threading.Thread(target=build, args=x) for x in [("planner", lambda: s.new_brain(new, mine))] + [("thinker", lambda: s.new_thinker(new))] * plans]
            [t.start() for t in both]
            late = wait(both, 300 if "local" in (new["brain"]["use"], new["thinker"]["use"]) else 60, halt)        # as long as at a start
            if wrong or late:
                raise wrong[0] if wrong else late
            planner, thinker = got["planner"], got.get("thinker")
        if hears:
            listens = s.new_ears(new)
            made.append(listens)
            listens.up.wait(90)
            if not listens.model and new["ears"]["use"] != "off" and (new["voice"]["use"] == "local" or new["ears"] != old["ears"]):
                raise No("This PC's ears could not start with that model.")
            if new["ears"]["use"] == "elevenlabs" and old["ears"]["use"] != "elevenlabs":
                try:
                    (listens.far or scribe.Scribe()).works()
                except RuntimeError as e:
                    raise No(f"{str(e)[:1].upper()}{str(e)[1:]}.")
        if speaks:
            voice = speech.make(s.on_voice, s.push, new["voice"])
            made.append(voice)
            voice.connect()
    except BaseException:
        for x in made:
            x.close()
        raise

    def swap():
        idle(s)
        gone = []
        if adds:
            gone += [a for n, a in h.addons.items() if mine.get(n) is not a]
            h.addons = mine
        if planner:
            with s.terppilot.busy:
                gone.append(s.terppilot.brain)
                s.terppilot.brain, s.goals, s.terppilot.sent = planner, 0, 0
            s.outside.goals = 99                # other programs' planner is made anew at their next request
        if thinker:
            gone += [s.thinker, s.searcher]
            s.thinker = thinker
            s.warm_search()
            for m in h.minds.values():
                threading.Thread(target=empty, args=(m,), daemon=True).start()
        while listens or voice:
            with s.door:
                if s.state != "live":           # he may have called meanwhile, and that call keeps what it began with
                    if voice:
                        s.voice.on_event = lambda *_: None      # its goodbye is not the end of a call
                        gone.append(s.voice)
                        s.voice = voice
                    if listens:
                        gone.append(s.ears)
                        listens.names, listens.here = s.ears.names, s.ears.here         # the names on his screen, for the new ones as well
                        s.ears, s.alone = listens, new["voice"]["use"] == "local"
                    break
            time.sleep(.3)
        s.introduce()
        if speaks and not plans:
            s.refresh()                         # it knows which voice it has, for when somebody asks
        idle(s)
        for x in gone:
            if x:
                try:
                    x.close()
                except Exception as e:
                    s.log("note", text=f"closing the old one: {e!r}"[:200])
    return swap, lambda: [x.close() for x in made]


def seal(prints):
    return hashlib.sha256(json.dumps(prints).encode()).hexdigest()


def title(name):
    return PARTS.get(name, (name,))[0]


def working(addon):
    """Is it in the middle of something that would be lost?"""
    return any(getattr(x, "ended", 0) is None for x in getattr(addon, "all", None) or getattr(addon, "jobs", None) or [])


def empty(mind):
    """An add-on's conversation. It ends the answer it is giving, and the next question goes to the new model."""
    with mind.lock:
        real, mind.real = mind.real, None
    if real:
        real.close()


def source(m):
    """What a row on the page is called."""
    return dict(claude="claude", chatgpt="chatgpt", local=f"at {m.get('address')}", api=f"key {m.get('key')}")[m["use"]]


class Choices:
    """What the page asks for, one thing after the other, and what it shows."""

    def __init__(self, server):
        self.server, self.one, self.looks = server, threading.Lock(), threading.Lock()
        self.starts, self.halt = threading.Lock(), threading.Event()        # starts: held while the session is built, see app.py
        self.found, self.tried, self.doing, self.wish, self.lists = None, {}, None, {}, {}
        self.at, self.near, self.offers, self.engine = dict(ears=[], voice=[]), [], {}, None       # speech servers: the addresses he typed, those found at a port of their own, what is at each, and which engine talked on this PC before one did
        self.good = raw() or {}
        self.file = parts.FILE.with_name("choices.json")            # what each source was set to when he last used it, so going back is one click too
        try:
            self.known = {k: v for k, v in json.loads(self.file.read_text("utf-8")).items() if isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            self.known = {}

    def said(self):
        """What the file says, to change it. With a mistake in it, what it said before: one click must not turn everything else back to the defaults, which are not at home."""
        now = raw()
        self.good = self.good if now is None else now
        return {t: dict(v) for t, v in self.good.items()}

    def asked(self, d):
        do = d.get("do")
        try:
            if do == "look":
                self.look(d.get("wide") is True)
            elif do == "models":
                self.list(str(d.get("id")))
            elif do == "hear":
                self.sample(str(d.get("name") or ""))
            elif do == "stop":
                self.halt.set()
            elif do in ("try", "use", "address"):
                self.change(do, d)
        except Exception as e:                  # a page that asks for something odd
            self.show(note=why(e))

    # ---- the page ---------------------------------------------------------
    def look(self, wide=False):
        """What is there. `wide`, when he asks for it himself: also at ports where nobody expects a model server."""
        self.show()                             # at once what is known, then what is found
        if not (self.looks.acquire(timeout=30) if wide else self.looks.acquire(blocking=False)):          # he pressed the button while it was looking by itself: then his look comes behind that
            return
        try:
            s, had = parts.shown(), self.found or {}
            places = {**SERVERS, **had.get("places", {}), **{m["address"]: "" for m in (*self.known.values(), s["brain"], s["thinker"]) if m.get("use") == "local" and m.get("address") and m["address"] not in SERVERS}}
            theirs = {*SPEECH, *self.near, *self.at["ears"], *self.at["voice"], s["ears"].get("address"), s["voice"].get("address")} - {None}
            new = {}
            if wide:
                new = strangers({urlsplit(a).netloc.rpartition(":")[2] for a in places if parts.at_home(dict(address=a))})          # one that hears or talks at a usual port may have a chat model as well, such as KoboldCpp
                self.near = [*dict.fromkeys((*self.near, *new))]
                theirs |= {*new}
                new = {a: have for a, have in new.items() if have}          # one that only hears or talks is no brain
                places.update(dict.fromkeys(new, ""))
            heard = threading.Thread(target=lambda: self.offers.update(together(**{a: lambda a=a: nearby.offers(a) for a in theirs})), daemon=True)
            heard.start()
            got = together(claude=lambda: accounts.state("claude"), chatgpt=lambda: accounts.state("chatgpt"), **{a: lambda a=a: models(a) for a in places if a not in new})
            heard.join(25)
            self.found = dict({k: had[k] for k in ("ears", "voices") if had.get(k)}, **got, **new, places=places, card=card())
            if "ears" not in self.found or "voices" not in self.found:         # those do not change while it runs, and the first time they take seconds
                self.show()
                self.found.update(together(ears=lambda: {n: heard_by(n) for n, _, _ in EARS if n != "off"}, voices=speech.names))
        finally:
            self.looks.release()
        self.show()

    def rows(self, s):
        """Every brain he could have, as the page shows it."""
        f, out = self.found, []
        usual = lambda id, kind: {r: parts.called(s[r]["model"] if source(s[r]) == id else parts.MODELS[kind][i]) for i, r in enumerate(("brain", "thinker"))}
        for who, sub in (("claude", "发到 Anthropic，走你的套餐"), ("chatgpt", "发到 OpenAI，走你的套餐")):
            if s["brain"]["use"] == who or s["thinker"]["use"] == who or f and f[who] != "missing":
                how = f and f[who]
                out.append(dict(id=who, name=f"{accounts.NAMES[who]} 套餐", about=sub if who != "claude" or not accounts.billed(s) else accounts.BILLED, usual=usual(who, who), fix=accounts.words(who, how)[0] if how in ("out", "key") else ""))
        for address, name in (f["places"] if f else {}).items():
            have, id, u = f[address], "at " + address, urlsplit(address)
            if have is None and id not in self.known and id not in (source(s["brain"]), source(s["thinker"])):
                continue                        # not there, and never was
            mine = self.model(s, id)
            shown = [m for m in have or [] if not m.startswith(OWN)] or have or sorted({m for m in mine.values() if m})
            at = {r: next((m for m in shown if had in (m, copy_of(m), m + ":latest")), (shown or [""])[0]) for r, had in mine.items()}
            out.append(dict(id=id, name=name or (f"模型服务器，端口 {(re.findall(r':([0-9]+)$', u.netloc) or [80])[0]}" if parts.at_home(dict(address=address)) else u.hostname), about=("留在这台电脑上" + "，除非那个程序再传出去" * (not name) if parts.at_home(dict(address=address)) else "发到你的另一台电脑") + "。名字带 cloud 的模型在 Ollama 运行" * any(parts.cloud(dict(use="local", model=m)) for m in shown), models=shown, model=at,
                            fix="" if have else "没在运行" if have is None else "还没有模型"))
        for key in dict.fromkeys([*KEYS, *(m["key"] for m in (s["brain"], s["thinker"]) if m["use"] == "api")]):
            there, now = bool(os.environ.get(key)), next((m for m in (s["brain"], s["thinker"]) if m.get("key") == key), None)
            if there or now:
                goes = parts.goes(self.table("brain", "key " + key, "?") if key in KEYS else now)
                out.append(dict(id="key " + key, name=KEYS.get(key, (key,))[0], about=f"发到 {goes}。按次收费。密钥在 {key}", types=key != "ANTHROPIC_API_KEY", models=self.lists.get((key, self.at_key(key)), []), model=self.model(s, "key " + key),
                                fix="" if there else f"{key} 里没密钥", **(dict(usual=usual("key " + key, "anthropic")) if key == "ANTHROPIC_API_KEY" else {})))
        return out

    def served(self, s):
        """The speech servers as the page shows them, for the ears and for the voice: the one in the setup, those he typed, and what was found on this PC."""
        out = {}
        for what, lists in (("ears", "hears"), ("voice", "says")):
            named = [a for a in (s[what].get("address"), *self.at[what]) if a and parts.web(a)]        # one that is not in use may be half written
            out[what], here = [], [a.replace("//localhost:", "//127.0.0.1:") for a in named]
            for at in dict.fromkeys(named + [a for a in (*SPEECH, *self.near) if a not in here and (self.offers.get(a) or {}).get(what)]):
                mine, has = s[what] if s[what].get("address") == at else {}, self.offers.get(at, {})
                fix = "没在运行" if has is None else "" if (has or {}).get(what) is not False else "它在运行，但没有能听的模型" if what == "ears" else "它在运行，但没有声音"
                out[what].append(dict(id="at " + at, name=f"语音服务器 {nearby.name(at)}", about="留在这台电脑上" if parts.at_home(dict(address=at)) else "你的声音发到那台电脑，它写下来的算你的话，点头也算" if what == "ears" else "它说的话发到那台电脑",
                                      away=not parts.at_home(dict(address=at)), on=bool(mine) and (s["ears"]["use"] == "server" if what == "ears" else s["voice"]["use"] == "local" and s["voice"].get("engine") == "server"),
                                      fix=fix, models=(has or {}).get(lists, []), one=(has or {}).get(what) is True and not has[lists], model=mine.get("model", ""), **(dict(voices=(has or {}).get("voices", []), speaker=mine.get("speaker", "")) if what == "voice" else {})))
        return out

    def model(self, s, id):
        """Which model of this source plans and which one thinks, or did last."""
        other = next((s[r]["model"] for r in ("brain", "thinker") if source(s[r]) == id), self.known.get(id, {}).get("model", ""))
        return {r: s[r]["model"] if source(s[r]) == id else other for r in ("brain", "thinker")}

    def show(self, **more):
        wrong = ""
        try:
            parts.read()                        # as it is now. What runs may be from before the mistake
        except parts.Wrong as e:
            wrong = str(e)
        s, file, f = parts.shown(), self.said(), self.found or {}
        have = f.get("ears") or {}
        others, bad = {}, []
        for place in extras.PLACES:
            for folder in sorted(place.glob("*/addon.toml")):
                try:
                    others.setdefault(folder.parent.name, extras.manifest(folder.parent))
                except extras.Bad as e:
                    bad.append(str(e))
        on, claude = parts.addons(ADDONS, s), "claude" in (s["brain"]["use"], s["thinker"]["use"])
        failed = self.server.session.host.failed if self.server.session else {}
        news, seals = {}, {}                    # what changed since he switched it on, and what exactly he is being shown
        for n in others:
            try:
                now = extras.prints(extras.find(n))
                news[n], seals[n] = extras.changed(self.server.data, n, now) if n in s["addons"].get("extra", []) else "", seal(now)
            except extras.Bad as e:
                news[n], seals[n] = str(e), ""
        rows = self.rows(s)
        self.server.push(t="choices", wrong=wrong, looking=self.found is None, told=parts.told(s), leaves=parts.leaves(s), doing=self.doing, tried=self.tried,
                         brains=rows, brain=source(s["brain"]), thinker=source(s["thinker"]) if file.get("thinker", {}).get("use") else "same",
                         absent=[SERVERS[a] for a in SERVERS if f and f[a] is None and not any(r["id"] == "at " + a for r in rows)],
                         live=accounts.words("chatgpt", f["chatgpt"])[0] if f.get("chatgpt") in ("out", "key", "missing") else "",
                         card=f.get("card"), speech=self.served(s), engine=s["voice"].get("engine", ""), voice=s["voice"]["use"], name=s["voice"].get("name", ""), voices=f.get("voices") or [], ears=s["ears"]["use"],
                         hears=[dict(id=n, name=name, about=about, fix="" if have.get(n, True) else f"把密钥放进 Windows 变量 {scribe.KEY}，再重新启动" if n == "elevenlabs" else "不在这台电脑上") for n, name, about in EARS],
                         addons=[dict(id=n, name=part(n)[0], about=part(n)[1], on=n in on, fix="需要 Claude 套餐" if n == "workers" and n not in on and not claude else "在 data/setup.toml 里写一个，再重新启动" if n == "servers" and not s.get("servers") else failed.get(n, "") if n in on else "") for n in ADDONS] +
                                [dict(id=n, name=n, about=m["about"], on=n in s["addons"].get("extra", []) and not news[n], by=m["author"], may=[extras.MAY[p][0] for p in m["may"]], seal=seals[n],
                                      fix=(news[n] or failed.get(n, "")) if n in s["addons"].get("extra", []) else "") for n, m in others.items()],
                         bad=bad, **more)

    def at_key(self, key):
        """Where a key goes: to the address he gave for it, such as a gateway of his own, or else to the usual one of that service. Nothing for Anthropic."""
        t = self.table("brain", "key " + key, "?") if key in KEYS else {}
        return t.get("address", "https://api.openai.com/v1").rstrip("/") if t.get("maker") == "openai" else ""

    def list(self, id):
        """The models behind a key, when he is about to choose one. This costs nothing."""
        key = id.removeprefix("key ")
        if os.environ.get(key) and (at := self.at_key(key)) and (key, at) not in self.lists:
            self.lists[key, at] = sorted(models(at, key, 10) or [])
            self.show()

    def sample(self, name):
        """How one of Windows' voices sounds. The page plays it."""
        self.server.push(t="sample", wav=base64.b64encode(speech.Engine(name).wav(SOUNDS)).decode())

    # ---- changing ---------------------------------------------------------
    def table(self, role, id, model=""):
        """The [brain] or [thinker] table for a row on the page. What he had set for it before is still right, except for another model."""
        kind, _, rest = id.partition(" ")
        out = dict(self.known.get(id) or next((dict(t) for n, t in self.said().items() if n in ("brain", "thinker") and t.get("use") in parts.BRAINS and source(parts.mind(dict(t), 0, parts.FILE)) == id), {}))
        if kind == "key" and not out and rest not in KEYS:       # never the value of just any variable
            raise No("There is no such choice.")
        if role == "thinker":                   # its own usual model for hard questions, and it may think
            out = {k: v for k, v in out.items() if (k, v) != ("effort", "none") and (k != "model" or kind == "at" or out.get("maker") == "openai")}
        if model and model != out.get("model") and copy_of(model) != out.get("model"):
            out = {k: v for k, v in out.items() if k in ("address", "key", "maker", "context")} | dict(model=model)
        if kind in ("claude", "chatgpt"):
            return dict(out, use=kind)
        if kind == "at":
            if not out.get("model"):
                raise No("Choose a model first.")
            return dict(dict(context=ROOM), **dict(out, use="local", address=rest))
        if kind == "key":
            out = dict(use="api", key=rest, **{**KEYS.get(rest, ("", {}))[1], **{k: v for k, v in out.items() if k not in ("use", "key")}})
            if not out.get("model") and out.get("maker") == "openai":
                raise No("Type which model to use first.")
            return out
        raise No("There is no such choice.")

    def change(self, do, d):
        what, id = str(d.get("what")), str(d.get("id") or "")
        waited = False
        if what in ("voice", "ears") and do == "use":           # those are part of a call. The newest wish counts
            self.wish[what], s = d, self.server.session
            if waited := bool(s and s.state == "live"):
                self.show(note="Changes when this call ends", at=what)
            while self.server.session and self.server.session.state == "live" and self.wish[what] is d and not self.server.closed.is_set():
                time.sleep(.3)
            if self.wish[what] is not d:
                return
        if not self.one.acquire(blocking=waited):           # another voice and other ears, both chosen during the call: one after the other
            return self.show(note="One moment, the last change is still being made", at=what)
        mark, of = f"{what} {id}", [str(d.get(x) or "") for x in ("model", "speaker")]
        try:
            self.tried.pop(mark, None)
            self.halt.clear()
            self.doing = dict(what=what, id=id, say="Trying it" if what in ("brain", "thinker") or id.startswith("at ") else "Getting it ready")
            self.show()
            if do == "address":
                return self.serve(what, id) if what in ("ears", "voice") else self.address(id)
            got = getattr(self, "to_" + dict(brain="mind", thinker="mind", voice="voice", ears="ears", addons="addons")[what])(d, do == "try")
            if got:
                self.tried[mark] = dict(got, of=of)
        except Exception as e:
            self.tried[mark] = dict(wrong=why(e), of=of)
            s = self.server.session
            s and s.log("note", text=f"settings, {mark}: {e!r}"[:300])
        finally:
            self.doing = None
            self.one.release()
            self.show(last=self.tried.get(mark, {}))

    def address(self, typed):
        """A model server on another PC. It is looked at, and then it is a row like the others."""
        address = base(typed)
        have = models(address)
        if have is None:
            raise No(f"Nothing answers at {address}")
        if not self.found:
            self.look()
        self.found["places"].setdefault(address, "")
        self.found[address] = have

    def serve(self, what, typed):
        """A speech server, by its address. What it can do shows when it is tried."""
        address = base(typed)
        has = nearby.offers(address)
        if has is None:
            raise No(f"Nothing answers at {address}")
        self.offers[address], self.at[what] = has, [address, *(a for a in self.at[what] if a != address)]

    def tried_out(self, what, d, only_try):
        """[ears] or [voice] for his speech server, after it has done one real sentence. Gives (the table, what came of it)."""
        said = dict(self.said().get(what, {}))
        address = str(d["id"]).removeprefix("at ")
        if not parts.web(address):
            raise No("There is no such choice.")
        put = {k: "".join(c for c in str(d.get(k) or "") if c.isprintable()).strip()[:200] for k in ("model", "speaker")[:1 + (what == "voice")]}
        table = {k: v for k, v in {**said, "address": address, **put}.items() if v != ""}
        got = (hearing if what == "ears" else talking)(table, self.halt)
        if wav := got.pop("wav", None):
            if only_try:
                self.server.push(t="sample", wav=base64.b64encode(wav).decode())
        self.offers[address] = self.offers.get(address) or {}      # it runs, whatever was there when the page last looked
        if not only_try:
            self.tried[f"{what} at {address}"] = got
            self.say("Getting it ready")
        return table, got

    def to_mind(self, d, only_try):
        role, id = d["what"], str(d.get("id"))
        said = self.said()
        if role == "thinker" and id == "same":
            said.pop("thinker", None)
            return self.put(said)
        m = self.table(role, id, str(d.get("model") or "").strip()[:200])
        if m["use"] == "local" and not only_try:
            m = fitted(m)
        r = trial(role, parts.mind(dict(m), int(role == "thinker"), parts.FILE), self.halt)
        if only_try:
            return r
        self.tried[f"{role} {id}"] = r           # what it said can be read while the rest starts
        self.say("Getting it ready" + ". The first time takes longest" * (m["use"] == "local"))
        said[role] = m
        self.put(said)
        return r

    def to_voice(self, d, only_try):
        id, name, got = str(d.get("id")), str(d.get("name") or ""), None
        said = self.said()
        if id.startswith("at "):                # it is still this PC that listens and decides when to talk, so everything else is as with its own voice
            voice, got = self.tried_out("voice", d, only_try)
            if only_try:
                return got
            if voice.get("engine") != "server":
                self.engine = voice.get("engine")
            id, voice = "local", dict(voice, use="local", engine="server")
        else:
            voice = dict(said.get("voice", {}), use=id)
            if id == "local" and voice.get("engine") == "server":
                del voice["engine"]             # the address stays, so going back is one click
                if self.engine:
                    voice["engine"] = self.engine
        if name:
            voice["name"] = name
        said["voice"] = voice
        if id == "local" and said.get("ears", {}).get("use") == "off":
            said["ears"] = dict(said["ears"], use="auto")           # then it is all it has
        self.put(said)
        return got

    def to_ears(self, d, only_try):
        said, id, got = self.said(), str(d.get("id")), None
        ears = said.get("ears", {})
        if id.startswith("at "):
            ears, got = self.tried_out("ears", d, only_try)
            if only_try:
                return got
            id = "server"
        said["ears"] = dict(ears, use=id)
        self.put(said)
        return got

    def to_addons(self, d, _):
        id, on, said = str(d.get("id")), d.get("on") is True, self.said()
        a = dict(said.get("addons", {}))
        if id in ADDONS:
            out = a.get("leave_out", []) + ([n for n in ADDONS if n not in a["use"] and n != "privacy"] if a.get("use") else [])       # that one is there unless he leaves it out himself
            a.pop("use", None)
            a["leave_out"] = [n for n in ADDONS if n in out and n != id or n == id and not on]
        else:
            if on:
                folder = extras.find(id)
                now = extras.prints(folder)
                extras.manifest(folder)
                if "seal" in d and d["seal"] != seal(now):
                    raise No(f"{id} changed while you were looking at it. Read again what it may do")
                extras.switch(self.server.data, id, now)
                if self.server.session:         # so that it is tried again, also when it did not start before
                    self.server.session.host.failed.pop(id, None)
            a["extra"] = [n for n in a.get("extra", []) if n != id] + [id] * on
        said["addons"] = {k: v for k, v in a.items() if v}
        self.put(said)

    def say(self, text):
        self.doing = dict(self.doing or {}, say=text)
        self.show()

    def put(self, said):
        """In force, now and at the next start."""
        if self.starts.locked():
            self.say("Takes over once TerpPilot has started")
        with self.starts:
            self.replace(parts.read(said=said), said)
        again, self.server.stuck = self.server.stuck, None
        if again:
            threading.Thread(target=again, daemon=True).start()

    def replace(self, new, said):
        old, was, server = parts.shown(), self.said(), self.server
        s = server.session
        swap, undo = refit(s, new, self.halt) if s else (lambda: None, lambda: None)
        try:
            before = parts.FILE.read_text("utf-8-sig") if parts.FILE.is_file() else ""
            if before and (raw() is None or not before.startswith(OURS)):        # what he wrote himself is never the one that is lost
                shutil.copyfile(parts.FILE, parts.FILE.with_name("setup.before.toml"))
            pc.keep(parts.FILE, edited(before, said))
        except (OSError, pc.Trouble) as e:
            undo()
            raise No(f"The choice could not be kept: {getattr(e, 'strerror', None) or e}")
        for t in (was.get("brain"), said.get("thinker"), said.get("brain")):
            if t and t.get("use"):
                self.known[source(parts.mind(dict(t), 0, parts.FILE))] = t
        try:
            pc.keep(self.file, json.dumps(self.known, indent=1, ensure_ascii=False))
        except pc.Trouble:
            pass                                # only a convenience
        parts.NOW = new
        if s and s.active:
            self.say("Takes over when this request is done")
        swap()
        if s and old["voice"] != new["voice"]:
            server.push(t="ready", voices=VOICES, voice=new["voice"]["use"], learned=server.learned)
