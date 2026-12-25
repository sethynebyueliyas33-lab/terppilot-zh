"""What it costs: how long the call is, how many questions went to the models, how many tokens that was, and how much of his plans is used. Numbers only; what the
models were sent, word for word, is in sent.py.

Every question to a model comes through watch(), see make() in brain.py; the background agents report theirs themselves. A line for each of the last days is in
data/usage.json.
"""
import functools
import json
import queue
import re
import threading
import time
from pathlib import Path

import parts

WEEK = 7                        # days that are counted
NEAR = (95, 80)                 # percent of a plan at which the bar says a word
HERE = "This PC"
# What he can change on the settings page: minutes of quiet that end a call; minutes after which a call asks whether to go on, 0 is never; how long a background agent may take, in minutes and in steps
LIMITS = dict(silence=3, longest=0, agent_minutes=60, agent_steps=300)
AT_LEAST = dict(silence=1, longest=0, agent_minutes=1, agent_steps=5)
AT_MOST = dict(silence=60, longest=600, agent_minutes=60, agent_steps=1000)


def odd(f):
    """A service that suddenly reports its numbers in another way must not cost him an answer. They are missing then, that is all."""
    @functools.wraps(f)
    def safe(*a, **k):
        try:
            return f(*a, **k)
        except (KeyError, TypeError, ValueError, AttributeError):
            return None
    return safe


def limit(data, name):
    """The limit in force. Without a file, or with nonsense in it, the usual one."""
    try:
        n = json.loads((Path(data) / "settings.json").read_text("utf-8-sig")).get(name)
    except (OSError, ValueError, AttributeError, TypeError):
        n = None
    return max(AT_LEAST[name], min(AT_MOST[name], n)) if type(n) in (int, float) else LIMITS[name]


def read(usage):
    """Tokens as Anthropic counts them: read in all, how many of those from its cache, written."""
    old = usage.get("cache_read_input_tokens") or 0
    return (usage.get("input_tokens") or 0) + (usage.get("cache_creation_input_tokens") or 0) + old, old, usage.get("output_tokens") or 0


def day(at=None):
    return time.strftime("%Y-%m-%d", time.localtime(at))


def window(minutes):
    """The time a plan's limit is for."""
    return {300: "这 5 小时", 1440: "今天", 10080: "本周"}.get(minutes) or (f"这 {minutes / 1440:.0f} 天" if minutes and minutes > 1440 else f"这 {minutes / 60:.0f} 小时" if minutes else "现在")


class Count:
    """Seconds of call, and for each model service: questions, tokens read, how many of those from its cache, tokens written."""

    def __init__(self, d=None):
        self.call, self.by = 0.0, {}
        if d:
            self.call, self.by = float(d["call"]), {str(k): [int(a), int(b), int(c), int(e)] for k, (a, b, c, e) in d["by"].items()}

    def add(self, who, *n):
        self.by[who] = [a + b for a, b in zip(self.by.get(who, (0, 0, 0, 0)), n)]

    def told(self):
        return dict(call=round(self.call), by=self.by)


class Book:
    def __init__(self):
        self.lock, self.path = threading.RLock(), None
        self.now, self.days, self.plans, self.warned = Count(), {}, {}, {}
        self.since, self.saved, self.dirty = None, 0.0, False       # since: up to when the open call is counted, on a clock that nobody sets

    # ---- the file -----------------------------------------------------------
    def open(self, data):
        with self.lock:
            self.path, self.days = Path(data) / "usage.json", {}
            try:
                self.days = {str(d): Count(x) for d, x in json.loads(self.path.read_text("utf-8")).items() if d > day(time.time() - WEEK * 86400)}
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                pass                            # none yet, or damaged: only numbers, so it starts again

    def save(self, wait=0):
        """wait: not again before that many seconds are over."""
        import pc
        with self.lock:
            if self.path is None or not self.dirty and self.since is None or time.monotonic() - self.saved < wait:
                return
            self.tick()
            self.saved, self.dirty = time.monotonic(), False
            for old in sorted(self.days)[:-WEEK]:
                del self.days[old]
            text = json.dumps({d: x.told() for d, x in self.days.items()})
        try:
            pc.keep(self.path, text)
        except pc.Trouble:                      # a full disk: it is counted on, and tried again
            self.dirty = True

    def today(self):
        return self.days.setdefault(day(), Count())

    # ---- a call ---------------------------------------------------------------
    def begin(self):
        with self.lock:
            self.stop()
            self.now = Count()

    def live(self):
        with self.lock:
            self.since = time.monotonic()

    def tick(self):
        if self.since is not None:
            now = time.monotonic()
            for c in (self.now, self.today()):
                c.call += now - self.since
            self.since, self.dirty = now, True

    def stop(self):
        with self.lock:
            self.tick()
            self.since = None

    # ---- questions and tokens ---------------------------------------------------
    def count(self, e, *n):
        for c in e["into"]:
            c.add(e["by"], *n)
        self.dirty = True

    @odd
    def spent(self, e, read, cached, wrote, more=True):
        """How many tokens an answer took, from the service itself. more: this comes on top of what it said about that answer before."""
        if e is None:
            return
        with self.lock:
            old = (0, 0, 0) if more or not e["tokens"] else e["tokens"].pop()
            new = tuple(int(x or 0) for x in (read, cached, wrote))
            e["tokens"].append(new)
            self.count(e, 0, *(a - b for a, b in zip(new, old)))

    def turn(self, by):
        """One question to a model. by: for which service it counts."""
        with self.lock:
            e = dict(by=by, tokens=[], into=(self.now, self.today()))
            self.count(e, 1, 0, 0, 0)
        return e

    def forget(self):
        with self.lock:
            self.days, self.now, self.dirty = {}, Count(), False
            self.since = self.since and time.monotonic()

    # ---- his plans ----------------------------------------------------------------
    def plan(self, who, used):
        """used: (for which time, percent, when it starts again) for each limit, as the service itself says it."""
        with self.lock:
            for what, percent, again in used:
                self.plans.setdefault(who, {})[what] = dict(used=round(percent), again=again or 0)

    @odd
    def codex(self, limits):
        """A plan as Codex tells it: one limit or two for each kind of model."""
        out = []
        for s in limits:
            more = "" if s.get("limitId") in (None, "codex") else f", {s.get('limitName') or s['limitId']}"
            out += [(window(w.get("windowDurationMins")) + more, w["usedPercent"], w.get("resetsAt")) for w in (s.get("primary"), s.get("secondary")) if w]
        self.plan("ChatGPT", out)

    @odd
    def claude(self, info):
        """And as Claude Code tells it, after an answer."""
        name = lambda kind: window(dict(five_hour=300, seven_day=10080).get(kind)) if kind in ("five_hour", "seven_day") else "本周，" + kind.removeprefix("seven_day_").replace("_", " ")
        several = info.get("unifiedWindows") or ({info["rateLimitType"]: info} if info.get("rateLimitType") and info.get("utilization") is not None else {})
        self.plan("Claude", [(name(k), 100 * w["utilization"], w.get("resetsAt")) for k, w in several.items() if w.get("utilization") is not None])

    def current(self):
        """What is known about his plans and not over: after it started again nobody knows how much is used."""
        return [dict(who=who, what=what, **p) for who, all_ in self.plans.items() for what, p in all_.items() if not p["again"] or p["again"] > time.time()]

    def near(self):
        """A word for the bar when the end of a plan comes near. Once for each limit and step."""
        with self.lock:
            for p in self.current():
                level = next((x for x in NEAR if p["used"] >= x), None)
                before, again = self.warned.get((p["who"], p["what"]), (0, 0))
                if level and (level > before or p["again"] > again + 3600):     # the time at which it starts again is told a little differently each time
                    self.warned[p["who"], p["what"]] = level, p["again"]
                    return f"你的 {p['who']} 套餐{p['what']}已用 {p['used']}%"
        return ""

    # ---- for the page and for his ears ----------------------------------------------
    def week(self):
        out = Count()
        for x in self.days.values():
            out.call += x.call
            for who, n in x.by.items():
                out.add(who, *n)
        return out

    def look(self):
        with self.lock:
            self.tick()
            return dict(live=self.since is not None, call=self.now.told(), today=self.today().told(), week=self.week().told(), plans=self.current())

    def aloud(self):
        with self.lock:
            self.tick()
            say = lambda c, call: "，".join(x for x in (f"通话 {spell(c.call)}" if call and c.call >= 30 else "", asked(c)) if x) or "还没有"
            now, plans = f"本次通话：{spell(self.now.call)}，{asked(self.now)}。" if self.since is not None else "", self.current()
            return now + f"今天：{say(self.today(), True)}。" + "".join(f"你的 {p['who']} 套餐{p['what']}已用百分之{p['used']}。" for p in plans)


def asked(c):
    n, tokens = sum(x[0] for x in c.by.values()), sum(x[1] + x[3] for who, x in c.by.items() if who != HERE)
    return f"问模型 {n} 次" + (f"，{many(tokens)}令牌" if tokens else "")


def many(n):
    return f"约 {n / 1e6:.1f} 百万" if n >= 1e6 else f"约 {n / 1000:.0f} 千" if n >= 1000 else str(n)


def spell(seconds):
    n = round(seconds / 60) if seconds >= 90 else round(seconds)
    unit = "分钟" if seconds >= 90 else "秒"
    return f"{n} {unit}"


book = Book()
TAILS = queue.SimpleQueue()     # conversations whose program still has something to say behind its answer: the tokens, and what is left of the plan


def tails():
    """On a thread of its own, so that no answer waits for it. The next question to that conversation would have to read it first anyway."""
    while True:
        brain, lock = TAILS.get()
        with lock:
            try:
                brain.rest()
            except Exception:                   # it ended. Whoever asks it next hears that
                pass


threading.Thread(target=tails, daemon=True, name="meter").start()


def watch(brain, m):
    """The same brain, and every question to it is counted. m: its part of the setup."""
    way = "answer" if hasattr(brain, "answer") else "ask"          # where it has a number already: a stop counts from then on, also while the one before is still being read
    to, ask, lock, now = parts.goes(m), getattr(brain, way), threading.Lock(), [None]
    by = dict(claude="Claude", chatgpt="ChatGPT").get(m["use"]) or (to[:1].upper() + to[1:]).split(" (")[0].split(",")[0] or HERE
    brain.spent = lambda *a, **k: book.spent(now[0], *a, **k)

    def asked(text, on_text=None, picture=None):
        with lock:
            brain.rest()                        # what still comes belongs to the question before
            now[0] = book.turn(by)
            try:
                return ask(text, on_text, picture)
            finally:
                if brain.late:
                    TAILS.put((brain, lock))
    setattr(brain, way, asked)
    return brain


# ---- what he can say -------------------------------------------------------------
LATELY = r"(?: (?:so far|today|now|right now|this call|this week|in this call|on this call|(?:of )?(?:my )?(?:plan|limit|allowance|usage|tokens)))*"
USED = re.compile(rf"how (?:much|many (?:tokens|questions|minutes))(?: of my (?:plan|limit|allowance|usage|tokens))? (?:have i|did i|have we|did we) used?(?: up)?{LATELY}|how many tokens (?:have i|did i|have we|did we) (?:spen[dt]|burn(?:ed)?){LATELY}|"
                  rf"how much (?:of )?my (?:\w+ )?(?:plan|limit|allowance|usage) (?:is|do i have|have i got) (?:left|used|gone){LATELY}|(?:what is|what's|how is) my (?:usage|token use|token usage){LATELY}|"
                  r"how long (?:is this call|has this call (?:been(?: going(?: on)?| open)?|gone on)|have we been (?:talking|on (?:this|the) call))(?: (?:so far|now|already))?")
SHOW = re.compile(r"(?:open|show|show me|bring up) (?:the |my )?usage(?: page)?")
OWN = re.compile(r"(?:open|show|show me|bring up|go to|take me to) (?:your|terppilot's|terp pilot's|the terppilot|the terp pilot|terppilot|terp pilot) (?:own )?(?:settings|preferences|options)(?: page)?")
SENT = re.compile(r"(?:show me |tell me )?(?:exactly )?(?:what|everything)(?: that)? (?:did you send|have you sent|you(?:'ve| have)? sent|was sent|went) (?:to (?:the (?:cloud|model|internet)|openai|anthropic)|out of (?:this|my|the) (?:pc|computer))"
                  r"(?: (?:in|on|during) this call| so far)?")
QUIET = re.compile(r"(?:hang up|stop listening|end (?:the|this|my) call|close (?:the|this|my) call)(?: by yourself| automatically)? after (?P<span>[\w ]{3,30}?) (?:of|without) (?:quiet|silence|a word|talking|me talking)")
LONGEST = re.compile(r"(?:ask|check with) me (?:again )?(?:after|every) (?P<span>[\w ]{3,30}?) (?:of|on|in|into) (?:a |the |this |each |every )?calls?|limit (?:my |the |this |each |every )?calls? to (?P<to>[\w ]{3,30})")
FREE = re.compile(r"(?:(?:take|remove|drop) the limit (?:off|from|on|for)|don't limit) (?:my |the |this )?calls?|calls? without (?:a )?limit")
AGENTS = re.compile(r"(?:limit|cap) (?:my |the |your |all )?(?:background )?(?:agents|workers|agent|worker) (?:to|at|after) (?P<n>[\w ]{1,20}?) (?P<unit>minutes?|steps?)(?: each)?")


class Meter:
    DO, PROMPT = {"meter"}, ""      # no words for the planner: whatever is not understood here goes to it as before

    def __init__(self, host):
        self.host = host

    def quick(self, text, window):
        import reflex
        if USED.fullmatch(text):
            return dict(do="meter", act="used")
        if SHOW.fullmatch(text):
            return dict(do="meter", act="show", page="usage")
        if OWN.fullmatch(text):
            return dict(do="meter", act="show", page="settings")
        if SENT.fullmatch(text):
            return dict(do="meter", act="show", page="last")
        if FREE.fullmatch(text):
            return dict(do="meter", act="limit", what="longest", to=0)
        for what, rule in (("silence", QUIET), ("longest", LONGEST)):
            if (m := rule.fullmatch(text)) and (got := reflex.clock("timer for " + next(g for g in m.groups() if g))) and got[0] >= 60:
                return dict(do="meter", act="limit", what=what, to=round(got[0] / 60))
        if (m := AGENTS.fullmatch(text)) and (n := int(m["n"]) if m["n"].isdigit() else reflex.number(m["n"])):
            return dict(do="meter", act="limit", what="agent_" + m["unit"].rstrip("s") + "s", to=n)
        return None

    def serve(self, step, window=None):
        if step["act"] == "used":
            return book.aloud()
        if step["act"] == "show":
            self.host.shell("open-panel", page=step["page"])
            return "It is on your screen." + " Press Earlier for the requests before this one." * (step["page"] == "last")
        what = step["what"]
        n = max(AT_LEAST[what], min(AT_MOST[what], int(step["to"])))
        self.host.push(t="limit", what=what, to=n)
        time_ = f"{n} minute{'s' * (n != 1)}"
        return dict(silence=f"Okay, I hang up after {time_} in which nobody asks me anything.", longest=f"Okay, after {time_} of a call I ask whether to go on." if n else "Okay, calls have no limit now.",
                    agent_minutes=f"Okay, each agent gets {time_}.", agent_steps=f"Okay, each agent gets {n} steps.")[what]

    def told(self, step):
        return dict(used="Looked at what was used", show="Opened a page").get(step.get("act"), "Changed a limit")

    def around(self):
        return ""

    def stop(self):
        pass

    close = stop
