"""Counting out loud: "blue mugs, fourteen ... tea towels, six, no, sixteen". Every number lands in the right row of the open list, and a short voice says it back.

    heard_as()  what was heard, as names with numbers. No model, so it never makes anything up
    Rows        which row he means, by its words and by how they sound
    Grid, Book  the open list: a table in a page or a program, or a sheet in Excel or LibreOffice
    Count       the mode: from "let me count into this table" to "done"

It never stops him to ask. What is not certain (a name that is not in the list, two rows that fit, a cell with something in it, a number far too big)
is not written; the voice says "later", and when he is done it is asked, one after the other.
"""
import queue
import re
import threading
import time
import unicodedata
from types import SimpleNamespace as Bag

import access
import across
import gaming
import likely
import office
import page
import speech
import tongue
import undo
import words
from pc import Trouble

SURE, MAYBE, CLEAR = .16, .4, .15       # how far a name may be from what was heard to be written, to be asked about at the end, and how much farther the next one has to be. "Tea trowels" is .13 from "tea towels"
BIG = 5                         # so many times the old number is asked about
END = 'Say "done" to end'
ONE = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TEN = {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
SCALE = dict(hundred=100, thousand=1000, dozen=12)
SAID = {n: w for w, n in {**ONE, **TEN}.items()}
NONE = {"none", "nothing", "nil"}
UNITS = dict(gram="g", gramme="g", kilo="kg", kilogram="kg", milligram="mg", lb="lb", pound="lb", foot="ft", feet="ft", ounce="oz", liter="l", litre="l", centiliter="cl", centilitre="cl", milliliter="ml", millilitre="ml",
             millimeter="mm", millimetre="mm", centimeter="cm", centimetre="cm", meter="m", metre="m", watt="w", volt="v")
MARKS = set("absent present excused sick ill late missing passed failed".split())         # a teacher's column takes these as well as numbers
FILL = set("the a an and then um uh so okay ok next is are has have had got we there there's that's it it's its i i've with for of at about only just exactly pieces piece pcs units unit now yeah yes please".split())
AGAINST = {"no", "nope", "sorry", "wait", "oops", "actually", "correction", "rather"}
AGAINST2 = {("i", "mean"), ("i", "meant"), ("make", "that"), ("make", "it"), ("scratch", "that"), ("should", "be"), ("change", "that"), ("change", "it")}
MORE = {"more", "another", "plus", "extra"}
TOKEN = re.compile(r"\d{1,3}(?:,\d{3})+(?!\d)|\d+\.\d+|\d+|[^\W\d_]+(?:'[^\W\d_]+)?|[,.;]")

WHAT = r"(?:(?:the|my|our|a|this|today's) )?(?:\w+ )?(?:stock|inventory|marks?|grades?|scores?|points|numbers|counts?|shelf|shelves|attendance|results?|quantities|amounts|stock ?take)"
INTO = r"(?P<into%s> (?:in|into|to|for) (?:(?:the|my|this|that|our) )?(?:(?P<col%s>[\w ]{1,40}?) (?:column|field)(?: (?:of|in) .+)?|(?:(?:open|\w+) )?(?:table|list|sheet|spreadsheet|page|stock list)|here|it))?"
START = re.compile(r"(?P<bare>(?:(?:let me|let's|let us|i want to|i'll|i will|i'm going to|i'm gonna|we|start|begin|can i|help me) )*)(?:re)?count(?:ing)?(?: (?:out )?(?:loud|aloud))?(?: (?P<what1>" + WHAT + r"))?(?: (?:out )?(?:loud|aloud))?(?: (?:over|again))?" + INTO % (1, 1) +
                   r"|(?:do|start|let me do|let's do|begin) (?P<what2>(?:the|a|my|our) (?:stock ?|inventory |head)?count|(?:the |a )?(?:stock ?take|inventory))" + INTO % (2, 2) +
                   r"|(?:let me |i'll |i want to |let's )?(?:fill in|put in|enter|take|write(?: down| in)?|type in|(?:(?<=me )|(?<=i'll )|(?<=to ))(?:call|read)(?: out)?) (?P<what3>" + WHAT + r")(?: in| down)?(?: (?:as|while|when) (?:i|we) (?:say|call|read|count|shout)(?: (?:them|it))?(?: out)?(?: loud)?| (?:out )?(?:loud|aloud))" + INTO % (3, 3))
LOOSE = re.compile(r"\b(?:count(?:ing)?\b.*\b(?:into|loud|aloud|stock|shelf|shelves|table|list|sheet|column)|stock ?take|inventory|(?:marks|grades|scores|numbers) out|(?:as|while) (?:i|we) (?:say|call|read|count|shout))\b", re.I)
HEAD = re.compile(r"\b(?:counted|counts?|actual|qty|quantity|number|amount|marks?|grades?|scores?|points|results?|today|new|stock|on hand|attendance)\b", re.I)
OLD = re.compile(r"\b(?:last|prev\w*|old|before|expected|system|book|should|par|ordered|stock|on hand|yesterday)\b", re.I)
ASIDE = re.compile(r"\b(?:notes?|comments?|remarks?|e-?mails?|phone|address)\b", re.I)          # no numbers go in there unless he names it
NAME = re.compile(r"\b(?:names?|items?|products?|articles?|students?|pupils?|descriptions?|what|who|child|guest|player|title)\b", re.I)
PART = re.compile(r"\b(?:first|given|last|family|sur) ?names?\b|^(?:first|last)$", re.I)
SUMS = {"total", "totals", "sum", "subtotal", "grand total", "average", "all"}
PAINTED = re.compile(r"Google Sheets|Excel for the web|Microsoft Excel Online|\.xlsx? .*(?:SharePoint|OneDrive)", re.I)
NOLIST = "I see no list here that I can write into. Open it and say it again"

DONE = re.compile(r"(?:(?:okay|ok|and|now|terp|that's it) )*(?:finished|i'm finished|(?:stop|end|finish)(?: the)? count(?:ing)?|that's everything|that was (?:it|all|everything)|all counted)$")
BACK = re.compile(r"(?:(?:no|okay|wait|oh|please|sorry) )*(?:undo|take)(?: (?:that|it|this|the last(?: one)?))?(?: (?:back|again|out))?$")
SKIP = re.compile(r"(?:(?:okay|no|just|please|we) )*(?:skip|next one|leave|forget|ignore|drop|keep)(?: (?:it|that|this|that one|this one|it out|that out|it empty|that row))?$|neither(?: of them)?$|none of (?:them|those)$|(?:i )?don't know$")
LEFT = re.compile(r"(?:what|which|who)(?:'s| is| are)? ?(?:ones? )?(?:is |are )?(?:left|missing|still (?:empty|missing|open)|empty|not (?:done|counted))(?: (?:now|still|over))?$")
AGAIN = re.compile(r"(?:(?:can you )?(?:say|repeat) (?:that|it)(?: again)?|what was that|again|pardon|come again)$")
NTH = dict(first=0, second=1, third=2, fourth=3, last=-1)


# ---- numbers and words ------------------------------------------------------------
def tokens(text, marks=False):
    """The words and numbers, and with marks the commas and full stops too."""
    text = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", unicodedata.normalize("NFKC", str(text)).casefold().replace("\u2019", "'"))
    return [t.replace(",", "") or t for t in TOKEN.findall(text) if marks or t not in ",.;"]


class Lead(str):
    """A number in front of a name that can be a part of it, as in "three ring binders"."""


def stem(w):
    """"Mug" and "mugs", "knife" and "knives" are one word here."""
    w = re.sub(r"'s?$", "", w)
    if len(w) < 4:
        return w
    for end, to in ((r"ies$", "y"), (r"(?:ves|fe)$", "f"), (r"(?:(?<=[sxz])|(?<=ch)|(?<=sh))es$", ""), (r"(?<!s)s$", "")):
        if re.search(end, w):
            return re.sub(end, to, w)
    return w


def unit(w):
    """A word behind a number: the list says 500g, and he says 500 grams."""
    return UNITS.get(w.removesuffix("s"), stem(w))


def small(t, i):
    """A number below a hundred, or digits: (it, where it ends)."""
    w = t[i] if i < len(t) else ""
    if w[:1].isdecimal():
        return float(w) if "." in w else int(w), i + 1
    if w in TEN:
        more = ONE.get(t[i + 1], 0) if i + 1 < len(t) else 0
        return (TEN[w] + more, i + 2) if 0 < more < 10 else (TEN[w], i + 1)
    return (ONE[w], i + 1) if w in ONE else None


def number(t, i):
    """The number that begins there and where it ends, or nothing: "a hundred and five", "two dozen", "three point five", "12 and a half"."""
    if t[i:i + 3] == ["half", "a", "dozen"]:
        return 6, i + 3
    got = small(t, i) or ((1, i + (t[i] != "dozen")) if t[i] == "dozen" or t[i] in ("a", "an") and t[i + 1:i + 2] and t[i + 1] in SCALE else None)
    if not got:
        return None
    (now, i), whole = got, 0
    while i < len(t) and t[i] in SCALE:
        now, big, i = now * SCALE[t[i]], t[i], i + 1
        if big == "thousand":
            whole, now = whole + now, 0
        rest = small(t, i + (t[i:i + 1] == ["and"])) if big != "dozen" else None
        if rest and isinstance(rest[0], int) and rest[0] < SCALE[big]:
            now, i = now + rest[0], rest[1]
    now += whole
    if t[i:i + 3] == ["and", "a", "half"]:
        return now + .5, i + 3
    if t[i:i + 1] == ["point"] and isinstance(now, int):
        after, k = "", i + 1
        while k < len(t) and (t[k].isdecimal() or ONE.get(t[k], 10) < 10):
            after, k = after + (t[k] if t[k].isdecimal() else str(ONE[t[k]])), k + 1
        if after:
            return float(f"{now}.{after}"), k
    return now, i


def one_of(run, apart):
    """Several numbers behind each other. Counting along ("one, two, three") ends at the last one, and "one four" is how the voice says 14. Otherwise he has to say which.
    apart: there was a pause between them."""
    if len(set(run)) == 1:
        return run[0]
    if any(isinstance(v, (str, float)) for v in run):
        return run
    if len(run) > 2 and run[0] == 1 and run == list(range(1, len(run) + 1)):
        return run[-1]
    if all(v < 10 for v in run) and run[0] and run != [1, 2]:
        whole = int("".join(map(str, run)))
        return run if apart and told(whole) != " ".join(SAID[v] for v in run) else whole          # "one, four" is still 14, and "five, six" is not 56
    return run[0] * 100 + run[1] if len(run) == 2 and 0 < run[0] < 10 <= run[1] < 100 and not apart else run


def run_of(t, i):
    """The words from there on, up to a number, a pause or a correction."""
    return t[i:next((k for k in range(i, len(t)) if t[k] in ",.;" or t[k] in AGAINST or t[k] in ("and", "not") or number(t, k)), len(t))]


def heard_as(text, rows, waiting=False):
    """What he said, one after the other: Bag(name, value, add, fix). name: the words of a row, or none for "the next one". value: a number, a mark, None when only a row was named,
    or a list when it is not clear which number. add: so many more. fix: it takes the place of what he said before. waiting: a row was named already, so a number belongs to that one."""
    t, seq, i = tokens(text, True), [], 0
    last = next((w for w in reversed(t) if w not in ",.;" and w not in FILL), "")
    ends = last in SCALE or bool(number([last], 0))         # is a number the last thing he said
    while i < len(t):
        w, two = t[i], tuple(t[i:i + 2])
        if w in ",.;" or w == "and" and seq[-1:] and seq[-1][0] == "n":
            seq[-1:] and seq[-1][0] == "n" and seq.append(("pause", None))
            i += 1
            continue
        if got := number(t, i):
            raw = "".join(t[i:got[1]]) if w[0].isdecimal() else str(got[0])
            name = [x for _, x in seq[next((k + 1 for k in range(len(seq) - 1, -1, -1) if seq[k][0] != "w"), 0):]]
            after = unit(t[got[1]]) if got[1] < len(t) else None
            word = "" if got[1] > i + 1 else SAID.get(got[0], "") if w[0].isdecimal() else w         # the list can write it in letters
            fresh = not name or t[i - 1] in ",.;" and not (seq[0][0] == "n" and not waiting and not ends)         # no other name is open. In "five mugs, three pans" the number comes first
            if rows.numbered(name, raw, after):
                seq.append(("w", raw))                      # "screws 5 mm, forty": the five is part of the name
            elif name and rows.numbered(name, word, stem(t[got[1]]) if got[1] < len(t) else None):
                seq.append(("w", word))                     # "phase two, forty"
            elif word and fresh and (part := rows.leads((raw, word), run_of(t, got[1]))):
                seq.append(("w", part if seq[-1:] and seq[-1][0] == "n" else Lead(part)))           # "three-ring binders, twelve"
            elif seq[-1:] == [("not", None)]:
                seq[-1] = "no", None                        # "sixteen, not six"
            else:
                seq.append(("n", got[0]))
            i = got[1]
            continue
        i += 1
        if stem(w) in rows.words and w not in FILL:
            seq.append(("w", w))
        elif two in AGAINST2:
            seq.append(("no", None)); i += 1
        elif w == "not" or w in AGAINST:
            seq.append(("not" if w == "not" else "no", None))
        elif w in MORE:
            seq.insert(len(seq) - ([x[0] for x in seq[-2:]] == ["pause", "n"]), ("more", None))         # "five. And two more"
        elif w in NONE or w in MARKS:
            seq.append(("n", 0 if w in NONE else w))
        elif w in words.SOUNDS and seq[-1:] and seq[-1][0] == "w" and not any(x not in ",.;" for x in t[i:]):
            seq.append(("n", ONE[words.SOUNDS[w]]))         # "tea towels, for" at the very end is a four
        elif w not in FILL:
            seq.append(("w", w))
    joined = []                                             # words that belong together, and numbers behind each other: [kind, them, was there a pause]
    for kind, x in seq:
        if kind == "pause":
            joined[-1][2] = joined[-1][2] or "open"
        elif joined and joined[-1][0] == kind and kind in "wn":
            joined[-1][1].append(x)
            joined[-1][2] = bool(joined[-1][2])
        else:
            if joined and joined[-1][2] == "open":
                joined[-1][2] = False
            joined.append([kind, [x], False])
    glued = all(seq[k + 1:k + 2] and seq[k + 1][0] == "w" for k, x in enumerate(seq) if x[0] == "n")           # "three ring binders and six tea towels": no pause behind the six
    unsure = (not waiting and len(joined) > 1 and joined[-1][0] == "w" and {x[0] for x in joined} == {"n", "w"} and
              (bool(rows.counted(joined[0][1])) or glued and len(joined[0][1]) > 1 and isinstance(joined[0][1][0], Lead)))
    if unsure:                                              # "three ring binders, six tea towels": each number can be for the name in front of it or for the one behind it
        part, *rest = joined[0][1]
        joined[:1] = ["n", [number([part], 0)[0]], False], ["w", rest, joined[0][2]]
    if not waiting and joined and joined[0][0] == "n" and joined[-1][0] == "w" and {x[0] for x in joined} == {"n", "w"}:
        joined = [x for k in range(0, len(joined), 2) for x in (joined[k + 1], joined[k])]          # "fourteen blue mugs, six tea towels"
    out, name, fix, add = [], [], False, False
    for k, (kind, x, apart) in enumerate(joined):
        if kind == "w":
            name = x
        elif kind == "more":
            if out and not name and joined[k + 1:k + 2] and joined[k + 1][0] != "n" or out and not name and not joined[k + 1:]:
                out[-1].add = True                          # "two more blue mugs"
            else:
                add = True
        elif kind != "n":
            if name and out and not out[-1].name:
                out[-1].name, name = name, []               # "fourteen blue mugs, no, red mugs"
            fix = fix or not name                           # "blue mugs, make that fifteen" is no correction of the row before
        else:
            new = Bag(name=name, value=one_of(x, apart is True), add=add, fix=fix)
            if unsure and not isinstance(new.value, list):
                new.value = [new.value]                     # that is asked about at the end
            if fix and out and out[-1].value is not None:           # said and taken back in one breath
                new.name, new.fix = name or out[-1].name, out[-1].fix
                out.pop()
            out.append(new)
            name, fix, add = [], False, False
    if name and out and out[-1].value is not None and (fix or out[-1].add and not out[-1].name):
        out[-1].name = name
    elif name or fix and not out:
        out.append(Bag(name=name, value=None, add=False, fix=fix))
    return out


def told(value):
    """As it is said back. Fourteen and forty sound alike, so these come digit by digit."""
    if isinstance(value, int) and value < 0:
        return "minus " + told(-value)       # a cell can hold -40: % 100 made it look like a round ten, and int("-") raised where it is said back
    if isinstance(value, int) and (13 <= value % 100 <= 19 or value % 100 >= 30 and value % 10 == 0):
        return " ".join(SAID[int(x)] for x in str(value))
    return SAID[value] if value in SAID else written(value)


def told_text(text):
    """What stands in a cell: a number as it is said back, anything else as it is."""
    n = amount(text)
    return told(int(n)) if n is not None and n >= 0 and n == int(n) else words.shown(text)[:60]


def written(value):
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        return str(value)       # adding to a cell near 1e308 can overflow to inf, and int() of it (or of nan) would raise where the number is written or said back
    return value if isinstance(value, str) else str(int(value)) if value == int(value) else str(round(value, 4))


def amount(text):
    try:
        got = float(re.sub(r"[\s,$\u20ac\u00a3]", "", str(text)))
    except ValueError:
        return None
    return got if got == got and got not in (float("inf"), float("-inf")) else None       # a cell that says inf, nan or 1e999 is no amount: int() of it would raise where it is said back


def listed(some, last="and"):
    return some[0] if len(some) == 1 else ", ".join(some[:-1]) + f" {last} {some[-1]}"


# ---- the rows --------------------------------------------------------------------
class Rows:
    """Each row: r, where it is in the list; label, what it is called; short, as much of that as it takes to tell it from the others; more, the other words in it."""

    def __init__(self, found, before=()):
        """found: (r, label, other texts) for each row. before: the rows as they were; one that is still there stays the same object, also when it has moved."""
        old, self.all = {}, []
        for b in before:
            old.setdefault(b.label, []).append(b)
            b.r = None
        for r, label, more in found:
            row = old[label].pop(0) if old.get(label) else Bag(label=label, was="", old=None)
            row.r, row.key, row.more = r, self.key(label), {stem(w) for x in more for w in tokens(x)}
            self.all.append(row)
        self.words, self.keys = {w for x in self.all for w in x.key}, {x.key for x in self.all}
        self.pairs, begins = {p for x in self.all for p in zip(x.key, x.key[1:])}, {}
        for x in self.all:
            said = x.label.split()
            for n in range(1, len(said) + 1):
                begins[tuple(said[:n])] = begins.get(tuple(said[:n]), 0) + 1
        for x in self.all:
            said = x.label.split()
            x.short = " ".join(said[:next((n for n in range(min(4, len(said)), len(said) + 1) if begins[tuple(said[:n])] == 1), len(said))]).strip(" ,;:-")
        self.sounds = likely.Sounds([x.label for x in self.all])

    @staticmethod
    def key(text):
        t = tokens(text)
        return tuple(unit(w) if n and t[n - 1][-1:].isdecimal() else stem(w) for n, w in enumerate(t) if w not in FILL) or tuple(t)

    def numbered(self, name, raw, after):
        """Is this number a part of the name? "Screws 5 mm", "10 inch pan", "pump 2"."""
        name = self.key(" ".join(name))
        return bool((raw, after) in self.pairs and (not name or (name[-1], raw) in self.pairs) or
                    name + (raw,) in self.keys and name not in self.keys)

    def leads(self, said, run):
        """The number that a name in the list begins with, as it is written there: "three ring binders", "2 ply toilet paper". Nothing if the words behind it fit another row better: "two door handles".
        said: that number in digits and in letters. run: the words behind it."""
        for w in said if run else ():
            pair = w, (unit if w[-1:].isdecimal() else stem)(run[0])
            if pair in self.pairs:
                own = lambda x: pair in zip(x.key, x.key[1:])
                (hits, sure), (rest, other) = self.find([w, *run]), self.find(run)
                if sure and all(map(own, hits)) or not other or any(map(own, rest)):
                    return w

    def counted(self, name):
        """The rows it can be as well if the number in front is no part of the name: "three ring binders", and the list has ring binders too."""
        if len(name) < 2 or not isinstance(name[0], Lead):
            return []
        hits, (rest, sure) = self.find([str(name[0]), *name[1:]])[0], self.find(name[1:])
        before = lambda x: next((a for a, b in zip(x.key, x.key[1:]) if b in (stem(name[1]), unit(name[1]))), "")         # four-ring binders are not meant
        return [x for x in rest if sure and x not in hits and not number([before(x)], 0)]

    def find(self, name):
        """(the rows it can be, is that certain). One row and not certain: it only sounds a little like it."""
        if more := self.counted(name):
            return self.find([str(name[0]), *name[1:]])[0] + more, False
        key = self.key(" ".join(name))
        if not key or not self.all:
            return [], False
        have = set(key)
        for fits in (lambda x: x.key == key, lambda x: set(x.key) == have, lambda x: have & set(x.key) and have <= set(x.key) | x.more):
            if hits := [x for x in self.all if fits(x)]:
                return hits, True
        far = self.sounds.near(likely.sound(" ".join(name)))
        at = far.argsort()
        best, size = far[at[0]], self.sounds.size[at[0]]
        if best <= MAYBE and size:                          # one swapped sound makes another name out of a short one: Dan and Don
            near = [self.all[i] for i in at if far[i] <= best + .1][:4]
            return near, bool(len(near) == 1 and best <= (SURE if size > 5 else .05) and (len(at) < 2 or far[at[1]] > best + CLEAR))
        return [x for x in self.all if set(x.key) < have][:4], False           # "the blue mugs from the back"


# ---- the open list ---------------------------------------------------------------
class Grid:
    """A table as Windows describes it, in a page or a program."""

    def __init__(self, host, window):
        # The cells are written the way across.py does it, one at a time and each read back. No request is running that "stop" could end: that ends the count
        self.window, self.pen = window, across.Across(Bag(terppilot=Bag(check=lambda: None)))
        self.pen.arrived = self.arrived
        found = self.look()
        fit = [n for n, t in enumerate(found) if any(self.takes(t))]
        if not fit:
            raise Trouble("I cannot count into Google Sheets or Excel on the web yet. Open the list in Excel or LibreOffice" if PAINTED.search(getattr(window, "title", "") or "") else NOLIST)
        self.nr = max(fit, key=lambda n: len(found[n].rows))
        self.t = self.named(found[self.nr])

    def look(self):
        self.window.read()                      # finds the page, and refuses one that he keeps private
        return across.tables(self.window, "this window")

    @staticmethod
    def named(t):
        t.name = "that list"
        return t.all()

    @staticmethod
    def takes(t):
        """Which columns take text. A sheet that is worked in by clicking says nothing about it, so all of them may."""
        box = {c for (_, c), x in t.cells.items() if x["box"]}
        return [c in box or t.sheet and not box for c in range(t.wide)] if t.wide > 1 else []

    def load(self):
        """(what the columns are called, [(row, its texts)], which columns take text)."""
        t = self.t
        head, whole = int(t.lettered), lambda r: [t.text(r, c) for c in range(t.wide)]
        return whole(t.row(1)) if head else t.heads, [(t.row(n), whole(t.row(n))) for n in t.rows if n > head], self.takes(t)

    def again(self):
        """The list is not where it was: sorted, drawn anew, or the page was loaded again."""
        heads = self.t.heads
        try:
            if self.t.read().heads == heads:
                return
        except (page.comtypes.COMError, ValueError, AttributeError):
            pass
        found = [t for t in self.look() if t.heads == heads]
        if not found:
            raise Trouble("I cannot see the list any more")
        self.t = self.named(found[min(self.nr, len(found) - 1)])

    def now(self, r):
        """This row as it stands there now."""
        at = [(r, c) for c in range(self.t.wide)]
        self.pen.reach(self.t, self.window, at)
        return [self.t.text(*x) for x in at]

    def write(self, r, c, text):
        if self.t.cells.get((r, c), {}).get("shut"):
            raise Trouble("that cell cannot be typed into")
        self.pen.back = [(None, None, {})]
        self.pen.put(self.t, self.window, {(r, c): text})
        return self.t.text(r, c)

    def arrived(self, to, want):
        end = time.perf_counter() + .6
        while True:
            to.read(only=want)
            if all(across.alike(v, to.text(*at)) for at, v in want.items()):
                return True
            if time.perf_counter() > end:
                return False
            time.sleep(.015)


class Book:
    """The sheet that is open in Excel or LibreOffice, by way of office.py."""

    def __init__(self, host, window):
        self.window, self.office = window, host.office
        self.sheet = self.office.ask(window, lambda app: app.title() if hasattr(app, "sheet") else None)
        if not self.sheet:
            raise Trouble(NOLIST)

    def ask(self, f):
        def work(app):
            if app is None or self.sheet not in app.names():
                raise Trouble("I cannot see the list any more")
            app.on(self.sheet)
            return f(app)
        return self.office.ask(self.window, work)

    @staticmethod
    def texts(row):
        return [across.flat(written(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v) for v in row]

    def load(self):
        def read(app):
            if app.shut():
                raise Trouble("this sheet is protected, so I cannot write into it")
            end, marked = app.used(), app.marked()
            box = app.region(*marked[:2]) if marked else (0, 0, 0, 0)
            if box[2] - box[0] < 2 or box[3] == box[1]:     # the cursor is not in the list
                box = 0, 0, *end[2:]
            self.first, self.wide = box[0], min(box[3], 40)
            return app.values((box[0], 0, min(box[2], box[0] + 3000), self.wide))
        rows = [self.texts(row) for row in self.ask(read)]
        head = next((i for i, row in enumerate(rows[:10]) if sum(bool(x) and amount(x) is None for x in row) > 1), None)
        if head is None:
            raise Trouble("I see no heading over these columns, so I do not know where the numbers go")
        return rows[head], [(self.first + head + 1 + i, row) for i, row in enumerate(rows[head + 1:])], list(map(bool, rows[head]))

    def again(self):
        pass                                    # load() reads all of it anyway

    def now(self, r):
        return self.texts(self.ask(lambda app: app.values((r, 0, r, self.wide)))[0])

    def write(self, r, c, text):
        def go(app):
            if str(app.formulas((r, c, r, c))[0][0])[:1] == "=":
                raise Trouble("there is a formula in that cell")
            with app.turn("TerpPilot: count"):
                app.write((r, c, r, c), [[office.cooked(text)[0]]])
        self.ask(go)
        return self.now(r)[c]


# ---- the mode ----------------------------------------------------------------------
class Names:
    """What the ears take for likely while he counts: the rows, and not what else is on the screen."""

    def __init__(self, rows):
        self.likely = likely.Likely([x.label for x in rows])

    def look(self):
        pass

    def mend(self, text, judge, spare):
        return self.likely.mend(text, judge, spare)


class Count:
    DO, PROMPT = {"count"}, ""          # the planner is told in around, and only when his words are about counting

    def __init__(self, host):
        self.host, self.on, self.mouth, self.kept, self.lock = host, False, None, None, threading.RLock()       # kept: what was still open when the last count was stopped, and in which list
        self.clear()

    def clear(self):
        self.phrases, self.done, self.doubts, self.lost = queue.Queue(), [], [], []         # done: each number that is in, as Bag(row, value, was, text)
        self.asking = self.last = self.stood = self.at = self.col = self.old = None      # asking: the doubt he is being asked about, only at the end; last: the number or doubt that "no, sixteen" is about; at: the row that was filled last
        self.head, self.line, self.back = "", "", ""                        # line: what the bar shows; back: what is being said back
        self.waiting, self.unsaid, self.loud, self.over, self.ending, self.held, self.cut = [], {}, 0.0, False, False, False, False          # waiting: a row he named, whose number is still to come; unsaid: lines that were not heard to their end, because he talked (cut); held: he talks to somebody else

    # ---- what the program asks an add-on ---------------------------------------
    def quick(self, text, window):
        m = None if self.on else START.fullmatch(text)
        if not m or m["bare"] == "" and not re.search(r"\b(?:loud|aloud|into)\b", text):         # "count this list" asks for a number, not to be listened to
            return None
        part = lambda name: next((m[f"{name}{n}"] for n in (1, 2, 3) if m[f"{name}{n}"]), None)
        return dict(do="count", **{k: v for k, v in (("column", part("col")), ("what", part("what")), ("more", not part("into"))) if v})

    def around(self):
        return ('He may want to call out names and numbers that go into the list in front, row by row: {"do":"count"}, with "column":"Counted" if he names one. From then on it listens by itself, so end with done.'
                if self.host.said and not self.on and LOOSE.search(self.host.said) else "")

    outcome = property(lambda self: self.line)

    def told(self, step):
        return self.line

    def busy(self):
        return self.on

    def stop(self):
        self.ending = False
        self.mouth and self.mouth.hush()
        self.end("Stopped. " + self.sum() if self.done else "Stopped")

    def close(self):
        self.stop()
        if self.mouth:
            self.mouth.close()

    # ---- beginning -------------------------------------------------------------
    def serve(self, step, window):
        s = self.host.s
        if self.on:
            return None
        if s.state != "live":
            raise Trouble("press Talk first, then say it again: I have to hear you for that")
        if why := s.no_ears():
            raise Trouble(why)
        if window is None:
            raise Trouble("there is no list in front")
        if shut := gaming.closed(window.at["window_id"]):                      # private, or a game
            raise Trouble(shut)
        if s.terppilot.risk(dict(do="set", id=None, value="1"), window):           # where every line has to be agreed to, a number called across the room is not enough
            raise Trouble("I do not write into this program without asking each time, so I cannot count into it")
        self.clear()
        self.job = undo.past(self.host).job if undo.past(self.host) else None
        self.list = (Book if office.Office.fits(window) and "office" in self.host.addons else Grid)(self.host, window)
        self.heads, self.body, takes = self.list.load()
        self.names = self.name_by()
        self.rows = Rows(self.named())
        if not self.rows.all:
            raise Trouble(NOLIST)
        fits = self.fitting(takes, step)
        with self.lock:
            if not s.alone and not self.mouth:              # the live voice takes a second and words it its own way
                s.mouth = self.mouth = speech.LocalVoice(self.spoke, self.host.push)
            self.voice = s.voice if s.alone else self.mouth
            s.alone or self.voice.start(None)
            self.ears = s.ears.names, s.ears.whole, s.ears.longest, s.ears.apart
            s.ears.names, s.ears.whole, s.ears.longest = Names(self.rows.all), True, 28 * 16000         # twelve things in one breath are one long phrase
            s.ears.apart = lambda: bool(self.voice.saying) or time.perf_counter() < s.stilled + 1
            self.on = True
            s.set_mode("count", "One moment", "")
            threading.Thread(target=self.work, args=(self.phrases,), daemon=True).start()
        if len(fits) > 1:
            self.ask(Bag(kind="column", fits=fits, tries=0))
        else:
            self.into(fits[0])

    def spoke(self, kind, data):
        """What becomes of a line that was said here while ChatGPT's voice has the call."""
        if kind == "said" and data["final"]:
            self.host.s.stilled = time.perf_counter()
        elif kind == "note":
            self.host.log("note", text=data)
        elif kind == "served":
            self.host.s.served(*data)

    def name_by(self):
        """Which columns say what a row is called: the one with the most words, and with a first and a last name both."""
        def worth(c):
            texts = [row[c] for _, row in self.body if row[c]]
            named = [x for x in texts if re.search(r"[^\W\d_]{2}", x) and x.casefold() not in MARKS]
            plain = sum(not re.search(r"\d", w) for x in named for w in x.split()) / max(1, len(named))
            return len(set(named)) * (1 + plain) * (3 if NAME.search(self.heads[c]) else 1) if 2 * len(named) >= len(texts) else 0
        best = max(range(len(self.heads)), key=worth, default=0)
        if not self.body or not worth(best):
            raise Trouble("I see no names in this list, so I do not know which row is which")
        names = [c for c, h in enumerate(self.heads) if PART.search(h) and worth(c)] if PART.search(self.heads[best]) else [best]
        for c in range(len(self.heads)):                    # two rows with one name: the next column that tells them apart belongs to the name
            labels = [x for _, row in self.body if (x := self.label(row, names))]
            if len(set(labels)) == len(labels):
                break
            if c not in names and worth(c) and len({self.label(row, names + [c]) for _, row in self.body if self.label(row, names)}) > len(set(labels)):
                names.append(c)
        return names

    def label(self, row, names=None):
        return " ".join(row[c] for c in names or self.names if c < len(row) and row[c])

    def named(self):
        return [(r, self.label(row), [x for c, x in enumerate(row) if c not in self.names and c != self.col and re.search(r"[^\W\d_]{2}", x)])
                for r, row in self.body if self.label(row) and self.label(row).casefold().strip(" :") not in SUMS]

    def fitting(self, takes, step):
        """The columns the numbers can go into. One is certain, several are asked about."""
        named = {x.r for x in self.rows.all}
        rows, heads = [row for r, row in self.body if r in named], self.heads
        may = [c for c, ok in enumerate(takes) if ok and c not in self.names]
        if not may:
            raise Trouble("I see no column in this list that takes a number")
        said = lambda want: [c for c in may if want and set(Rows.key(want)) <= set(Rows.key(heads[c]))]
        if want := step.get("column"):
            exact = [c for c in may if Rows.key(heads[c]) == Rows.key(str(want))]
            if hits := exact if len(exact) == 1 else said(str(want)):
                return hits
            raise Trouble(f"there is no column called {want} that takes a number, only {listed([heads[c] or 'one without a name' for c in may][:6])}")
        if len(hits := said(re.sub(r"\b(?:the|my|our|a|this|today's|stock|numbers?|counts?)\b", "", str(step.get("what") or "")).strip())) == 1:
            return hits
        free = [c for c in may if not ASIDE.search(heads[c]) and all(not row[c] or amount(row[c]) is not None or row[c].casefold() in MARKS for row in rows)]        # nothing but numbers, or nothing at all
        empty = [c for c in free if not any(row[c] for row in rows)]
        called = [c for c in free if HEAD.search(heads[c]) and not OLD.search(re.sub(r"(?i)stock|on hand", "", heads[c]))]
        some_left = [c for c in free if heads[c] and not all(row[c] for row in rows)]
        for some in ([c for c in empty if c in called], [*(c for c in called if c in some_left), *empty] if len(empty) == 1 else [], [c for c in called if c in some_left], some_left, called, free):
            if some:
                return some[:4]
        return may[:4]

    def into(self, col):
        self.col, self.head = col, self.heads[col] or "the empty column"
        rows = dict(self.body)
        self.old = next((c for c, h in enumerate(self.heads) if c not in (col, *self.names) and OLD.search(h) and any(amount(row[c]) for row in rows.values())), None)
        for x in self.rows.all:
            x.was, x.old = rows[x.r][col], amount(rows[x.r][self.old]) if self.old is not None else None
        full = sum(bool(x.was) for x in self.rows.all)
        if full > max(2, .8 * len(self.rows.all)) and not self.over:
            return self.ask(Bag(kind="over", full=full, tries=0))
        if self.kept and self.kept[0] == (self.heads, self.head):               # he was stopped in the middle: what was open then is still open
            by = {x.label: x for x in self.rows.all}
            for d in self.kept[1]:
                d.fits, d.tries = [by[x.label] for x in d.fits if x.label in by], 0
                d.row = by.get(d.row.label) if d.row else None
                d.kind = "unknown" if d.kind in ("two", "guess") and not d.fits else d.kind
                d.row and d.row.was or self.doubts.append(d)
        self.kept = self.asking = None
        self.show(f"Counting into {self.head}")
        self.say(f"Counting into {self.head}. Go ahead.")

    # ---- what he says ------------------------------------------------------------
    def listen(self, text, began, typed=False):
        """One phrase."""
        s = self.host.s
        s.his = time.time()
        over, loud = self.back if not typed and (self.voice.saying or began < s.stilled + .3) else "", s.ears.peak
        quiet = bool(over) and loud < .6 * self.loud        # its own voice, as the microphone hears it, and not he
        if over and (loud < .3 * self.loud or (set(self.spelled(text)) <= set(self.spelled(over)) if quiet or not self.loud else self.echo(text, over))):
            return self.voice.go_on()
        text = self.his(text, over) if over else text
        if not over and not typed:
            self.loud = (self.loud + loud) / 2 if self.loud else loud
        self.hush()
        if words.is_stop(text) and words.mode(text) != "hold":        # not behind what is still to be written
            return s.stop()
        self.phrases.put((text, began))

    def echo(self, text, over):
        """Exactly a line it is saying, name and number, however loud: that number is in already."""
        said = [(self.rows.key(" ".join(x.name)), x.value) for x in heard_as(over, self.rows)]
        mine = [(self.rows.key(" ".join(x.name)), x.value) for x in heard_as(text, self.rows) if not x.fix]
        return bool(mine) and not self.asking and all(x[0] and x in said for x in mine)

    def his(self, text, over):
        """Without the words of the voice in front of his ("eleven. Storage jars"), and without its number beside his."""
        t, own, parts, i = tokens(text, True), set(self.spelled(over)), [], 0            # parts: (the words, a number or not, is it something it is saying)
        while i < len(t):
            got = number(t, i)
            end = got[1] if got else i + 1
            t[i] in ",.;" or parts.append((" ".join(t[i:end]), got and got[0], (str(got[0]) if got else stem(t[i])) in own))
            i = end
        for a, b in reversed(list(zip(parts, parts[1:]))):
            if a[1] is not None and b[1] is not None and a[2] != b[2] and max(a[1], b[1]) > 9:         # "one six" is a number spelled out
                parts.remove(a if a[2] else b)
        skip = next((n for n, x in enumerate(parts) if not x[2]), 0)
        named = lambda some: next(iter(heard_as(" ".join(x[0] for x in some), self.rows)), Bag(name=[])).name
        sure = lambda name: bool(name) and self.rows.find(name)[1] and len(self.rows.find(name)[0]) == 1
        if skip and parts[skip][1] is None and (parts[0][1] is not None or not sure(named(parts)) and sure(named(parts[skip:]))):
            parts = parts[skip:]
        return " ".join(x[0] for x in parts) if len(parts) < len([x for x in t if x not in ",.;"]) else text

    @staticmethod
    def spelled(text):
        """The words, and each number also digit by digit, as the voice says it."""
        t, out, i = tokens(text), [], 0
        while i < len(t):
            got = number(t, i)
            out.append(str(got[0]) if got else stem(t[i]))
            i = got[1] if got else i + 1
        run = "".join(x for x in out if len(x) == 1 and x.isdecimal())
        return out + [run[i:j] for i in range(len(run)) for j in range(i + 1, min(i + 4, len(run)) + 1)]

    def work(self, phrases):
        """One phrase after the other, away from the ears: they must not wait for a cell."""
        page.client()
        while self.on and self.phrases is phrases:
            try:
                text, began = phrases.get(timeout=.5)
            except queue.Empty:
                continue
            try:
                if self.on and self.phrases is phrases:
                    self.take(text, began)
            except Exception as e:                      # one phrase that went wrong must not end the count
                self.host.log("note", text=f"count: {e!r}"[:300])
                self.show("That did not work. Say it again")
                self.say("That did not work. Say it again.")

    def take(self, text, began):
        said = " ".join(words.clean(tongue.en(text)))
        if self.held:                                   # "hold on", and he helps a customer
            if words.mode(said) == "back" or DONE.match(said) or words.DONE.match(said):
                self.held = False
                self.show("Counting again")
                self.say("Go ahead.")
            return
        if words.mode(said) == "hold":
            self.held = True
            return self.show("On hold", 'Say "I\'m back"')
        if self.asking and began > self.asking.at + .3:         # what he said before the question was put is no answer to it
            return self.answer(text, said)
        if self.col is None:
            return
        if words.DONE.match(said) or DONE.match(said):
            return self.finish()
        if BACK.match(said) or words.SCRATCH.match(said):
            return self.take_back()
        if SKIP.match(said):
            at = self.next()
            self.at, self.waiting = at or self.at, []
            return self.show(f"Left out {at.short}") if at else None
        if LEFT.match(said):
            return self.say(self.sum())
        if AGAIN.match(said):
            return self.say(self.back)
        got = heard_as(text, self.rows, bool(self.waiting) and not self.rows.counted(self.waiting))
        if got and got[0].fix and not got[0].name and got[0].value is None:         # "No." and nothing behind it
            return self.take_back()
        got = [x for x in got if (len(x.name) < 6 or self.rows.find(x.name)[0]) and (not self.ending or x.name and x.value is not None)]          # after "done" there is no next row
        if not got:                                     # he talks to somebody else
            return self.show("Not a row: " + words.shown(text)[:60])
        if lines := [line for x in got if self.on and (line := self.one(x))]:        # after a stop not one more
            self.say(" ".join(lines))

    def one(self, x):
        """One name with its number. Gives what is said back."""
        name, before, gone = x.name or self.waiting, self.last, ""
        hits, sure = self.rows.find(name) if name else ([], False)
        if x.name and self.waiting and not (sure and len(hits) == 1):
            more, certain = self.rows.find(self.waiting + name)
            if more and (certain or not hits):
                name, hits, sure = self.waiting + name, more, certain          # "blue ... mugs, fourteen"
        if x.value is None and not (x.fix and before):              # only a name: its number comes next
            self.waiting = name
            return self.show(f"{hits[0].short if sure and len(hits) == 1 else ' '.join(name)} ...")
        x.fix, self.waiting = x.fix and bool(before) and not (self.waiting and not x.name), []         # "red mugs ... no, thirteen" is about the red mugs
        if x.fix:
            if x.value is None:
                x.value = before.value
            if not name:
                name, hits, sure = before.name, before.fits, before.sure
            other = hits[0] if len(hits) == 1 and sure and hits[0] is not before.row else None
            if before in self.doubts:                       # it takes the place of what he said just before, unless he puts right one from further up
                other and self.mine(other) or self.doubts.remove(before)
            elif other and not self.mine(other):
                self.reverse(before)
                gone = f"{before.row.short} is out. "
        elif not name:
            row = self.stood or before.row if x.add and (self.stood or before) else self.next()
            hits, sure = [row] if row else [], bool(row)
        try:
            line = self.settle(name, hits, sure, x.value, x.add, fix=x.fix)
        except Trouble as e:
            line = f"{hits[0].short if hits else ' '.join(name)} is not in: {e}."
            self.show(line)
        return gone + line

    def next(self):
        """The empty row after the last one."""
        rows, busy = self.rows.all, {id(d.row) for d in self.doubts if d.row}
        at = rows.index(self.at) + 1 if self.at in rows else 0
        return next((x for x in rows[at:] if (self.over or not x.was) and not self.mine(x) and id(x) not in busy), None)

    def mine(self, row):
        return next((d for d in reversed(self.done) if d.row is row), None)

    def settle(self, name, hits, sure, value, add=False, agreed=(), fix=False):
        """Writes it, if nothing speaks against it. Otherwise it is kept for the end. agreed: what he has said yes to: "big", "twice", or the text he saw in the filled cell."""
        row = hits[0] if len(hits) == 1 and sure else None
        doubt = lambda kind, **more: self.later(Bag(kind=kind, name=name, said=" ".join(name), fits=hits, row=row, sure=sure, value=value, add=add, tries=0, **more))
        if not row:
            return doubt("guess" if len(hits) == 1 else "two" if hits else "unknown" if name else "no row")
        if isinstance(value, list):
            return doubt("numbers")
        now, mine = self.there(row), self.mine(row)
        if now is None:
            return doubt("gone")
        mine = mine if mine and across.alike(mine.text, now) else None
        if add and isinstance(value, (int, float)) and amount(now) is not None:
            value = written(amount(now) + value)
            value = float(value) if "." in value else int(value)
        elif now and across.alike(self.form(value), now):
            self.at, self.last, self.stood = row, mine or self.last, row          # stood: it says that already, and "two more" is about this one
            return self.keep_line(row, value)
        if now and not mine and not self.over and ("filled", now) not in agreed:
            return doubt("filled", now=now)
        if mine and not add and not fix and self.last is not mine and "twice" not in agreed:
            return doubt("twice", first=mine.value)
        old = amount(now) if self.over and not mine else row.old
        if isinstance(value, (int, float)) and old and value > max(BIG * old, 10) and "big" not in agreed:
            return doubt("big", old=old)
        return self.put(row, value, now, None if add else mine)

    def there(self, row):
        """What stands in his column of that row now. The row is looked for again when another one has taken its place."""
        for again in (False, True):
            if again:
                self.list.again()
                heads, self.body, _ = self.list.load()
                if heads != self.heads:
                    raise Trouble("the columns of the list have changed")
                self.rows = Rows(self.named(), self.rows.all)
            if row.r is None:
                return None
            try:
                now = self.list.now(row.r)
            except Trouble:
                if again:
                    raise
                continue
            if self.label(now) == row.label:
                return now[self.col]
        return None

    def form(self, value):
        """A mark is written the way the others in that column are."""
        return next((x.was for x in self.rows.all if x.was.casefold() == value), value) if isinstance(value, str) else written(value)

    def put(self, row, value, now, mine=None):
        """mine: the number of his that this one puts right. Taking it back gives what was there before both."""
        text = self.form(value)
        entry = Bag(row=row, value=value, was=mine.was if mine else now, text=text, name=[], fits=[row], sure=True)
        self.done.append(entry)                             # before it begins: whatever happens, undo knows about it
        try:
            got = self.list.write(row.r, self.col, text)
        except Trouble:
            got = ""
            if (self.there(row) or "") == now:
                self.done.remove(entry)
                raise
        if not across.alike(text, got):
            got = self.there(row) or ""                     # a list that sorts itself has put the row somewhere else by now
        if not across.alike(text, got):
            entry.text = got                                # half of it, or something the list made of it
            got == now or self.reverse(entry)
            entry in self.done and self.done.remove(entry)
            return self.later(Bag(kind="refused", name=[], said=row.short, fits=[row], row=row, sure=True, value=value, add=False, tries=0))
        if mine:
            self.done.remove(mine)
        self.last, self.at, self.stood = entry, row, None
        self.doubts = [d for d in self.doubts if d.row is not row or d.kind == "twice"]
        self.show(f"{row.short}  {text}")
        return self.keep_line(row, value)

    def keep_line(self, row, value):
        """No number goes in without being heard back, so the line stays until it was said."""
        with self.lock:
            self.unsaid[row.label] = line = f"{row.short}, {told(value)}."
        return line

    def later(self, doubt):
        self.doubts.append(doubt)
        self.last, self.at, self.stood = doubt, doubt.row or self.at, None
        value = listed([told(v) for v in doubt.value], "or") if isinstance(doubt.value, list) else told(doubt.value)
        what = ", ".join(x for x in (doubt.row.short if doubt.row else doubt.said, value) if x)
        self.show(f"{what}: later")
        return f"{what}, later."

    # ---- taking back -------------------------------------------------------------
    def reverse(self, entry):
        """That cell as it was before. False if something else stands there now."""
        if entry in self.done:
            self.done.remove(entry)
        now = self.there(entry.row)
        return now is not None and across.alike(entry.text, now) and across.alike(entry.was, self.list.write(entry.row.r, self.col, entry.was))

    def take_back(self):
        what, rows = self.last or (self.done[-1] if self.done else None), self.rows.all
        if self.waiting:                                # only a name so far
            self.waiting = []
            return self.show("Go on")
        if what is None:
            return self.say("There is nothing to take back.")
        name, good = what.row.short if what.row else " ".join(what.name) or "that", True
        if what in self.doubts:
            self.doubts.remove(what)
        else:
            good = self.reverse(what)
        self.at = rows[rows.index(what.row) - 1] if what.row in rows and rows.index(what.row) else None
        self.last, self.stood = self.done[-1] if self.done else None, None
        with self.lock:
            what.row and self.unsaid.pop(what.row.label, None)
        line = f"Took out {name}" if good else f"{name} was changed since, so it stays"
        self.show(line)
        self.say(line + ".")

    def undo(self, state, done):
        """All of it, when he says "undo that" afterwards. What somebody has changed since stays."""
        self.list, self.rows, self.body, self.heads, self.names, self.col = state
        left = 0
        while done:
            self.host.terppilot.check()
            left += not self.reverse(done.pop())            # a second try goes on where this one was stopped
        return [f"{left} cell{'s' * (left != 1)} you changed since, so {'those stay' if left != 1 else 'that stays'}."] if left else []

    # ---- the end -------------------------------------------------------------------
    def finish(self):
        self.ending, self.waiting = True, []
        if not self.doubts:
            return self.end(self.sum())
        n = len(self.doubts)
        self.ask(self.doubts[0], f"{self.sum()} {n} question{'s' * (n != 1)}. ")

    def sum(self):
        n, empty = len({id(d.row) for d in self.done}), [x for x in self.rows.all if not self.mine(x) and (self.over or not x.was)]
        rest = f"{len(empty)} still empty" if len(empty) > 3 else f"{listed([x.short for x in empty])} {'is' if len(empty) == 1 else 'are'} still empty" if empty else "None is empty"
        rest = rest if not self.over else f"{len(empty)} not counted" if empty else "All are counted"
        return f"{n} {'is' if n == 1 else 'are'} in. {rest}."

    def question(self, d):
        name, n = d.row.short if getattr(d, "row", None) else getattr(d, "said", ""), told(d.value) if isinstance(getattr(d, "value", None), (int, float, str)) else ""
        some = [x.short for x in d.fits] if d.kind in ("two", "guess") else []
        return dict(column=lambda: f"Which column: {listed([self.heads[c] or 'the one without a name' for c in d.fits], 'or')}?",
                    over=lambda: f"{self.head} has {d.full} numbers in it already. Should I count over them?",
                    unknown=lambda: f"{name}, {n}: that is not in the list. Which row is it?",
                    norow=lambda: f"{n}: which row does that belong to?",
                    guess=lambda: f"{name}, {n}: is that {some[0]}?",
                    two=lambda: f"{name}, {n}: {listed(some, 'or')}?" if len(some) < 5 else f"{name}, {n}: {len(some)} rows fit. Which one?",
                    filled=lambda: f"{name} says {told_text(d.now)} already. Put {n} there instead?",
                    big=lambda: f"{name}, {n}? It was {told_text(written(d.old))} before.",
                    twice=lambda: f"{name}: first {told(d.first)}, then {n}. Which one, or both together?",
                    which=lambda: f"{name}: which number is it then?",
                    numbers=lambda: f"{name}: I heard {listed([told(v) for v in d.value], 'or')}. Which number is it?",
                    gone=lambda: f"{name}, {n}: that row is gone. Which row is it?",
                    refused=lambda: f"{name} did not take {n}. Which number is it?")[d.kind.replace(" ", "")]()

    def ask(self, d, first=""):
        line = self.question(d)
        line = line[:1].upper() + line[1:]
        self.show(line, "" if d.kind in ("column", "over") else 'Say it, or "skip"')
        self.say(first + line)
        d.at, self.asking = time.perf_counter(), d

    def answer(self, text, said):
        d, yes = self.asking, words.verdict(text)
        nth = next((NTH[w] for w in said.split() if w in NTH and w not in self.rows.words), None)
        picked = [d.fits[nth]] if nth is not None and nth < len(getattr(d, "fits", ())) else []
        if d.kind == "over":
            if yes is None:
                return self.unclear(d)
            self.over = yes
            return self.into(self.col) if yes else self.end("Nothing was changed")
        if d.kind == "column":
            hits = [c for c in d.fits if set(Rows.key(said)) & set(Rows.key(self.heads[c]))]
            hits = hits if len(hits) == 1 else picked
            return self.into(hits[0]) if hits else self.unclear(d)
        if SKIP.match(said) or words.DONE.match(said) or DONE.match(said):
            return self.answered(d)
        text = re.sub(r"(?i)\b(the (?:\w+ ){1,3})ones?\b", r"\1", text)           # "the blue one" is no number
        text = re.sub(r"(?i)\b(?:not )?(?:(?<!just )(?<!only )the|this|that|which|neither) ones?\b(?! (?:hundred|thousand|point)\b)", "it", text)          # and neither is "that one"
        if yes is False:
            text = re.sub(r"(?i)(?<!are )\b(?:none|nothing|nil)\b", "", text)          # "no, change nothing" is no zero
        got = heard_as(text, self.rows, True)
        x = got[-1] if got else Bag(name=[], value=None)
        if d.row and x.value is None and d.row in self.rows.counted(x.name):         # "ring binders: which number?", and he says "three ring binders"
            x.name, x.value = x.name[1:], number(x.name[:1], 0)[0]
        value = d.value if x.value is None else x.value
        hits, sure = self.rows.find(x.name if d.row else [*map(str, x.name)]) if x.name else ([], False)        # asked which row it is, he says its whole name
        if d.row is None:
            near = [r for r in d.fits if set(Rows.key(" ".join(x.name))) & set(r.key)] if x.name else []
            if len(near) == 1 or picked or d.kind == "guess" and yes:           # "the blue ones": among those it was asked about
                return self.answered(d, lambda: self.settle(d.name, near if len(near) == 1 else picked or d.fits, True, value, d.add))
            if len(hits) == 1 and sure:
                return self.answered(d, lambda: self.settle(x.name, hits, True, value, d.add))
            return self.answered(d) if yes is False and d.kind != "two" else self.unclear(d)
        if len(hits) == 1 and sure and hits[0] is not d.row:
            if x.value is not None:                         # he remembers another one: that goes in, and the question stays
                return self.ask(d, (self.settle(x.name, hits, True, value) or "") + " ")
            return self.answered(d, lambda: self.settle(x.name, hits, True, value, d.add))
        agreed = "twice", ("filled", getattr(d, "now", None))
        go = lambda v: self.answered(d, lambda: self.settle(d.name, [d.row], True, v, agreed=(*agreed, "big") if v == d.value else agreed))          # another number than the one he was asked about may be far too big again
        if d.kind == "twice" and re.search(r"\b(?:both|together|add|sum|plus)\b", said) and all(isinstance(v, (int, float)) for v in (d.first, d.value)):
            return go(d.first + d.value)
        if d.kind == "twice" and nth in (0, 1, -1):
            return go((d.first, d.value)[nth])
        if x.value is not None and not isinstance(x.value, list):
            return go(x.value)
        if d.kind == "big" and yes is False:
            d.kind = "which"
            self.ask(d)
            d.at = 0                                        # "no ... nine": the nine may be on its way already
        elif d.kind in ("filled", "big") and yes is not None or d.kind == "which" and yes is False:          # a yes to "which number is it then?" is none to the one he has just turned down
            return go(d.value) if yes else self.answered(d, say="It stays." if d.kind == "filled" else "Left out.")
        else:
            self.unclear(d)

    def unclear(self, d):
        d.tries += 1
        if d.tries < 3:
            return self.ask(d)
        if d.kind in ("column", "over"):
            return self.end("I did not get that, so nothing was changed")
        self.lost.append(d)
        self.answered(d, say="I leave that one.")

    def answered(self, d, do=None, say=""):
        """That one is settled: do it, and go on to the next one."""
        self.asking = None
        if d in self.doubts:
            self.doubts.remove(d)
        try:
            say = do() if do else say
        except Trouble as e:
            self.lost.append(d)
            say = f"That did not go in: {e}."
        if self.doubts:
            return self.ask(self.doubts[0], f"{say} " if say else "")
        self.end(self.sum(), say)

    def end(self, line, first=""):
        s = self.host.s
        with self.lock:
            if not self.on:
                return
            self.on, self.asking, left = False, None, [*self.doubts, *self.lost]
            s.ears.names, s.ears.whole, s.ears.longest, s.ears.apart = self.ears
        if left:
            self.kept = (self.heads, self.head), left
            what = lambda d: f"{d.row.short if d.row else d.said or 'no name'} {'/'.join(map(written, d.value)) if isinstance(d.value, list) else written(d.value)}"
            line = f"{line.rstrip('.')}. Not in: {listed([what(d) for d in left[:4]] + ([f'{len(left) - 4} more'] if len(left) > 4 else []))}."
        if self.done:
            state = self.list, self.rows, self.body, self.heads, self.names, self.col
            undo.note(self.host, "text", "Took the count out again.", lambda done=list(self.done): self.undo(state, done), job=self.job)
        s.set_mode("", line)
        if self.ending and s.state == "live":
            self.say(f"{first} {line}".strip())

    # ---- the voice and the bar ---------------------------------------------------------
    def show(self, text, sub=None):
        self.line = text[:120]
        if self.on:
            self.host.push(t="mode", to="count", text=self.line, sub=f"{len({id(d.row) for d in self.done})} of {len(self.rows.all)}. {END}" if sub is None else sub)

    def say(self, text):
        """With it come the lines he has talked over."""
        if not (self.on or self.ending):                    # he has stopped it meanwhile
            return
        self.host.s.moved = time.time()                     # something came of his words, so the call stays open
        with self.lock:
            self.cut, self.back = False, " ".join([*(x for x in self.unsaid.values() if x not in text), text]).strip()
        if access.reads():                                  # beside a screen reader it is the reader's to say
            return self.host.push(t="saying", text=self.back)
        self.voice.say(self.back)

    def hush(self):
        """He talks. What was not said to its end by then is said with the next one."""
        waiting = list(self.voice.saying)
        rest = " ".join(x[1] for x in waiting[max((i for i, x in enumerate(waiting) if x[2]), default=0):])
        with self.lock:
            if waiting or not self.cut:                 # hushed twice for the same words: the first time counts
                self.unsaid = {k: x for k, x in self.unsaid.items() if x in rest or x not in self.back}       # the last one may be in its cell and not with the voice yet
            self.cut = self.cut or bool(waiting)
        self.voice.hush()
