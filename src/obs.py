"""OBS over its own remote control, obs-websocket 5, which is part of OBS since version 28: scenes, sources, his microphone, the replay buffer, recording, the stream.

It works while OBS is minimised or in the tray. The websocket is spoken by hand: the little of it that OBS needs is less than a package.
The password lies in data/obs.key, where the settings page puts it. OBS is sent proof that it is known, never the password itself, and no log, card or model sees it.
Nothing is ever toggled and no order goes out twice: each says how it should be, and is read back. Starting and ending a stream always asks.
"""
import base64
import collections
import ctypes
import hashlib
import json
import os
import re
import select
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

import media
import pc
import plain
import privacy
import stage
import system
import undo
import words
from pilot import No
from pc import Trouble

PORT, OUTPUTS = 4455, 64                    # where OBS listens unless he changed it; which events it sends: only those about the stream, recordings and replays
QUESTION, ORDER = 1.5, 6                    # seconds until it counts as hung. Questions come before his first action, and OBS answers those at once
WHERE = "In OBS: Tools, WebSocket Server Settings"
OFF = f"OBS does not let me in yet. {WHERE}, tick Enable WebSocket server. Then ask again"
LOCKED = f"OBS wants its password. {WHERE}, Show Connect Info. Paste it into my settings, under OBS"
WRONG = f"OBS does not take the password I have. {WHERE}, Show Connect Info. Paste it into my settings"
NO_REPLAY = "OBS keeps no replay. In OBS: Settings, Output, Replay Buffer, tick Enable. Then say start the replay buffer"


def proof(password, salt, challenge):
    """That the password is known, without saying it. As the protocol has it."""
    mix = lambda a, b: base64.b64encode(hashlib.sha256((a + b).encode()).digest()).decode()
    return mix(mix(password, salt), challenge)


class Locked(Trouble):
    """OBS wants a password, or another one."""


class Refused(Trouble):
    """OBS said no to an order. code: why, as the protocol numbers it."""

    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


class Closed(OSError):
    """OBS ended the connection. code: why."""

    def __init__(self, code=0):
        super().__init__(f"closed: {code}")
        self.code = code


class Wire:
    """One connection to OBS. It stays open, because OBS can show a notice for every new one."""

    def __init__(self, port, password, knock=.4):
        self.port, self.password, self.count, self.rest, self.events, self.lock = port, password, 0, b"", collections.deque(maxlen=60), threading.Lock()
        try:
            self.s = socket.create_connection(("127.0.0.1", port), knock)      # on the same PC it answers at once. A closed port takes Windows two seconds
        except OSError:
            raise Trouble(OFF)
        try:
            self.s.settimeout(QUESTION)
            self.greet()
        except (OSError, ValueError, LookupError, TypeError, AttributeError) as e:
            self.close()
            if getattr(e, "code", 0) == 4009:
                raise Locked(WRONG)
            raise Trouble(f"something answers at port {port}, but not the way OBS does")
        except Trouble:
            self.close()
            raise

    def greet(self):
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        while b"\r\n\r\n" not in self.rest:
            if len(self.rest) > 1 << 14:
                raise ValueError("no websocket")
            self.more()
        head, self.rest = self.rest.split(b"\r\n\r\n", 1)
        want = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        if b" 101 " not in head.split(b"\r\n")[0] or want not in head:
            raise ValueError("no websocket")
        asks = self.read()["d"].get("authentication")
        if asks and not self.password:
            raise Locked(LOCKED)
        self.send(1, dict(rpcVersion=1, eventSubscriptions=OUTPUTS, **(dict(authentication=proof(self.password, asks["salt"], asks["challenge"])) if asks else {})))
        if self.read()["op"] != 2:
            raise ValueError("not let in")

    # ---- the websocket ----------------------------------------------------------
    def more(self):
        piece = self.s.recv(1 << 16)
        if not piece:
            raise Closed()
        self.rest += piece

    def take(self, n):
        while len(self.rest) < n:
            self.more()
        out, self.rest = self.rest[:n], self.rest[n:]
        return out

    def frame(self, kind, data):
        mask, n = os.urandom(4), len(data)
        size = bytes([128 | n]) if n < 126 else b"\xfe" + struct.pack(">H", n) if n < 1 << 16 else b"\xff" + struct.pack(">Q", n)
        self.s.sendall(bytes([128 | kind]) + size + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def send(self, op, d):
        self.frame(1, json.dumps(dict(op=op, d=d)).encode())

    def read(self):
        """The next message, whole."""
        whole = b""
        while True:
            a, b = self.take(2)
            n = struct.unpack(">H", self.take(2))[0] if b == 126 else struct.unpack(">Q", self.take(8))[0] if b == 127 else b
            if b > 127 or n + len(whole) > 1 << 25:
                raise ValueError("not a message from OBS")
            data, kind = self.take(n), a & 15
            if kind == 8:
                raise Closed(struct.unpack(">H", data[:2])[0] if n > 1 else 0)
            if kind == 9:
                self.frame(10, data)
            elif kind < 3:
                whole += data
                if a & 128:
                    return json.loads(whole)

    def alive(self):
        """Is it still open? What OBS told meanwhile is read on the way."""
        with self.lock:
            try:
                while self.rest or select.select([self.s], [], [], 0)[0]:
                    self.keep(self.read())
                return True
            except (OSError, ValueError):
                self.close()
                return False

    def keep(self, m):
        if m.get("op") == 5:
            self.events.append(m["d"])

    def ask(self, what, **data):
        """One order or question, and what OBS answers. If it breaks off nobody knows whether it was done, so it is never sent again here."""
        with self.lock:
            self.count += 1
            try:
                self.s.settimeout(QUESTION if what.startswith("Get") else ORDER)
                self.send(6, dict(requestType=what, requestId=str(self.count), requestData=data))
                while True:
                    m = self.read()
                    if m.get("op") == 7 and m["d"]["requestId"] == str(self.count):
                        break
                    self.keep(m)
            except (OSError, ValueError, LookupError, TypeError):
                self.close()
                raise Trouble("OBS stopped answering. Look there before you ask again")
        how = m["d"]["requestStatus"]
        if not how["result"]:
            raise Refused(how["code"], f"OBS says no: {str(how.get('comment') or how['code'])[:90]}")
        return m["d"].get("responseData") or {}

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


def there():
    """Is OBS running, also in the tray?"""
    return any(p[1].casefold() in ("obs64.exe", "obs32.exe") for p in system.procs())


def game():
    """The name of what fills a whole screen: that is what a clip is of."""
    if not (film := stage.film()):
        return ""
    title = ctypes.create_unicode_buffer(200)
    ctypes.windll.user32.GetWindowTextW(ctypes.c_void_p(film[0]), title, 200)
    return "" if privacy.names.hides(title=title.value) else " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f™®©]+', " ", title.value).split())[:60].strip(". ")


flat = lambda x: " ".join(words.clean(str(x)))
CAM = re.compile(r"(?:the |my )?(?:web|face)? ?cam(?:era)?")
CAMERA = re.compile(r"\b(?:web|face)?cam(?:era)?\b")
LOOSE = {"the", "my", "scene", "screen", "source", "camera", "one", "obs", "a"}


def find(want, names, what):
    """The one he means. Between two that fit it never guesses."""
    names, w = list(dict.fromkeys(names)), flat(want)
    core = " ".join(x for x in w.split() if x not in LOOSE)
    joined, first = core.replace(" ", ""), lambda x: "".join(y[0] for y in x.split())
    for fits in (lambda n: n == want, lambda n: flat(n) == w, lambda n: core and flat(n) in (core, "the " + core, "my " + core), lambda n: joined and flat(n).replace(" ", "") == joined,
                 lambda n: len(joined) > 1 and (first(flat(n)) == joined or " " in core and flat(n) == first(core)),        # "BRB" and "Be right back"
                 lambda n: core and set(core.split()) <= set(flat(n).split())):
        if hits := [n for n in names if (flat(n) or n == want) and fits(n)]:
            if len(hits) > 1:
                raise Trouble(f"more than one {what} fits: {system.listed(hits[:4])}. Which one?")
            return hits[0]
    raise Trouble(f"OBS has no {what} called {str(want)[:30]}" + (f". There is {system.listed(names[:5])}" + (f" and {len(names) - 5} more" if len(names) > 5 else "") if names else ""))


IN = r"(?: (?:in|on|with) (?:obs|(?:the |my )?stream))"
MIC = r"(?:mic|mike|microphone)"
WHAT = r"(?:the |my |our )?"
SCENE = re.compile(rf"(?:(?:switch|change|go|cut|jump|swap|move)(?: me| us| it| over| back| obs)* to|show|put on|bring up|use) {WHAT}(.+?) scene{IN}?|(?:switch|change|set|cut) {WHAT}(?:obs )?scene to {WHAT}(.+?){IN}?|"
                   rf"(?:switch|change|cut)(?: over| obs)? to {WHAT}(.+?) in obs")
MUTE = re.compile(rf"(un)?mute {WHAT}(.+?){IN}|turn {WHAT}(.+?) (off|on){IN}")
SOURCE = re.compile(rf"(show|hide|turn on|turn off|take off) {WHAT}(.+?)(?:{IN}| from (?:obs|{WHAT}stream))")
CLIP = re.compile(r"clip (?:that|this|it)(?P<tall>(?: and)?(?: make it)?(?: for)? (?:a )?(?:vertical|shorts?|youtube shorts|tiktok|reels))?(?P<subs>(?: and)?(?: with| add| put)?(?: small)? (?:subtitles|captions)(?: on(?: it)?)?)?|"
                  r"save (?:the |that |a |my )?(?:instant )?replay(?: buffer)?")
REPLAY = re.compile(r"(start|turn on|stop|turn off) (?:the |my |a )?(?:obs )?(?:instant )?replays?(?: buffer)?(?: in obs)?")
LIVE = re.compile(rf"(start|begin) {WHAT}(?:a )?(?:live ?)?stream(?:ing)?(?: (?:in|on|with) obs)?|go live(?: (?:in|on|with) obs| now)?|(?:stop|end|finish) {WHAT}(?:live ?)?stream(?:ing)?(?: (?:in|on|with) obs)?")
DROPS = r"(?:(?:how many|any) (?:dropped frames|frames (?:did i drop|have i dropped|am i dropping)))"
HOW = re.compile(rf"(?:(?:am i|are we) (?:still )?(?:live|streaming|recording|on air)|is {WHAT}stream (?:still )?(?:live|up|on|running|okay|ok|fine|good)|how(?:'s| is) {WHAT}stream(?: (?:doing|going|running|holding up))?|{DROPS}|"
                 rf"how long have (?:i|we) been (?:live|streaming|recording)|(?:what|which) scene(?: am i on| is on| is live| are we on|s do i have|s are there)|(?:what(?:'s| is) )?(?:the )?obs status)(?: right now| now| yet| in obs)*(?: and {DROPS})?")
ABOUT = re.compile(r"(?i)\b(?:obs|(?:live)?stream\w*|s[cz][eè]ne\w*|(?:es)?cenas?|live|clip\w*|replay\w*|mic|mi[ck]ro\w*|record\w*|webcam|camera|overlay|brb|frames)\b")
CLEAR = dict(scene=r"\b(?:s[cz][eè]ne\w*|(?:es)?cena|obs|(?:live)?stream\w*|switch|change|cut|go|show|put)\b", source=r"\b(?:show|hide|turn|take|put|obs|(?:live)?stream\w*)\b", mute=r"\b(?:un)?mute|\bmi[ck]|\bturn\b|\b(?:silent|quiet)\b", unmute=r"\bunmute|\b(?:turn|switch|put|bring|get)\b.*\b(?:on|back)\b",
             **{"mic on": r"^unmute(?: it| that)?$|\bunmute (?:me|myself)\b|\bunmute(?: \w+){0,3} mi[ck]|\b(?:turn|switch|put|bring|get)\b(?: \w+){0,3} mi[ck]\w*(?: \w+){0,2} (?:on|back)\b|\b(?:turn|switch|put)(?: back)? on(?: \w+){0,3} mi[ck]"},
             replay=r"\breplay|\bclip|\bbuffer\b", clip=r"\bclip|\breplay|\bsave\b")


class Obs:
    DO, PAGE = {"obs"}, ("obs",)
    PROMPT = ""                                 # every request would carry it. around() gives the steps, when OBS is open and he talks about it
    STEPS = '''OBS is open. These steps work in the background, so never click in its window for them:
{"do":"obs","act":"scene","to":"BRB"}  or "to":"previous"
{"do":"obs","act":"source","name":"Webcam","to":"hide"}  or show, in the scene that is on
{"do":"obs","act":"mute"}  his microphone, in OBS only, or "name": another sound. "unmute" the same
{"do":"obs","act":"clip"}  saves what just happened; "vertical":true, "subtitles":true make a short of it as well
{"do":"obs","act":"replay","to":"start"}  the replay buffer, or stop
{"do":"obs","act":"stream","to":"start"}  or stop; it asks him itself
{"do":"obs","act":"status"}  live or not, how long, dropped frames, the scene; then look'''

    def __init__(self, host):
        self.host, self.on, self.lock, self.file, self.halt = host, None, threading.RLock(), Path(host.data) / "obs.key", False
        self.before, self.mine, self.shut, self.seen = "", (), 0, (0, False)          # the scene before; the microphones it muted; when OBS did not let it in; when it looked whether OBS runs, and what it saw

    # ---- the way in -------------------------------------------------------------
    def key(self):
        """Port and password. Read each time, so that a new one, or none, counts at once."""
        try:
            d = json.loads(self.file.read_text("utf-8"))
            port, password = int(d.get("port") or PORT), str(d.get("password") or "")
            if len(password) > 3:
                privacy.typed.add(password)     # so that no line of a log can repeat it
            return port, password
        except (OSError, ValueError, TypeError, AttributeError):
            return PORT, ""

    def there(self):
        if self.on or time.time() - self.seen[0] > 4:
            self.seen = time.time(), bool(self.on and self.on.alive()) or there()
        return self.seen[1] and not privacy.names.hides(app="obs64.exe")

    def wire(self, knock=.4):
        with self.lock:
            key = self.key()
            if self.on and ((self.on.port, self.on.password) != key or not self.on.alive()):
                self.on.close()
                self.on = None
            if privacy.names.hides(app="obs64.exe"):
                raise Trouble("OBS is on your list of apps that I leave alone")
            if not self.on:
                if not there():
                    raise Trouble("OBS is not open")
                self.on, self.shut = Wire(*key, knock), 0
            return self.on

    def reach(self):
        """The connection if there is one to be had right now, for places that must not wait or complain."""
        if time.time() - self.shut < 60 or not self.there():
            return None
        try:
            return self.wire(.1)
        except Trouble:
            self.shut = time.time()
            return None

    def hung(self, w):
        """It did not answer a question in time: for a minute nobody waits for it again before his first action."""
        if w and w.s.fileno() < 0:
            self.shut = time.time()

    def serve(self, step, window=None):
        do = getattr(self, "do_" + str(step.get("act") or "").casefold(), None)
        if not do:
            raise Trouble(f"there is no {step.get('act')!r} for obs")
        self.halt = False
        try:
            return do(step)
        except Locked:
            self.host.shell("open-panel", page="settings")          # the box for it is there
            raise

    def allowed(self, how, what, name=""):
        """What he asks for right now is clear, also about which one, or he says yes: a page or a file can ask for it as well, and then everybody sees or hears it.
        What he said a while ago does not count."""
        said = self.host.terppilot.wish()
        his, name = flat(said), " ".join(x for x in flat(name).split() if x not in ("scene", "screen", "source", "obs")) or flat(name)
        odd, short, whole = words.strange(name, said), "".join(x[0] for x in name.split()), name.replace(" ", "")
        near = lambda a, b: min(len(a), len(b)) > 3 and len(os.path.commonprefix((a, b))) >= min(len(a), len(b)) - 1        # "the game" is the scene "Gaming"
        named = (not name or len(odd[0]) < odd[1] or f" {name} " in f" {his} " or len(whole) > 4 and whole in his.replace(" ", "") or any(near(a, b) for a in name.split() if a not in words.SMALL for b in his.split())
                 or len(short) > 1 and (short in his.split() or " ".join(short) in his) or CAMERA.search(name) and CAMERA.search(his))
        if not (named and re.search(CLEAR[how], his)) and not self.host.approve(what):
            raise No("you said no")

    def until(self, test, wait):
        end = time.perf_counter() + wait
        while not (ok := test()) and time.perf_counter() < end and not self.halt:
            time.sleep(.04)
        return ok

    # ---- scenes and sources -----------------------------------------------------
    @staticmethod
    def scenes(w):
        """Their names from the top of his list down, and which is on."""
        d = w.ask("GetSceneList")
        return [s["sceneName"] for s in sorted(d.get("scenes") or [], key=lambda s: -s.get("sceneIndex", 0))], d.get("currentProgramSceneName") or ""

    def do_scene(self, step):
        w = self.wire()
        names, was = self.scenes(w)
        want = str(step.get("to") or step.get("name") or "")
        if back := flat(want) in ("previous", "last") and not any(flat(n) == flat(want) for n in names):
            if self.before not in names:
                raise Trouble("I have not switched scenes yet, so I know of none before this one")
            want = self.before
        to = step["to"] = find(want, names, "scene")
        if to == was:
            undo.note(self.host, "other", "", undo.gone("That scene was on before you asked."))
            return f"{to} is on already."
        self.allowed("scene", f"Switch OBS to {to}", "" if back else to)
        read, put = lambda: self.scenes(self.wire())[1], lambda name: self.wire().ask("SetCurrentProgramScene", sceneName=name)
        put(to)
        if not self.until(lambda: read() == to, 5):
            raise Trouble(f"OBS did not switch to {to}")
        self.before = was
        undo.setting(self.host, "other", "the scene in OBS", was, read, put, now=to)

    @staticmethod
    def items(w, scene):
        """What is in a scene, also inside its groups: [(name, the scene or group it sits in, number, shown, is it a camera)]."""
        out = []
        for i in w.ask("GetSceneItemList", sceneName=scene).get("sceneItems") or []:
            out.append((i["sourceName"], scene, i["sceneItemId"], i["sceneItemEnabled"], i.get("inputKind") == "dshow_input"))
            if i.get("isGroup"):
                out += [(x["sourceName"], i["sourceName"], x["sceneItemId"], x["sceneItemEnabled"], x.get("inputKind") == "dshow_input") for x in w.ask("GetGroupSceneItemList", sceneName=i["sourceName"]).get("sceneItems") or []]
        return out

    @staticmethod
    def source(want, every, scene):
        """OBS itself calls a webcam "Video Capture Device", and he says webcam."""
        names, cams = [x[0] for x in every], {x[0] for x in every if x[4]}
        if CAM.fullmatch(flat(want)) and len(cams) == 1 and not any(CAM.fullmatch(flat(n)) for n in names):
            return cams.pop()
        return find(want, names, f"source in {scene}")

    def do_source(self, step):
        w, to = self.wire(), str(step.get("to") or "").casefold()
        if to not in ("show", "hide"):
            raise Trouble("say show or hide")
        scene = self.scenes(w)[1]
        every = self.items(w, scene)
        name = step["name"] = self.source(step.get("name") or "", every, scene)
        mine, on = [x for x in every if x[0] == name], to == "show"         # the same source can be in there twice
        was = tuple(x[3] for x in mine)
        if all(x == on for x in was):
            undo.note(self.host, "other", "", undo.gone("That was like this before you asked."))
            return f"{name} is {'showing' if on else 'hidden'} already."
        self.allowed("source", f"{to.capitalize()} {name} in OBS", "webcam" if {x[0] for x in every if x[4]} == {name} and CAMERA.search(flat(self.host.terppilot.wish())) else name)
        read = lambda: tuple(self.wire().ask("GetSceneItemEnabled", sceneName=x[1], sceneItemId=x[2])["sceneItemEnabled"] for x in mine)

        def put(states):
            for x, s in zip(mine, states):
                self.wire().ask("SetSceneItemEnabled", sceneName=x[1], sceneItemId=x[2], sceneItemEnabled=s)
        put([on] * len(mine))
        if not self.until(lambda: all(x == on for x in read()), 2):
            raise Trouble(f"OBS did not {to} {name}")
        undo.setting(self.host, "other", f"{name} in OBS", was, read, put)

    # ---- sound --------------------------------------------------------------------
    @staticmethod
    def inputs(w, kind=""):
        return [i["inputName"] for i in w.ask("GetInputList").get("inputs") or [] if str(i.get("inputKind")).startswith(kind)]

    def mics(self, w):
        """Everything that hears him: the ones in the audio settings and those he added as a source. Muting must not leave one open."""
        d = w.ask("GetSpecialInputs")
        return list(dict.fromkeys([d[f"mic{n}"] for n in range(1, 5) if d.get(f"mic{n}")] + self.inputs(w, "wasapi_input_capture")))

    def muted(self, name):
        return self.wire().ask("GetInputMute", inputName=name)["inputMuted"]

    def do_mute(self, step, on=True):
        w, name = self.wire(), str(step.get("name") or "")
        mics, his = self.mics(w), not name or re.fullmatch(rf"{WHAT}{MIC}", flat(name))
        if his and not mics:
            raise Trouble("OBS has no microphone")
        names = mics if his else [find(name, self.inputs(w), "sound")]
        change = [n for n in names if self.muted(n) != on]
        if his and not on and len(change) > 1:      # only those it muted itself
            change = [n for n in change if n in self.mine]
            if not change:
                raise Trouble(f"more than one microphone is muted: {system.listed(names[:4])}. Say which one")
        what = step["name"] = "your microphone" if his else names[0]
        if not change:
            undo.note(self.host, "other", "", undo.gone("That was like this before you asked."))
            return f"{undo.big(what)} is {'muted' if on else 'on'} in OBS already."
        self.allowed("mute" if on else "mic on" if his else "unmute", f"{'Mute' if on else 'Unmute'} {what} in OBS", "" if his else what)
        read = lambda: tuple(self.muted(n) for n in change)

        def put(states):
            for n, s in zip(change, states):
                self.wire().ask("SetInputMute", inputName=n, inputMuted=s)
        put([on] * len(change))
        if not self.until(lambda: set(read()) == {on}, 2):
            raise Trouble(f"OBS did not {'mute' if on else 'unmute'} {what}")
        if his:
            self.mine = tuple(change) if on else ()
        undo.setting(self.host, "other", f"{what} in OBS", (not on,) * len(change), read, put)

    def do_unmute(self, step):
        return self.do_mute(step, False)

    # ---- the replay buffer --------------------------------------------------------
    @staticmethod
    def replays(w):
        """Does OBS keep the last moments right now?"""
        try:
            return w.ask("GetReplayBufferStatus")["outputActive"]
        except Refused as e:
            raise Trouble(NO_REPLAY) if e.code == 604 else e

    def do_replay(self, step):
        w, on = self.wire(), str(step.get("to") or "start").casefold() != "stop"
        if self.replays(w) == on:
            undo.note(self.host, "other", "", undo.gone("That was like this before you asked."))
            return f"The replay buffer is {'running' if on else 'off'} already."
        self.allowed("replay", f"{'Start' if on else 'Stop'} the replay buffer in OBS")
        w.ask("StartReplayBuffer" if on else "StopReplayBuffer")
        if not self.until(lambda: self.replays(w) == on, 6):
            raise Trouble("OBS did not do it; look at its window, it may be asking something")

    def do_clip(self, step):
        w = self.wire()
        if not self.replays(w):
            raise Trouble("OBS was not keeping the last moments. Say start the replay buffer, and from then on clip that works")
        self.allowed("clip", "Save the last moments of your screen as a clip")
        name = game()
        w.events.clear()
        w.ask("SaveReplayBuffer")

        def saved():
            open_ = w.alive()
            path = next((e["eventData"]["savedReplayPath"] for e in w.events if e.get("eventType") == "ReplayBufferSaved"), None)
            if not path and not open_:
                raise Trouble("OBS went away while it saved the clip. Look in its folder")
            return path
        path = Path(self.until(saved, 25) or "")
        if not path.is_file():
            raise Trouble("you stopped me; OBS may have saved the clip all the same" if self.halt else "OBS took the order, but I see no new clip. Look in its folder")
        if name and path.suffix.casefold() == ".mp4":       # any other kind OBS may be turning into an mp4 right now
            try:
                new = media.free(path.with_name(f"{name} {time.strftime('%Y-%m-%d %H-%M-%S')}.mp4"))
                os.rename(path, new)
                path = new
            except OSError:                     # somebody has it open. It has a name already
                pass
        undo.made(self.host, path, "the clip")
        self.found(path)
        try:
            long = f"the last {media.spoken(round(media.probe(path)['seconds']))}"
        except (OSError, subprocess.SubprocessError, Trouble):      # no ffmpeg on this PC, and the clip is there all the same
            long = "that"
        said, more = f"Clipped {long}: {path.name}.", {k: True for k in ("vertical", "subtitles") if step.get(k)}
        if more:
            try:
                if not (cutter := getattr(self.host, "media", None)):
                    raise Trouble("the part that edits videos is switched off")
                said += f" {cutter.serve(dict(act='edit', file=str(path), **more))}, " + ("vertical" if "vertical" in more else "") + " and " * (len(more) > 1) + ("with subtitles" if "subtitles" in more else "") + "."
            except Trouble as e:
                said += f" But only that, because {plain.why(e)}."
        step["came"] = said
        return None if step.get("more") else said           # told() says it then, and "... and make it vertical" goes on

    def found(self, path):
        """So that "it" means this one: open it, make it vertical, how long is it."""
        if cutter := getattr(self.host, "media", None):
            cutter.last = time.time(), str(path)
        if files := getattr(self.host, "system", None):
            files.found, files.fresh = [str(path)], time.time()
            files.files.dirty.add(str(path.parent))

    # ---- recording: system.py asks here first ---------------------------------------
    def known(self):
        """Is there a way in that he has set up? Without one, recording goes over the button in the window of OBS."""
        return (self.on is not None or self.file.exists()) and self.reach() is not None

    def record(self, to):
        w, self.halt = self.wire(), False
        state, on = lambda: w.ask("GetRecordStatus"), to == "start"
        now = state()
        if to in ("start", "stop"):
            if now["outputActive"] == on:
                undo.note(self.host, "other", "", undo.gone("The recording was like that before you asked, so I leave it."))
                return "It is already recording." if on else "It is not recording."
            path = w.ask("StartRecord" if on else "StopRecord").get("outputPath")
            if not self.until(lambda: state()["outputActive"] == on, 10):
                raise Trouble("OBS did not " + to + " recording; look at its window, it may be asking something")

            def back():
                if not self.wire().ask("GetRecordStatus")["outputActive"]:
                    raise undo.Gone("The recording is stopped already.")
                self.record("stop")
            undo.note(self.host, "other", *(("Stopped the recording.", back) if on else ("I stopped the recording. It cannot go on where it was; say start recording for a new one.",)))
            if not on and path and Path(path).is_file():
                self.found(Path(path))
                return f"Stopped. The recording is {Path(path).name}, {system.size(Path(path).stat().st_size)}."
            return None
        if not now["outputActive"]:
            raise Trouble("OBS is not recording")
        read = lambda: self.wire().ask("GetRecordStatus")["outputPaused"]
        put = lambda still: self.wire().ask("PauseRecord" if still else "ResumeRecord")
        if now["outputPaused"] != (to == "pause"):
            try:
                put(to == "pause")
            except Refused:
                raise Trouble("OBS offers no pause with its current recording settings")
            if not self.until(lambda: read() == (to == "pause"), 3):
                raise Trouble("OBS did not " + to)
        undo.setting(self.host, "other", "the pause of the recording", now["outputPaused"], read, put, now=to == "pause")

    # ---- the stream -----------------------------------------------------------------
    def air(self, w):
        """What everybody would see and hear, for the question."""
        mics = self.mics(w)
        return f"Scene: {self.scenes(w)[1]}. Microphone " + ("not set up" if not mics else "muted" if all(map(self.muted, mics)) else "on")

    def do_stream(self, step):
        w, on = self.wire(), str(step.get("to") or "").casefold()
        if on not in ("start", "stop"):
            raise Trouble("say start or stop")
        on, state = on == "start", lambda: w.ask("GetStreamStatus")
        now = state()
        if now["outputActive"] == on:
            undo.note(self.host, "other", "", undo.gone("That was like this before you asked."))
            return "You are live already." if on else "You are not live."
        shown = self.air(w) if on else f"You have been live for {self.long(now)}"
        if not self.host.approve("Go live in OBS" if on else "End the stream in OBS", shown):       # always, whatever he said
            raise No("you said no")
        w = self.wire()
        if on and self.air(w) != shown:
            raise Trouble("the scene or the microphone changed while I asked, so I did not go live. Ask me again")
        if state()["outputActive"] != on:
            w.events.clear()
            w.ask("StartStream" if on else "StopStream")
            failed = lambda: on and any(e.get("eventType") == "StreamStateChanged" and str(e["eventData"].get("outputState")).endswith("_STOPPED") for e in w.events)
            self.until(lambda: state()["outputActive"] == on or failed(), 25)
            if state()["outputActive"] != on:
                raise Trouble("OBS has the order, but you are not live yet; its window says why" if on else "OBS is still ending the stream; look at its window")
        undo.note(self.host, "other", "You are live. Say end the stream, and I ask you first." if on else "I ended the stream. Say go live for a new one.")
        return "You are live." if on else "The stream has ended."

    @staticmethod
    def long(d):
        return media.spoken(max(1, round((d.get("outputDuration") or 0) / 1000)))

    def do_status(self, step):
        w = self.wire()
        live, rec, (names, scene) = w.ask("GetStreamStatus"), w.ask("GetRecordStatus"), self.scenes(w)
        out, lost, every = [], live.get("outputSkippedFrames") or 0, live.get("outputTotalFrames") or 0
        if live["outputActive"]:
            out.append(f"You are live, for {self.long(live)}." + (" But OBS lost the connection and is trying to get it back." if live.get("outputReconnecting") else ""))
            out.append(f"{lost:,} of {every:,} frames dropped, {100 * lost / every:.1f} percent." if lost and every else "No dropped frames.")
        else:
            out.append("You are not live.")
        if rec["outputActive"]:
            out.append(f"The recording is {'paused at' if rec.get('outputPaused') else 'running, for'} {self.long(rec)}.")
        elif re.search(r"(?i)\brecording\b", self.host.said or ""):
            out.append("OBS is not recording.")
        out.append(f"The scene is {scene}." if not re.search(r"(?i)\bscenes\b", self.host.said or "") else f"Your scenes are {system.listed(names[:12])}" + (f" and {len(names) - 12} more" if len(names) > 12 else "") + f". {scene} is on.")
        if (live["outputActive"] or rec["outputActive"]) and (mics := self.mics(w)) and all(map(self.muted, mics)):
            out.append("Your microphone is muted in OBS.")
        return " ".join(out)

    # ---- his words --------------------------------------------------------------------
    def quick(self, text, window=None):
        t = " ".join(text.split())
        p, m = next(((p, m) for p in (CLIP, LIVE, REPLAY, HOW, SCENE, MUTE, SOURCE) if len(t) < 110 and (m := p.fullmatch(t))), (None, None))
        if not m or not self.there():
            return None
        way, step = self.reach(), dict(do="obs")
        try:
            if p is CLIP:                       # more: "... and make it vertical" may follow
                return dict(step, act="clip", **{k: True for k, g in (("vertical", "tall"), ("subtitles", "subs"), ("more", None)) if (m[g] if g else not (m["tall"] or m["subs"]))})
            if p is REPLAY:
                return dict(step, act="replay", to="start" if m[1] in ("start", "turn on") else "stop")
            if p is HOW:
                return dict(step, act="status")
            if p is LIVE:
                on = bool(m[1]) or t.startswith("go")
                if not on and "obs" not in t and way and not way.ask("GetStreamStatus")["outputActive"]:
                    return None                 # some other stream, in a page
                return dict(step, act="stream", to="start" if on else "stop")
            if not way:                         # with "OBS" in it there is no doubt what he means, and then he hears what is missing
                return dict(step, act="status") if re.search(r"\bobs\b", t) else None
            names, now = self.scenes(way)
            if p is SCENE:                      # "go to the fight scene" can be about a film
                name = m[1] or m[2] or m[3]
                return dict(step, act="scene", to=name if name in ("last", "previous") else find(name, names, "scene"))
            if p is MUTE:
                name, off = m[2] or m[3], not m[1] if m[2] else m[4] == "off"
                if re.fullmatch(MIC, name):
                    return dict(step, act="mute" if off else "unmute")
                if m[2]:
                    return dict(step, act="mute" if off else "unmute", name=find(name, self.inputs(way), "sound"))
                return dict(step, act="source", name=self.source(name, self.items(way, now), now), to="hide" if off else "show")
            return dict(step, act="source", name=self.source(m[2], self.items(way, now), now), to="show" if m[1] in ("show", "turn on") else "hide")
        except Trouble:                         # not one of the names: whoever can think takes it
            self.hung(way)
            return None

    def around(self):
        said = f"{self.host.said or ''} {getattr(self.host, 'asked', '') or ''}"
        if not ABOUT.search(said) or not self.there():
            return ""
        out, w = [self.STEPS], self.reach()
        try:
            if w:
                names, now = self.scenes(w)
                every = list(dict.fromkeys(x[0] for x in self.items(w, now)))
                quote = lambda x: json.dumps([str(n)[:60] for n in x[:40]], ensure_ascii=False) + (f" and {len(x) - 40} more" if len(x) > 40 else "")
                out.append(f"OBS scenes: {quote(names)}. On now: {json.dumps(now, ensure_ascii=False)}, with the sources {quote(every)}")
        except Trouble:
            self.hung(w)
        return "\n".join(out)

    def told(self, s):
        act, to, name = s.get("act"), s.get("to"), s.get("name") or "your microphone"
        return dict(scene=f"Switched OBS to {to}", source=f"{'Showed' if to == 'show' else 'Hid'} {name} in OBS", mute=f"Muted {name} in OBS", unmute=f"Unmuted {name} in OBS", clip=(s.get("came") or "Clipped it").rstrip("."),
                    replay="Replay buffer stopped" if to == "stop" else "Replay buffer running", stream="Ended the stream" if to == "stop" else "You are live", status="Looked at OBS").get(act, "Worked in OBS")

    # ---- the settings page --------------------------------------------------------------
    def clicked(self, d):
        if d.get("do") == "forget":
            self.file.unlink(missing_ok=True)
        elif d.get("do") == "key":
            port, password = self.key()
            password = str(d["password"]).strip()[:200] if d.get("password") else password
            port = int(d["port"]) if str(d.get("port") or "").isdecimal() and 0 < int(d["port"]) < 65536 else port
            pc.keep(self.file, json.dumps(dict(port=port, password=password)))
        try:
            ok, say = True, f"已连接。{len(self.scenes(self.wire())[0])} 个场景"
        except Trouble as e:
            ok, say = False, str(e) if there() or d.get("do") != "key" else "已保存。OBS 没开，还没法试"
        self.shut, (port, password) = 0, self.key()
        self.host.push(t="obs", ok=ok, bad=not ok and d.get("do") == "key" and not say.startswith("已保存"), say=say, port=port, has=bool(password))

    def stop(self):
        self.halt = True

    def close(self):
        if self.on:
            self.on.close()
