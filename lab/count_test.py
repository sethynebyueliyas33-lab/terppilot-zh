"""Counting out loud (count.py): numbers called out land in the right row, are said back, and doubts wait for the end.

    python lab/count_test.py                                what is understood, written, asked and taken back; the list is a stand-in, nothing opens
    python lab/aside.py lab/count_test.py page              a practice page and a native table, with the whole session and typed words
    python lab/aside.py lab/count_test.py before            what becomes of the same words without this part
    python lab/aside.py lab/count_test.py calc              the same in LibreOffice
    python lab/aside.py lab/count_test.py spoken            40 lines by each of two Windows voices, through the real ears, with its own voice coming back into the microphone

Everything is computer-made. No microphone, no loudspeaker, and no model but the one that hears. The brain is a stand-in that counts how often it is asked.
"""
from here import LAB, ROOT, SCRATCH
import base64, collections, json, os, shutil, sys, threading, time
from pathlib import Path
from types import SimpleNamespace as Fake
sys.path[:0] = [ROOT, LAB]; sys.stdout.reconfigure(encoding="utf-8")
import count, pc, reflex, undo
OUT = Path(SCRATCH + "/count" + os.environ.get("TERPPILOT_LAB", "")); failed = []


def check(name, ok, more=""): print(("ok    " if ok else "FAIL  ") + name + (f"   {more}" if more != "" and not ok else ""), flush=True); ok or failed.append(name)
def until(test, wait=8):
    end = time.time() + wait
    while not (r := test()) and time.time() < end: time.sleep(.01)
    return r


# ---- without a window -----------------------------------------------------------------
class Paper:
    """A list that is only in memory. move: another row has taken the place. deaf: the cells take nothing."""
    HEADS = ["Item", "Last count", "Counted"]
    def __init__(self, host, window): self.rows, self.heads, self.deaf, self.sorts = window.rows, list(self.HEADS), False, False
    def load(self): return self.heads, [(i, list(r)) for i, r in enumerate(self.rows)], [False] * (len(self.heads) - 1) + [True]
    def again(self): pass
    def now(self, r):
        if r >= len(self.rows): raise pc.Trouble("gone")
        return list(self.rows[r])
    def write(self, r, c, text):
        if not self.deaf: self.rows[r][c] = text
        back = self.rows[r]; self.sorts and self.rows.sort(key=lambda x: x[2] or "0", reverse=True); return self.rows[r][c] if self.sorts else back[c]


class Mouth:
    """Says nothing. talking: it is in the middle of its last line, until it is hushed."""
    def __init__(self): self.said, self.saying, self.talking = [], [], False
    def say(self, text): self.said.append(text); self.saying = [[1, text, True]] if self.talking else []
    def hush(self): self.saying = []
    def go_on(self): self.said.append("(goes on)")


def counting(rows, say="let me count into this table", heads=None, risk=None, alone=True):
    s = Fake(state="live", alone=alone, mouth=None, mode="", moved=0, stilled=0.0, no_ears=lambda: None, ears=Fake(names=None, whole=alone, longest=1, peak=.1, apart=None), voice=Mouth(), shown=[])
    s.terppilot = Fake(risk=lambda step, w: risk, past=undo.Past(), check=lambda: None); s.terppilot.past.begin()
    s.set_mode = lambda to, line="", sub=None: (setattr(s, "mode", to), s.shown.append(line))
    host = Fake(s=s, push=lambda **m: s.shown.append(m.get("text")), log=lambda *a, **k: print("      log", a, k), said="", addons={}, terppilot=s.terppilot)
    Paper.HEADS = heads or ["Item", "Last count", "Counted"]; count.Grid = Paper
    c = count.Count(host); step = c.quick(reflex.plain(say), None); c.serve(step, Fake(at=dict(window_id=0), rows=rows)); c.asking or s.voice.said.clear(); return c, s


def tell(c, *lines):
    """He says these, one after the other. Gives what was said back."""
    out = []
    for text in lines:
        n = len(c.voice.said); c.hush(); c.asking and setattr(c.asking, "at", 0); c.take(text, time.perf_counter()); out += c.voice.said[n:]
    return out


def stock(): return [[x, "10", ""] for x in ("Blue mugs", "Red mugs", "Tea towels", "Screws 5 mm", "Screws 8 mm", "Napkins", "Crème pots")]
def col(c): return {r[0]: r[-1] for r in c.list.rows if r[-1]}


def rules():
    check("a cell that says inf, nan or 1e999 is no amount, and saying it back does not raise", all(count.amount(t) is None for t in ("inf", "-inf", "nan", "1e999")) and count.amount("$1,200") == 1200 and isinstance(count.told_text("inf"), str))
    check("a negative count is said back, not raised on", count.told(-40) == "minus four zero" and count.told(-14) == "minus one four" and count.told(-5) == "minus five" and count.told(40) == "four zero")
    check("a sum that overflows to inf is written as it is, not raised on", count.written(1e308 + 1e308) == "inf" and count.written(float("nan")) == "nan" and count.written(14.0) == "14" and count.written(1.23456) == "1.2346")
    R = count.Rows([(i, r[0], []) for i, r in enumerate(stock())]); get = lambda t: [(" ".join(x.name), x.value) for x in count.heard_as(t, R)]
    for text, want in (("Blue mugs, fourteen.", [("blue mugs", 14)]), ("Tea towels, 6, no, 16.", [("tea towels", 16)]), ("Fourteen blue mugs, six tea towels", [("blue mugs", 14), ("tea towels", 6)]), ("Screws 5 mm, 40", [("screws 5 mm", 40)]),
                       ("a hundred and five", [("", 105)]), ("two dozen", [("", 24)]), ("1,200", [("", 1200)]), ("one four", [("", 14)]), ("napkins, for.", [("napkins", 4)]), ("napkins 14, 6", [("napkins", [14, 6])]), ("Napkins none", [("napkins", 0)])):
        check(f"{text!r}", get(text) == want, get(text))
    for text, want in (("Napkins five, six", [("napkins", [5, 6])]), ("Napkins five. And two more.", [("napkins", 5), ("", 2)]), ("Napkins five and two more", [("napkins", 5), ("", 2)]), ("Napkins, one, four.", [("napkins", 14)]), ("Napkins two fifty.", [("napkins", 250)])):
        check(f"two counts in one breath are not one number: {text!r}", get(text) == want, get(text))
    shelf = lambda *names: counting([[x, "", ""] for x in names])[0]; c = shelf("Glue sticks", "Three-ring binders", "Two-door cabinet", "Door handles", "Rulers"); said = tell(c, "Three-ring binders, twelve", "Glue sticks, twenty", "2-door cabinet, 4", "two door handles", "five three-ring binders")
    check("a name that begins with a number in letters: that is no count", col(c) == {"Three-ring binders": "12", "Glue sticks": "20", "Two-door cabinet": "4", "Door handles": "2"} and said[0] == "Three-ring binders, twelve." and "Three-ring binders, five, later" in said[-1], (said, col(c))); c.stop()
    c = shelf("Glue sticks", "Three-ring binders", "Rulers"); tell(c, "Glue sticks. Three-ring binders, twelve"); check("nor is it the count of the name before it", "Glue sticks" not in col(c), col(c)); c.stop()
    c = shelf("Ring binders", "Three-ring binders", "Tea towels", "Rulers"); said = tell(c, "Three ring binders, twelve", "done", "the first one"); check("ring binders are in the list as well: he is asked which ones he meant", said[0] == "three ring binders, twelve, later." and "Three-ring binders or Ring binders?" in said[1] and col(c) == {"Three-ring binders": "12"}, (said, col(c)))
    c = shelf("Ring binders", "Three-ring binders", "Tea towels", "Rulers"); said = tell(c, "Three ring binders, six tea towels"); check("and nothing is written where each number can be for two names", col(c) == {} and said[0].count("later") == 2, (said, col(c))); c.stop()
    c = shelf("Three-ring binders", "Tea towels", "Rulers"); said = tell(c, "three ring binders and six tea towels"); check("nor is the six written behind the name in front of it", col(c) == {} and said[0].count("later") == 2, (said, col(c))); c.stop()
    c = shelf("Three-ring binders", "Tea towels", "Rulers"); said = tell(c, "Three-ring binders, twelve, tea towels", "six"); check("with a pause behind it, it belongs to the name in front", col(c) == {"Three-ring binders": "12", "Tea towels": "6"}, (said, col(c))); c.stop()
    check("numbers that sound alike are said digit by digit", [count.told(x) for x in (12, 14, 40, 45, 113)] == ["twelve", "one four", "four zero", "45", "one one three"])
    q = count.Count(Fake(said="")); asked = lambda t: q.quick(reflex.plain(t), None)
    check("ways to begin", all(asked(t) for t in ("Let me count into this table.", "I'll count out loud into the counted column", "Fill in the grades as I say them", "I want to count the stock out loud", "Let's do the stock count", "I'll read the marks out loud")))
    check("and what is none", not any(asked(t) for t in ("Count the rows", "How many rows are there?", "Count this list", "Count to ten", "Let me count the words in this", "Take notes", "Write the numbers in", "Read the numbers out loud", "Can you read the results out loud?", "Call out the scores loud")))

    c, s = counting(stock()); said = tell(c, "Blue mugs, fourteen.", "Tea towels, six, no, sixteen.", "Forty.", "No, fourteen.", "Napkins", "9")
    check("names with numbers, only a number for the next row, and a number for a name he said before", col(c) == {"Blue mugs": "14", "Tea towels": "16", "Screws 5 mm": "14", "Napkins": "9"}, col(c))
    check("each is said back", said == ["Blue mugs, one four.", "Tea towels, one six.", "Screws 5 mm, four zero.", "Screws 5 mm, one four.", "Napkins, nine."], said)
    tell(c, "Scratch that."); check("the last one goes out again", "Napkins" not in col(c)); tell(c, "Creme pots 3"); check("letters that English does not have", col(c)["Crème pots"] == "3", col(c))
    said = tell(c, "red mugs", "no, thirteen"); check("a correction after only a name does not touch the row before", col(c)["Crème pots"] == "3" and col(c).get("Red mugs") == "13", (col(c), said))
    tell(c, "Napkins two more"); tell(c, "two more"); check("so many more", col(c)["Napkins"] == "4", col(c))
    tell(c, "Red mugs thirteen and two more"); check("it stood there already, and so many more go to it, not to the one before", col(c)["Red mugs"] == "15" and col(c)["Napkins"] == "4", col(c)); tell(c, "Red mugs", "no, thirteen")
    said = tell(c, "Done."); check("done says what is still empty", said == ["6 are in. Screws 8 mm is still empty."] and s.mode == "" and not c.on, said)
    s.terppilot.past.jobs()[0][0].back(); check("undo that: all of it", col(c) == {}, col(c))

    rows = stock(); rows[1][2] = "8"; c, s = counting(rows); before = [list(r) for r in rows]
    said = tell(c, "Garden hoses, twelve", "Screws, seven", "Red mugs, fifteen", "Blue mugs, nine hundred", "Napkins 14, 6"); check("nothing that is in doubt is written, and nothing is asked in between", rows == before and all(x.endswith("later.") for x in said) and not c.asking, (rows, said))
    said = tell(c, "Okay, done"); check("the first question", "5 questions. Garden hoses, twelve: that is not in the list. Which row is it?" in said[0], said)
    said = tell(c, "skip it"); check("two rows fit", said == ["Screws, seven: Screws 5 mm or Screws 8 mm?"], said); said = tell(c, "the second one")
    check("a filled cell: what is in it, and what would be", "Screws 8 mm, seven. Red mugs says eight already. Put one five there instead?" in said and rows[1][2] == "8" and rows[4][2] == "7", said)
    said = tell(c, "yes"); check("a yes counts for that one only", rows[1][2] == "15" and rows[0][2] == "" and "Blue mugs, 900? It was ten before." in said[0], (rows, said))
    said = tell(c, "no, nine"); check("he gives the right number", rows[0][2] == "9" and "I heard one four or six" in said[0], said); tell(c, "six"); check("and it ends by itself", rows[5][2] == "6" and not c.on, (rows, c.voice.said[-1]))
    for d in s.terppilot.past.jobs()[0]: d.back()
    check("undo gives the old number back", rows == before, rows)

    rows = stock(); rows[1][2] = "8"; c, s = counting(rows); tell(c, "red mugs 15", "done"); c.asking.at = time.perf_counter(); c.take("yes", c.asking.at - .2); check("a yes from before the question counts for nothing", rows[1][2] == "8" and c.asking)
    c.asking.at = 0; rows[1][2] = "11"; said = tell(c, "yes"); check("somebody has changed the cell since: asked again", rows[1][2] == "11" and c.asking and "eleven" in said[-1], (rows, said)); tell(c, "no"); check("no leaves it", rows[1][2] == "11" and not c.on)
    c, s = counting(stock()); tell(c, "blue mugs 5"); c.list.rows.insert(0, ["Apples", "1", ""]); tell(c, "tea towels 6"); check("the rows have moved: the name decides", col(c) == {"Blue mugs": "5", "Tea towels": "6"}, col(c))
    c.list.rows[:] = [r for r in c.list.rows if r[0] != "Napkins"]; said = tell(c, "napkins 7"); check("a row that is gone", said == ["Napkins, seven, later."], said); c.stop(); check("stopped: it says what is not in", "Not in: Napkins 7" in s.shown[-1] and not c.on, s.shown[-1])
    check("what was counted stays, and undo knows it", col(c)["Blue mugs"] == "5" and len(s.terppilot.past.jobs()) == 1)
    c, s = counting(stock()); c.list.sorts = True; said = tell(c, "tea towels 6", "red mugs 9", "napkins 7"); check("a list that sorts itself by the number", said == ["Tea towels, six.", "Red mugs, nine.", "Napkins, seven."] and col(c) == {"Red mugs": "9", "Napkins": "7", "Tea towels": "6"} and len(c.done) == 3, (said, col(c))); c.stop()
    c, s = counting(stock()); said = tell(c, "blue mugs nine hundred", "done", "eight hundred"); check("another absurd number is asked about too", c.asking and not col(c) and "800?" in said[-1], (said, col(c))); tell(c, "yes"); check("until he says yes to that one", col(c) == {"Blue mugs": "800"}, col(c))
    c, s = counting(stock()); c.list.deaf = True; said = tell(c, "blue mugs 5"); check("a cell that takes nothing is never said to be in", said == ["Blue mugs, five, later."] and not c.done, said)
    c, s = counting(stock()); s.voice.talking = True; tell(c, "Blue mugs, fourteen"); s.ears.peak = .02; c.loud = .1; c.listen("mugs one four", time.perf_counter()); c.listen("four", time.perf_counter()); check("its own voice in the microphone is no number", c.phrases.empty() and s.voice.said[-1] == "(goes on)", s.voice.said)
    s.ears.peak = .1; c.listen("tea towels six", time.perf_counter()); check("he talks over it: heard, and the line he cut off is said again", until(lambda: "Blue mugs, one four. Tea towels, six." in s.voice.said, 3), s.voice.said); c.stop()
    c, s = counting(stock()); s.voice.saying = []; c.keep_line(c.rows.all[0], 14); c.hush(); tell(c, "tea towels six"); check("he goes on between the cell and the voice: that number is said too", s.voice.said[-1] == "Blue mugs, one four. Tea towels, six.", s.voice.said); c.stop()
    count.speech.LocalVoice = lambda on, push: made.append(Mouth()) or setattr(made[-1], "start", lambda x: None) or setattr(made[-1], "close", lambda: None) or made[-1]; made = []
    c, s = counting(stock(), alone=False); tell(c, "blue mugs 5"); check("with ChatGPT's voice on the call, this PC's own voice says the numbers", s.mouth is made[0] and made[0].said[-1] == "Blue mugs, five." and not s.voice.said and s.mode == "count", (made[0].said, s.voice.said)); tell(c, "done"); check("and the ears are given back", s.ears.whole is False and s.ears.longest == 1 and s.mode == "")
    c, s = counting(stock()); check("its last words in front of his, or its number beside his", [c.his(a, b) for a, b in (("12 red mugs", "Blue mugs, twelve."), ("22. 12.", "Blue mugs, twelve."), ("Napkins 9-10", "Red mugs, nine zero."), ("Blue mugs napkins", "Blue mugs, twelve."))] == ["red mugs", "22", "napkins 10", "napkins"])
    check("and what is his stays", all(c.his(a, b) == a for a, b in (("Blue mugs, fifteen", "Blue mugs, one four."), ("one six", "Blue mugs, one four."), ("red mugs 12", "Blue mugs, twelve."), ("twelve", "Blue mugs, twelve."), ("14 red mugs", "Blue mugs, twelve.")))); c.stop()
    c, s = counting(stock()); tell(c, "blue mugs nine hundred", "done", "no", "9"); check("no, and then the number", col(c) == {"Blue mugs": "9"} and not c.on, (col(c), s.voice.said)); c, s = counting(stock()); tell(c, "blue mugs nine hundred", "napkins 700", "done", "12"); check("a number without a name goes nowhere once he is done", "12" not in [r[2] for r in c.list.rows if r[0] not in ("Blue mugs", "Napkins")], col(c)); c.stop()
    c, s = counting(stock()); said = tell(c, "blue mugs nine hundred", "done", "no", "yes"); check("a yes to 'which number is it then?' does not bring back the one he turned down", not col(c) and c.asking and c.asking.kind == "which", (col(c), said)); c.stop()
    c, s = counting(stock()); c.list.write = lambda r, k, text, w=c.list.write: (w(r, k, text), c.stop())[0]; said = tell(c, "blue mugs 5, red mugs 6, napkins 7"); check("stopped in the middle of one breath: not one more is written or said", col(c) == {"Blue mugs": "5"} and not said, (col(c), said))
    c, s = counting(stock()); s.stop = c.stop; slow = threading.Event(); c.list.write = lambda r, k, text, w=c.list.write: (slow.wait(3), w(r, k, text))[1]; c.listen("blue mugs 5", 1); c.listen("red mugs 6", 1); time.sleep(.1); c.listen("hold on", 1); check("hold on is no stop", c.on); c.listen("Stop.", 1); check("stop does not wait behind what is still to be written", not c.on); slow.set(); time.sleep(.3); check("and that is dropped", "Red mugs" not in col(c), col(c))
    import choices; check("its switch in the settings can be turned off", not choices.working(c))
    count.gaming.closed, was = lambda h: "private", count.gaming.closed; check("not in a private window, nor in a game", refuses(lambda: counting(stock()))); count.gaming.closed = was
    c, s = counting(stock()); tell(c, "Hold on, somebody needs me", "do you have five of the blue mugs", "blue mugs five"); check("on hold nothing is written", col(c) == {}); tell(c, "I'm back", "blue mugs 5"); check("and then it goes on", col(c) == {"Blue mugs": "5"}, col(c)); c.stop()
    check("a program where each line needs a yes", refuses(lambda: counting(stock(), risk="Type it in PowerShell")))
    c, s = counting([["Maya Ortiz", ""], ["Leo Brandt", "Absent"], ["Lea Brandt", ""]], "fill in the marks as I say them", ["Student", "Mark"]); tell(c, "Maya seventeen", "Lea absent"); check("a teacher's list, marks written as the others are", col(c) == {"Maya Ortiz": "17", "Leo Brandt": "Absent", "Lea Brandt": "Absent"}, col(c)); tell(c, "Brandt 12"); check("a family name that two have", len(c.doubts) == 1 and c.doubts[0].kind == "two"); c.stop()
    rows = [[f"Part {i}", "10", str(i)] for i in range(1, 9)]; c, s = counting(rows); check("a full column is asked about first", "8 numbers in it already" in c.voice.said[-1]); tell(c, "yes", "part 3, 13", "eleven"); check("and then counted over, a number alone too", [r[2] for r in rows] == ["1", "2", "13", "11", "5", "6", "7", "8"], (rows, c.voice.said)); c.stop()
    got = []
    for no in ("No, change nothing.", "no, don't touch that one", "Yes, that one.", "No, not that one, eighteen"): rows = stock(); rows[1][2] = "8"; c, s = counting(rows); tell(c, "red mugs 15", "done", no); got.append(rows[1][2])
    check("a no with 'nothing' or 'that one' in it is no number, and 'yes, that one' is a yes", got == ["8", "8", "15", "18"], got); got = []
    for heads, had in ((["Item", "Counted", "Notes"], "5 "), (["Item", "Counted", "Shelf"], "5 "), (["Item", "Count", "Oct"], "54")): c, s = counting([["Mugs", had[0], ""], ["Jugs", had[1].strip(), ""]], heads=heads); got.append(c.fitting([True] * 3, {})); c.stop()
    check("a list that is filled in part: its own column, or he is asked. A new month beside a full one is still taken", got == [[1], [1, 2], [2]], got)
    c, s = counting([[x, "", ""] for x in ("Flour 500g", "Coke 2L", "Coke 330ml", "Sugar", "Cable 5 meter 3 mm")]); said = tell(c, "Flour 500 grams, 12", "Coke two liters, five", "Sugar, six kilos", "Cable 5 meters 3 millimeters, 4"); check("grams and liters said in full", col(c) == {"Flour 500g": "12", "Coke 2L": "5", "Sugar": "6", "Cable 5 meter 3 mm": "4"} and not c.doubts, (said, col(c), c.doubts)); c.stop()


def refuses(f):
    try: f()
    except pc.Trouble: return True
    return False


# ---- the whole session -----------------------------------------------------------------
class Script:
    """The brain. Whatever reaches it is one call to a model that would have cost time."""
    short, slow, cut, long, maker = True, False, 0, 10 ** 9, "test"
    def __init__(self): self.asked = []
    def ask(self, prompt, on_text=None, picture=None): self.asked.append(prompt); on_text and on_text('fail "not in the test"\n'); return 'fail "not in the test"'
    def drop(self): return True
    def gone(self): return False
    def kill(self): pass
    close = before = kill


class Call:
    """A call with the real session and this PC's own voice. The window of the bar is played by push: it takes the voice, and says when a line began and was over."""
    def __init__(self, pids, hears=False, parts_=("across", "office", "count")):
        import app, parts
        shutil.rmtree(OUT, ignore_errors=True); (OUT / "data").mkdir(parents=True)
        parts.NOW = parts.read("none"); parts.NOW["voice"]["use"] = "local"; parts.NOW["addons"]["use"] = list(parts_)
        app.Session.new_brain = app.Session.new_thinker = lambda s, *a, **k: self.brain; self.brain = Script()
        if not hears:                                       # typed words need no ears
            import ears; ears.load = lambda *a, **k: Fake()
        self.seen, self.wavs, self.now, self.t = [], collections.deque(), None, 0
        self.s = s = app.Session(self.window, set(pids), OUT / "data/calls"); s.start("here", None); self.c = s.host.addons.get("count")
    def window(self, **m):
        self.seen.append(m)
        if m["t"] == "speak":
            if m.get("stop"): self.wavs.clear(); self.now = None
            elif "wav" in m: self.wavs.append((m["n"], m["wav"]))
            self.hears or [(self.s.voice.spoke(n, False), self.s.voice.spoke(n, True)) for n, _ in [self.wavs.popleft() for _ in range(len(self.wavs))]]
    hears = False
    def type(self, text): threading.Thread(target=self.s.written, args=(text,), daemon=True).start()
    def said(self): return [m["text"] for m in self.seen if m["t"] == "said" and m["final"]]
    def close(self): self.s.end("over"); self.s.close()


def lab():
    import lab_chrome as lc
    from hands import Hands
    h = Hands("count"); h.call("set_agent_cursor_enabled", enabled=False)
    p, hwnd = lc.start(h, (Path(__file__).parent / "count.html").as_uri())
    tab = lc.Tab(next(x for x in lc.pages() if x["url"].endswith("count.html"))["webSocketDebuggerUrl"])
    return lc, h, p, hwnd, tab


def page_():
    from desk import Desk
    lc, h, p, hwnd, tab = lab(); desk = Desk("count", "ledger.ps1"); call = Call({p.pid, desk.pid}); s, c = call.s, call.c
    cells = lambda: {r[0]: r[3] for r in json.loads(tab.js("JSON.stringify(S.rows)")) if r[3]}
    try:
        s.desktop.watching = False; s.desktop.front = hwnd; t = time.perf_counter(); call.type("Let me count into this table"); check("it begins", until(lambda: c.col is not None), [m for m in call.seen if m['t'] != 'speak'][-5:]); print(f"      {1000 * (time.perf_counter() - t):.0f} ms to begin, {len(c.rows.all)} rows, into {c.head}") if c.on else sys.exit(1)
        check("40 rows, the right column, and the session knows", (len(c.rows.all), c.head, s.mode) == (40, "Counted", "count"), (len(c.rows.all), c.head, s.mode))
        took = []
        for text, want in (("Blue mugs, fourteen", ("Blue mugs", "14")), ("Cooling racks forty", ("Cooling racks", "40")), ("Water bottles 7", ("Water bottles", "7")), ("8", ("Coffee filters", "8")), ("no, 18", ("Coffee filters", "18"))):
            t = time.perf_counter(); call.type(text); ok = until(lambda: cells().get(want[0]) == want[1]); took.append(1000 * (time.perf_counter() - t)); check(text, ok, cells())
        print("      words to cell:", [round(x) for x in took], "ms")
        until(lambda: c.phrases.empty()); time.sleep(.3); tab.js("sort.onclick();1"); time.sleep(.4); call.type("Tea towels, sixteen"); check("he sorts the list in the middle of it", until(lambda: cells().get("Tea towels") == "16") and cells()["Cooling racks"] == "40", cells())
        hear = lambda text: s.takes_turn(text, time.perf_counter(), time.perf_counter()); hear("Hold on"); check("on hold", until(lambda: c.held)); hear("Mrs Miller has five blue mugs"); hear("I'm back"); check("and back, with nothing written", until(lambda: not c.held) and cells()["Blue mugs"] == "14"); log = "".join(x.read_text("utf-8") for x in (OUT / "data/calls").glob("*.jsonl")); check("what he says to others is not kept", "Miller" not in log and "(not kept)" in log)
        s.timers.add(1, "tea"); until(lambda: s.timers.ringing); hear("Tea strainers, five"); check("a number while a timer rings is a number", until(lambda: cells().get("Tea strainers") == "5") and s.timers.ringing); hear("Okay"); check("and okay is for what rings", until(lambda: not s.timers.ringing) and c.on); n = cells(); hear("7"); until(lambda: c.phrases.empty() and len(cells()) > len(n)); hear("no"); check("the last one goes out again by voice", until(lambda: cells() == n), cells())
        call.type("jugs nine"); until(lambda: c.doubts); call.type("done"); check("the question comes at the end", until(lambda: c.asking and any("Water jugs or Milk jugs" in x or "Milk jugs or Water jugs" in x for x in call.said())), call.said()); check("and every number was said back", all(any(x in y for y in call.said()) for x in ("Blue mugs, one four", "Cooling racks, four", "Water bottles, seven", "Coffee filters, one eight", "Tea towels, one six")), call.said()); time.sleep(.5)
        call.type("the milk ones"); check("answered, and over", until(lambda: not c.on) and cells().get("Milk jugs") == "9" and "Water jugs" not in cells(), cells()); check("33 are still empty, as it says", "33 still empty" in str(until(lambda: next((m["text"] for m in reversed(call.seen) if m["t"] == "mode" and m["to"] == ""), ""))))
        check("no model was asked", not call.brain.asked, len(call.brain.asked)); time.sleep(.3); call.type("undo that"); check("undo that takes all of it back", until(lambda: not cells(), 15), cells())
        s.desktop.front = desk.hwnd if hasattr(desk, "hwnd") else next(x["window_id"] for x in s.desktop.windows() if x["pid"] == desk.pid); time.sleep(.3)
        call.type("Let me count into the note column"); check("a native table", until(lambda: c.on and c.head == "Note"), (c.on, c.head, [m for m in call.seen if m["t"] != "speak"][-4:])); call.type("April fourteen"); check("its cell too", until(lambda: desk.state()["rows"][3][2] == "14"), desk.state()["rows"])
        call.type("March five"); until(lambda: c.doubts); s.stop(); check("stop ends it at once, and says what is not in", until(lambda: not c.on) and "Not in: March five" in str(call.seen[-6:]).replace("5", "five") and desk.state()["rows"][2][2] == "checked", [m for m in call.seen if m["t"] != "speak"][-4:]); check("the ears are as before", s.ears.names is s.names)
    finally:
        call.close(); tab.close(); desk.close(); lc.stop(); h.close()


def before():
    """The same words without count.py: how many of them go to the model."""
    lc, h, p, hwnd, tab = lab(); call = Call({p.pid}, parts_=("across", "office")); call.s.desktop.watching = False; call.s.desktop.front = hwnd
    try:
        for text in ("Let me count into this table", "Blue mugs, fourteen", "Cooling racks forty", "Water bottles 7", "8", "no, 18"):
            n = len(call.brain.asked); r = call.s.errand(text, 30); print(f"      {text!r}: {len(call.brain.asked) - n} calls to the model, {r.get('status')}, {tab.js('S.log.length')} cells filled")
    finally: call.close(); tab.close(); lc.stop(); h.close()


def calc():
    import subprocess
    import native, office_test as T
    if not T.SOFFICE: return print("SKIP LibreOffice is not on this PC")
    box = OUT.with_name("count-calc"); box.mkdir(parents=True, exist_ok=True)
    p, call = subprocess.Popen([T.SOFFICE, f"-env:UserInstallation=file:///{box.as_posix()}/profile", "--norestore", "--nologo", "--nofirststartwizard", "--calc"]), None
    try:
        h = T.window("SALFRAME", "Calc"); pid = native.w.DWORD(); native.u.GetWindowThreadProcessId(native.w.HWND(h), native.c.byref(pid)); time.sleep(2)
        call = Call({pid.value}); s, c = call.s, call.c; s.desktop.watching = False; s.desktop.front = h; w = Fake(at=dict(window_id=h, pid=pid.value)); ask = lambda f: s.host.office.ask(w, f)
        rows = [["Item", "Last count", "Counted"]] + [[x, "10", ""] for x in ("Blue mugs", "Red mugs", "Tea towels", "Napkins")] + [["Total", "=SUM(B2:B5)", "=SUM(C2:C5)"]]; ask(lambda a: a.write((0, 0, 5, 2), rows)); cells = lambda: [r[2] for r in ask(lambda a: a.values((1, 0, 5, 2)))]
        call.type("Let me count into this sheet"); check("LibreOffice: it begins", until(lambda: c.col is not None, 15), (c.line, [m for m in call.seen if m["t"] != "speak"][-4:])); check("the row with the total is none to count", (len(c.rows.all), c.head) == (4, "Counted"), (len(c.rows.all), c.head))
        took = []
        for text, n, want in (("Blue mugs, fourteen", 0, 14), ("Napkins, 6, no, 16", 3, 16), ("tea towels forty", 2, 40)): t = time.perf_counter(); call.type(text); ok = until(lambda: cells()[n] == want); took.append(1000 * (time.perf_counter() - t)); check(text, ok, cells())
        print("      words to cell:", [round(x) for x in took], "ms"); check("the sum counts along, so they are numbers", cells()[4] == 70, cells()); call.type("done"); check("done says which one is empty", until(lambda: any("Red mugs is still empty" in x for x in call.said())), call.said())
        time.sleep(.3); call.type("undo that"); check("undo takes all of it back", until(lambda: not any(cells()), 15), cells()); check("no model was asked", not call.brain.asked)
    finally:
        call and call.close(); subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        time.sleep(1); shutil.rmtree(box, ignore_errors=True)


# What he calls out, and what has to come of it: a cell, or a doubt of that kind for the end.
LINES = [("Blue mugs, fourteen.", "Blue mugs", "14"), ("Red mugs, forty.", "Red mugs", "40"), ("Tea towels, six, no, sixteen.", "Tea towels", "16"), ("Dish brushes, sixty.", "Dish brushes", "60"), ("Napkins, fifteen.", "Napkins", "15"), ("Salt shakers, fifty.", "Salt shakers", "50"),
         ("Garden hoses, twelve.", None, "unknown"), ("Pepper mills, thirteen.", "Pepper mills", "13"), ("Bread knives, thirty.", "Bread knives", "30"), ("Eleven.", "Cutting boards", "11"), ("Wine glasses, seventeen.", "Wine glasses", "17"), ("Jugs, seven.", None, "two"), ("Egg cups, seventy.", "Egg cups", "70"),
         ("Soup bowls, eighteen.", "Soup bowls", "18"), ("Dinner plates, eighty.", "Dinner plates", "80"), ("No, eighteen.", "Dinner plates", "18"), ("Side plates, twenty four.", "Side plates", "24"), ("Table mats, nine.", "Table mats", "9"), ("Twenty.", "Candle holders", "20"), ("Oven gloves, five.", "Oven gloves", "5"),
         ("Light bulbs, eight.", None, "unknown"), ("Aprons, twelve.", "Aprons", "12"), ("Cake tins, twenty two.", "Cake tins", "22"), ("Baking trays, three.", "Baking trays", "3"), ("Graters, nine hundred.", None, "big"), ("Mixing bowls, nineteen.", "Mixing bowls", "19"), ("Wooden spoons, ninety.", "Wooden spoons", "90"),
         ("Whisks, ten.", "Whisks", "10"), ("Peelers, thirty six.", "Peelers", "36"), ("Racks, four.", None, "two"), ("Colanders, two.", "Colanders", "2"), ("Measuring cups, sixteen.", "Measuring cups", "16"), ("Kitchen scales, six.", "Kitchen scales", "6"), ("Door stops, five.", None, "unknown"), ("Timers, eleven.", "Timers", "11"),
         ("Storage jars, forty four.", "Storage jars", "44"), ("Fourteen lunch boxes.", "Lunch boxes", "14"), ("Water bottles, thirty.", "Water bottles", "30"), ("Coffee filters, a hundred and ten.", "Coffee filters", "110"), ("Milk jugs, thirteen.", "Milk jugs", "13")]


class Mic:
    """The microphone, at normal speed: what he says, and TerpPilot's own voice a tenth of a second later and a tenth as loud."""
    def __init__(self, call):
        self.call, self.his, self.on, self.all = call, collections.deque(), True, []; threading.Thread(target=self.run, daemon=True).start()
    def run(self):
        import numpy as np
        from turns_test import sound, as_loud
        call, echo, rng, start, i, now = self.call, collections.deque([np.zeros(512, np.float32)] * 3), np.random.default_rng(3), time.perf_counter(), 0, None
        while self.on:
            if call.wavs and not now: n, wav = call.wavs.popleft(); call.now = now = [n, as_loud(sound(base64.b64decode(wav)), .1), 0]; call.s.voice.spoke(n, False)
            if now and call.now is not now: now = None              # hushed
            out = np.zeros(512, np.float32)
            if now:
                x = now[1][now[2]:now[2] + 512]; out[:len(x)] = x; now[2] += 512
                if now[2] >= len(now[1]): n, now, call.now = now[0], None, None; call.s.voice.spoke(n, True)
            echo.append(out * .1); mine = self.his[0] if self.his else np.zeros(512, np.float32)
            self.all.append(mine + echo[0]); call.s.sound((np.clip(mine + echo.popleft() + rng.normal(0, .001, 512), -1, 1) * 32767).astype(np.int16).tobytes()); self.his and self.his.popleft()
            i += 1; time.sleep(max(0, start + i * .032 - time.perf_counter()))
    def say(self, a):
        """Gives when the last word was over."""
        import numpy as np
        a = np.pad(a, (0, -len(a) % 512)); self.his.extend(a.reshape(-1, 512)); until(lambda: not self.his, 20); return time.time()


def clip(who, text):
    """Made in a thread of its own, because Windows' speech wants another kind of thread than the reading of windows."""
    import dictate_say
    from turns_test import as_loud
    out = []; t = threading.Thread(target=lambda: out.append(dictate_say.clip("count-" + "".join(x if x.isalnum() else "-" for x in text.casefold()), who, text))); t.start(); t.join(); return as_loud(out[0], .08)


def spoken():
    voice = clip; [clip(who, text) for who in ("David", "Zira") for text, *_ in LINES]
    lc, h, p, hwnd, tab = lab(); call = Call({p.pid}, hears=True); call.hears = True; s, c, mic = call.s, call.c, Mic(call)
    calm = lambda: until(lambda: not (s.voice.saying or call.wavs or call.now), 12)
    try:
        s.desktop.watching = False
        for who in ("David", "Zira"):
            tab.js("location.reload();1"); time.sleep(1.5); s.desktop.front = hwnd; call.seen.clear(); mic.say(voice(who, "Let me count into this table.")); check(f"{who}: it begins", until(lambda: c.on and c.col is not None), [m for m in call.seen if m["t"] != "speak"][-6:]); calm(); call.brain.asked.clear()
            when, took, right = [], [], 0
            for n, (text, _, _) in enumerate(LINES):
                began = time.time(); over = mic.say(voice(who, text)); when.append((began, over))
                if n % 3 == 2: time.sleep(.7)                       # and goes on while it says the last one back
                else: time.sleep(.6); calm(); time.sleep(.2)
            time.sleep(1); log, doubts, said = json.loads(tab.js("JSON.stringify(S.log)")), list(c.doubts), call.said(); left = list(doubts)
            for (text, name, want), (began, over), then in zip(LINES, when, [x[0] for x in when[1:]] + [time.time()]):
                if name: hit = next((at for at, x, v in log if x == name and v == want and began < at / 1000 < then + 1.5), None); ok = bool(hit); ok and took.append(hit - 1000 * over)
                else: hit = next((d for d in left if d.kind == want), None); ok = bool(hit); ok and left.remove(hit)
                right += ok; ok or print(f"      not right: {text}  ->", [x[1:] for x in log if began < x[0] / 1000 < then + 1], [(d.kind, d.said, d.value) for d in doubts])
            wanted = {(x, v) for _, x, v in LINES if x} | {("Dinner plates", "80"), ("Tea towels", "6")}; wrong = [(x, v) for _, x, v in log if v and (x, v) not in wanted]; unsaid = [(x, v) for _, x, v in log if v and not any(f"{x}, {count.told(int(v))}." in y for y in said)]
            check(f"{who}: at least 38 of 40 handled right", right >= 38, right); check(f"{who}: no number was written without being said back", not unsaid, unsaid); check(f"{who}: no wrong number was written, and nothing for a name that is not there", not wrong, wrong); check(f"{who}: no model was asked", not call.brain.asked, len(call.brain.asked))
            took.sort(); print(f"      {who}: {right} of {len(LINES)} right, {len(wrong)} wrong numbers written {wrong}, last word to filled cell {took[len(took) // 2]:.0f} ms in the middle of {len(took)} ({took[0]:.0f} to {took[-1]:.0f})")
            check(f"{who}: under 700 ms in the middle", took[len(took) // 2] < 700)
            mic.say(voice(who, "Okay, done.")); ANSWER = dict(unknown="Skip it.", two="The first one.", big="No, nine.", which="Nine.", guess="No.", filled="No.", twice="The first one.", numbers="Skip it.")
            for _ in range(12):
                until(lambda: c.asking or not c.on, 5); calm(); time.sleep(.3)
                if not c.on: break
                d = c.asking; mic.say(voice(who, ANSWER[d.kind])); until(lambda: c.asking is not d or not c.on, 4)
            rows = {r[0]: r[3] for r in json.loads(tab.js("JSON.stringify(S.rows)"))}; check(f"{who}: the questions at the end are answered by voice", not c.on and rows["Water jugs"] == "7" and rows["Toast racks"] == "4" and rows["Graters"] == "9", (c.on, c.line, {k: rows[k] for k in ("Water jugs", "Toast racks", "Graters")})); calm(); print("      it ends with:", call.said()[-1:])
            mic.say(voice(who, "Undo that.")); check(f"{who}: undo that takes all of it back", until(lambda: not any(r[3] for r in json.loads(tab.js("JSON.stringify(S.rows)"))), 25)); time.sleep(1); calm()
    finally:
        mic.on = False; import numpy as np; np.save(OUT / 'heard.npy', np.concatenate(mic.all).astype(np.float16)); call.close(); tab.close(); lc.stop(); h.close()


if __name__ == "__main__":
    todo = sys.argv[1:] or ["rules"]
    for x in todo: dict(rules=rules, page=page_, before=before, calc=calc, spoken=spoken)[x]()
    print(f"{len(failed)} failed" if failed else "all as it should be"); sys.stdout.flush(); os._exit(bool(failed))
