"""What he hears when something did not go as it should: is it true, is it in plain words, and does the program look itself before it sends him to look?

    python lab/oneword_test.py                         a pretend window and a brain that gives written answers: no window, no model
    python lab/aside.py lab/oneword_test.py window     the same with a real practice window: a menu with ticks, a switch, and a window that closes
    ... code=FOLDER                                    with the files of an older version, to compare
"""
import json, os, re, subprocess, sys, time
from pathlib import Path
from types import SimpleNamespace as Fake
HERE = Path(__file__).resolve().parent; CODE = next((a[5:] for a in sys.argv if a.startswith("code=")), str(HERE.parent / "src" if (HERE.parent / "src").is_dir() else HERE.parent))
sys.path[:0] = [CODE, str(HERE)]; sys.stdout.reconfigure(encoding="utf-8")
import pilot, native, tongue
try: import plain
except ImportError: plain = None            # an older version
good = bad = 0


def check(name, ok, seen=""):
    global good, bad
    good, bad = good + bool(ok), bad + (not ok)
    print("PASS" if ok else "FAIL", name, "" if ok else f"| {seen!r}"[:700], flush=True)


class Brain:
    """Gives the answers it was given, with <Name> as the number of that control. Out of answers, it repeats the last one."""
    long, name, short, slow, dropped = 10 ** 9, "written", True, False, False
    def __init__(self, *answers): self.answers, self.asked = list(answers), []
    def ask(self, text, on_text=None, picture=None):
        self.asked.append(text); ids = {n: k for k, n in re.findall(r'"id": ?(\d+), ?"role": ?"\w+", ?"name": ?"([^"]+)"', text)}
        out = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        self.ids = getattr(self, "ids", {}) | ids; out = re.sub(r"<([^>]+)>", lambda m: self.ids.get(m[1], "99"), out)
        on_text(out); return dict(text=out, final=out, first=0, total=0)
    def gone(self): return False
    def drop(self): return False
    def close(self): pass


PLAIN = re.compile(r"(?i)\b(?:the user|he|him|his|control with|id \d|json|pid|please check|could not confirm|out of turns)\b|[{}]")       # what must never reach him


def pretend():
    here = native.u.GetDesktopWindow()          # a window that is there
    native.kind, native.press, native.popups, native.title = lambda *_: "", lambda *_: False, lambda *_: [], lambda *_: ""

    def run(goal, answers, press=lambda w, id: None, yes=True, shut=False, fails=(), **more):
        w = pilot.Window(None, 1, here); w.title, w.options, w.snapshot = "Guest Book", {}, "s"; at = dict(window_id=here, pid=1); w.at = at
        row = lambda role, label, **k: dict(role=role, label=label, enabled=True, **k)
        w.real = {1: row("Edit", "Name", value=""), 2: row("Button", "Save"), 3: row("CheckBox", "Newsletter", selected=True), 4: row("Button", "Close"), 5: row("ListItem", "Maya Ortiz", selected=False),
                  6: row("Button", "Archive", ), 7: row("Text", "Do you want to keep the changes?"), 8: row("Edit", "Notes", value="one\rtwo\r")}
        w.labels = ["Ready"]; w.open, w.began = True, None
        def read():
            if not w.open: raise pilot.Stop("the window is gone")
            if w.began and time.perf_counter() > w.began[0]: w.began[1](); w.began = None
            w.rows = {i: dict(r) for i, r in w.real.items()}; w.text = "\n".join([f"{r['label']}\n{r.get('value') or ''}" for r in w.rows.values()] + w.labels); return w
        w.read = read; read(); w.pressed = []
        def call(what, **k):
            id = int(str(k.get("element_token", "s:0")).split(":")[1])
            if id in fails: return dict(ok=False, ms=1, text="Background delivery is not available for target window class 'X' (pid 4711)", data={})
            if what == "click": w.pressed.append(id); press(w, id)
            if what == "set_value": w.real[id]["value"] = k["value"]
            return dict(ok=True, ms=1, text="", data={})
        brain = Brain(*answers); L = pilot.TerpPilot(Fake(call=call), brain, lambda *_: yes)
        was = native.u.IsWindow
        if shut: pilot.native.u = Fake(**{n: getattr(native.u, n) for n in ("GetDesktopWindow", "GetForegroundWindow")}, IsWindow=lambda h: w.open, IsWindowVisible=lambda h: w.open)
        try: r = L.run(goal, w, 8, Fake(describe=lambda w: "", current=lambda: w, front=here), [], **more)
        finally:
            if shut: pilot.native.u = REAL
        check(f"plain words: {goal}", r["say"] and not PLAIN.search(r["say"]), r["say"]); return r, w, brain

    REAL = native.u
    def flip(w, id): id == 3 and w.real[3].update(selected=not w.real[3]["selected"])
    r, w, b = run("Turn the newsletter off", ['click 3\ndone 3 = "off" "The newsletter is off."'], flip)
    check("a switch that is off holds when the brain asks for \"off\"", r["status"] == "done" and r["repairs"] == 0 and w.pressed == [3], r)
    r, w, b = run("Turn the newsletter off", ['click 3\ndone 3 = "off" "The newsletter is off."'])
    check("and one that stayed on does not", r["status"] != "done" and w.real[3]["selected"], r)
    r, w, b = run("Put two lines into the notes", ['set 8 "uno\\ndos"\ndone 8 = "uno\\ndos" "Written."'], None); w.real[8]["value"] = "uno\rdos\r"; w.read()
    check("a line ends in each program's own way", w.holds(dict(id=8, value="uno\ndos")) and not w.holds(dict(id=8, value="uno tres")), w.rows[8])

    close = lambda w, id: setattr(w, "open", id != 4)
    r, w, b = run("Close it without keeping the changes", ['click 4\ndone gone "Do you want to keep the changes?" "It is closed."'], close, shut=True)
    check("a question that closed with its window is gone", r["status"] == "done", r)
    r, w, b = run("Take Maya off the list", ['click 4\ndone gone "Maya Ortiz" "Maya is off the list."'], close, shut=True)
    check("a line of a list is not, only because its window closed", r["status"] != "done", r)
    check("and he hears that the window closed", "closed" in r["say"], r["say"])

    def slowly(w, id): w.began = time.perf_counter() + 2.6, lambda: w.labels.__setitem__(0, "All guests are in the book")
    r, w, b = run("Save it", ['click 2\ndone shows "guests are in the book" "Saved."', 'done shows "Saved" "Saved."', 'done shows "Success" "Saved."'], lambda w, id: (w.labels.append("Guests: 12"), slowly(w, id)))
    check("before he is sent to look, it looks once more itself", r["status"] == "done" and w.pressed == [2], r)
    r, w, b = run("Save it", ['click 2\ndone shows "Saved" "Saved."'], lambda w, id: w.labels.__setitem__(0, "Two guests, one table"))
    check("else he hears what is missing and what is there", r["status"] == "unverified" and '"Saved"' in r["say"] and "Two guests, one table" in r["say"], r["say"])
    r, w, b = run("Fill in the name and save", ['set 1 "Ada"\nclick 2\ndone shows "Saved" "Saved."'], fails=(2,))
    check("a step that did not go is named, and what went before it", r["status"] == "unverified" and "I could not press Save" in r["say"] and "step before it went through" in r["say"], r["say"])
    r, w, b = run("Press the blue one", ['click 77\ndone shows "Blue" "Pressed."'])
    check("nothing was done, and he hears that", r["status"] == "unverified" and not w.pressed and not r["steps"], r)
    r, w, b = run("Archive it", ['click 6\ndone shows "Archived" "Archived."'], lambda w, id: w.labels.append("Archived: 1") if id == 6 else None)
    check("what goes well is told as before", r["status"] == "done" and r["say"] == "Archived.", r)

    # more than one half: what was asked first, and what was done before he had to sign in
    asked = []; late = lambda: (asked.append(1), "" if len(asked) < 3 else "save it and tell Maya" if len(asked) == 3 else None)[1]       # he goes on after the first check has failed
    r, w, b = run("Save it", ['click 2\ndone shows "guests are in the book" "Saved."', 'done shows "Told" "Told."'], lambda w, id: (w.labels.append("Guests: 12"), slowly(w, id)), late=late)
    check("what held for the first half of his sentence is not the end of all of it", r["status"] != "done" and w.pressed == [2], r)
    went = lambda: Fake(job=None, look={}, ran='click "Export"', came=[], say="Your turn: sign in.", filled={}, typed=None, steps=[dict(do="click", id=6)], rounds=1, homes=set())
    r, w, b = run("Go on", ['click 77\ndone shows "Blue" "Pressed."'] , went=went())
    check("after his part he is not told that nothing was changed", r["status"] == "unverified" and "changed nothing" not in r["say"], r["say"])

    # he says no
    for steps, said, k in ((['click 2\ndone shows "x" "y"'], "Nothing was sent or changed.", {}), (['click 2\ndone shows "x" "y"'], "What I had done before that stays.", dict(went=went())), (['set 1 "Ada"\nclick 2\ndone shows "x" "y"'], 'Nothing was sent, but it still has what I filled in: Name: "Ada".', {})):
        risk = pilot.TerpPilot.risk; pilot.TerpPilot.risk = lambda self, step, window: "Press Save" if step["do"] == "click" else None
        try: r, w, b = run("Save it", steps, yes=False, **k)
        finally: pilot.TerpPilot.risk = risk
        check(f"his no: {said}", r["status"] == "declined" and r["say"].endswith(said) and not w.pressed, r)

    if plain:
        for e, said in {"the user said no, so nothing was deleted": "Okay, nothing was deleted.", "he said no": "Okay, I left it as it was.", "there is no control with id 5": "That did not work: it is not there any more.",
                        "5 files fit: a.txt, b.txt. Ask him which one, then use its n": "That did not work: 5 files fit: a.txt, b.txt.", "I do not know his calendar. Its private address goes in the settings": "That did not work: I do not know your calendar. Its private address goes in the settings.",
                        "'He said, use the door' is not on this page": "That did not work: 'He said, use the door' is not on this page.", "'Ask his mother' is disabled": "That did not work: 'Ask his mother' cannot be pressed right now.",
                        pilot.gaming.GAME: "That did not work: that is a game, and I never press or type in one.",
                        "OBS does not let me in yet. Tick Enable, then ask again": "That did not work: OBS does not let me in yet. Tick Enable, then ask again.", "UIA pixel click failed for pid 4711": "That did not work: the program did not take it.", "UIA pixel click timeout for pid 4711": plain.UNKNOWN, "the window did not react": plain.UNKNOWN,
                        "'Timeout' is disabled": "That did not work: 'Timeout' cannot be pressed right now.", "Click into the box first": "That did not work: Click into the box first.", "that is the user's yes": "That did not work: that is your yes.",
                        "": "That did not work: the program did not take it."}.items(): check(f"for him: {e}", plain.failed(e) == said, plain.failed(e))
        check("a password is not read out", "secret" not in plain.lacks(dict(id=1, value="secret"), dict(label="Password", value="***", is_password=True)))
        long = plain.why("the page says " + "word " * 60); check("cut between two words", long.endswith("word ...") and len(long) < 170, long)
        check("a NUL in the trouble is not a place held for a name", plain.why("bad \0" + "9\0 thing") == "bad 9 thing" and plain.why("'Save' is disabled \0" + "9\0") == "'Save' is disabled 9", plain.why("bad \0" + "9\0 thing"))
        for code in tongue.ALL:
            tongue.code = code; texts = [plain.failed("he said no"), plain.stuck(dict(do="click", id=1), "Save", "'Save' is disabled", 2), plain.stuck(dict(do="menu", path=["File", "Save"]), "", "UIA failed", 0), plain.stuck(dict(do="click", id=1), "Save", "UIA timeout", 1), plain.stuck(dict(do="click", id=1), "Save", "I did not get that step right", 0), plain.why("the window did not react"), "I found no way to do the rest. Say it in other words, or tell me what to press.", plain.broke(0), plain.broke(1), plain.broke(3),
                                          plain.unseen("pressed Save", plain.lacks("Saved"), ["Ready"]), plain.unseen("", plain.lacks(dict(id=1, selected=True), dict(label="Wi-Fi"))), plain.unshown(""), plain.declined("Press Save", 1), plain.declined("Press Save")]
            left = [t for t in map(tongue.say, texts) if re.search(r"\b(?:the|I|did|step|steps|went|you)\b", t.replace("I passi", "").replace("I 2 passi", ""))]; check(f"all of it in {code}", not left, left)
        tongue.code = "en"
    # nothing in the program says it the old way any more
    old = [f"{p.name}:{n}" for p in Path(CODE).glob("*.py") if p.name != "configure.py" for n, line in enumerate(p.read_text("utf-8").split("\n"), 1) if re.search(r"Please check the window|could not confirm that it worked|did not work: \{(?:str\()?e\b", line)]
    check("no file says it the old way", not old, old)


def app():
    """Through the app itself: its queue, its session, its way of telling him."""
    import shutil; import soak_test as soak
    soak.how(steps=[dict(do="click", id=5), dict(do="done", say="Saved.", expect=["Saved"])]); soak.parts.NOW = n = soak.parts.read("none"); n["voice"]["use"], n["ears"]["use"], n["addons"]["use"] = "none", "off", []
    s = soak.app.Session(soak.push, set(), soak.OUT / "data/calls"); s.desktop.current = lambda: None; go = lambda text: soak.later(s, text)(40)
    try:
        r = go("file it under the blue ones"); check("the app: no window, and he hears that in plain words", r[0] == "unverified" and "no window is open in front" in r[1] and not PLAIN.search(r[1]), r)
        def breaks(self, *a, **k): self.steps = [dict(do="click", id=1)]; raise RuntimeError("list index out of range")
        run, pilot.TerpPilot.run = pilot.TerpPilot.run, breaks
        try: r = go("file it under the green ones"); check("the app: an accident after a step, and he is not told to ask for all of it again", r[0] == "error" and "after 1 step," in r[1] and "once more" not in r[1], r)
        finally: pilot.TerpPilot.run = run
        r = go("file it under the red ones"); check("the app: and it goes on after that", r[0] == "unverified", r)
    finally: s.close(); soak.clear_up(); shutil.rmtree(soak.OUT, True)


def window():
    """The real program with a real window on the hidden desktop. Its true state is read from a file."""
    import desk
    from hands import Hands
    from desktop import Desktop
    h = Hands("onewordlab"); h.call("set_agent_cursor_enabled", enabled=False)
    def one(goal, *answers):
        path = desk.SCRATCH / f"oneword-{os.getpid()}-{time.time_ns()}.json"
        p = subprocess.Popen(["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "oneword.ps1"), "-State", str(path)], creationflags=0x08000000); d = None
        try:
            end = time.time() + 20
            while not path.exists() and time.time() < end: time.sleep(.05)
            time.sleep(.5); d = Desktop(h, only={p.pid}); d.front = next(x["window_id"] for x in d.windows())
            L = pilot.TerpPilot(h, Brain(*answers), lambda *_: False); r = L.run(goal, d.current(), 8, d, []); time.sleep(.3)
            return r, json.loads(path.read_text("utf-8-sig"))
        finally:
            if d: d.watching = False
            p.kill(); p.wait(5); path.unlink(missing_ok=True)
    try:
        r, s = one("Set the zoom to 150 percent", 'menu View > Zoom > 150%\ndone shows "150%" "Zoomed to 150 percent."')
        check("a size chosen in a menu: the tick there says that it holds", r["status"] == "done" and s["zoom"] == "150%", (r, s))
        r, s = one("Turn on word wrap", 'menu View > Word wrap\ndone shows "Word wrap" "Word wrap is on."')
        check("a switch in a menu: he hears what the menu says", s["wrap"] and "tick" in r["say"] and "check the window" not in r["say"], (r, s))
        r, s = one("Switch the newsletter off", 'click <Newsletter>\ndone <Newsletter> = "off" "It is off."')
        check("a real switch, asked for by the word", r["status"] == "done" and r["repairs"] == 0 and not s["news"], (r, s))
        r, s = one("Close it", 'click <Go home>\ndone gone "Your changes are not kept" "Closed."')
        check("a window that closed", r["status"] == "done" and s["left"], (r, s))
        r, s = one("Set the zoom to 150 percent", 'menu View > Broken\ndone shows "Broken" "Done."')
        check("a command without a tick is not claimed", r["status"] != "done" and not PLAIN.search(r["say"]), (r, s))
    finally: h.close()


window() if "window" in sys.argv else (app(), pretend())
print(f"{good}/{good + bad}"); sys.stdout.flush(); os._exit(bool(bad))
