"""Other languages than English. What it knows of each one is in languages.toml, and nothing of any language is in here.

A short command becomes the English one: "abre YouTube" is "open YouTube", and from there on everything works as it always did. What is
not in the file stays as it was said, and the brain understands it anyway. Stop, yes and no are never translated and never guessed:
only the words in the file count. While the language is English every function here is over at once.
"""
import functools
import re
import tomllib
import unicodedata
from pathlib import Path

LISTS = "please yes no stop go risky first link and the orders asks tells points more nothing line paragraph".split()
WRONG = []              # what is the matter with the file, for the settings page and the test


def read():
    """The languages of the file. One that is not whole is left out, and without the file there is English."""
    try:
        found = tomllib.loads(Path(__file__).with_name("languages.toml").read_text("utf-8"))
    except (OSError, ValueError) as e:
        WRONG.append(f"languages.toml cannot be read: {str(e)[:120]}")
        return {}
    for c, d in list(found.items()):
        d = d if isinstance(d, dict) else {}
        lacks = [k for k in LISTS if not (isinstance(d.get(k), list) and d[k] and all(isinstance(x, str) and x.strip() for x in d[k]))]
        lacks += [k for k, kind in dict(name=str, english=str, windows=int, numbers=dict, do=dict, says=dict).items() if not isinstance(d.get(k), kind)]
        if lacks:
            WRONG.append(f"languages.toml: [{c}] is left out, because of {', '.join(lacks)}")
            del found[c]
    return found


ALL = read()
code = "en"             # the language in force
pick = "en"             # what he chose: one of them, or "any" for the one he speaks
asked = False           # a question of ours is open. The language stays what it is until it is answered
SURE = .8               # how certain the ears have to be before the language changes
ENDS = re.compile(r"(?<=[.!?\u2026])\s+")
NAME = r"terp?[ -]?pilot|terp"          # its own name, however the ears write it


def use(choice):
    """His choice on the settings page. Anything unknown is English."""
    global code, pick
    for c in [c for c in ALL if choice in (c, "any")]:             # made ready now, not with the first command
        try:
            known(c)
        except Exception as e:
            WRONG.append(f"languages.toml: [{c}] is left out, because of {e!r}"[:200])
            del ALL[c]
    pick = choice if choice in (*ALL, "any") else "en"
    code = "en" if pick == "any" else pick


def heard(chances):
    """The language of what was just said, by what the ears think of it. Another one than before only if they are sure."""
    global code
    best = max((p, c) for c, p in chances if c in ALL or c == "en")
    if best[0] >= SURE and pick == "any" and not asked:
        code = best[1]
    return code


# ---- how words are compared ------------------------------------------------
def fold(word):
    """Without capitals and accents, letter by letter, so that it stays as long as it was. Short words keep their accents: "sí" is a yes, "si" is an if."""
    word = "".join(c.casefold() if len(c.casefold()) == 1 else c for c in word)
    return word if len(word) < 4 else "".join(unicodedata.normalize("NFD", c)[0] for c in word)


def flat(text):
    """The words as they are compared, one space between them, and where in the text each letter of that stands."""
    out, where = [], []
    for m in re.finditer(r"[^\W_]+(?:'[^\W_]*)*", text):
        if out:
            out.append(" ")
            where.append(m.start())
        out.append(fold(m[0]))
        where += range(m.start(), m.end())
    return "".join(out), where


def tidy(text):
    return unicodedata.normalize("NFC", text).replace("\u2019", "'").replace("\u02bc", "'")


def plain(text):
    return flat(tidy(text))[0]


def either(phrases):
    """One of these, the longest first. None at all matches nothing."""
    return "|".join(re.escape(p) for p in sorted({plain(x) for x in phrases}, key=len, reverse=True)) or "(?!)"


def row(phrases):
    """The same for what can stand several times in a row. Without those that are only others of them in a row, "halt stopp" beside "halt" and "stopp": with each of these the time to find out that it is something else doubles."""
    every = {plain(x) for x in phrases}
    return either(p for p in every if not re.fullmatch(rf"(?:(?:{either(every - {p})})(?: |$))+", p))


class Words:
    """One language, made ready for comparing."""

    def __init__(self, of):
        import reflex                           # not above: it needs words.py, and that needs this file
        d = ALL[of]
        self.says = [(re.compile(re.escape(k).replace(r"\{\}", "(.+?)"), re.S), v) for k, v in sorted(d["says"].items(), key=lambda x: -len(x[0].replace("{}", "")))]
        polite, yes = row(d["please"]), either(d["yes"])
        gap = " ?" if any("\u4e00" <= ch <= "\u9fff" for ch in polite) else " "      # Chinese has no spaces: 帮我打开微信, 打开微信吧
        self.front, self.back = re.compile(rf"(?:(?:{polite}){gap})+(?=\S)"), re.compile(rf"(?:{gap}(?:{polite}))+$")
        self.yes, self.no = re.compile(rf"(?=(?:.* )?(?:{yes})(?: |$))(?:(?:{row(d['yes'] + d['please'])})(?: |$))+"), re.compile(rf"\b(?:{either(d['no'])})\b")
        self.nay = re.compile(rf"(?:(?:{row(d['no'] + d['stop'] + d['please'] + d.get('sounds', []) + [*CALLS])})(?: |$))+")
        self.sounds = re.compile(rf"^(?:(?:{row(d.get('sounds', []))}) )+")
        self.agrees = re.compile(rf"(?:^| )(?:{either(d.get('agrees', []))})$")
        self.yea = re.compile(rf"\b(?:{yes})\b")
        self.opens = re.compile(rf"(?:^| )(?:{either(d.get('opens', []))})(?: (?:{polite}))*$")
        self.unsure = re.compile(rf"(?:^| )(?:{either(d.get('unsure', []))})(?: |$)")
        self.nope = re.compile(rf"(?:{re.escape(plain(d['no'][0]))} )+")
        self.instead = re.compile(rf"(?:{either(d.get('instead', []))})(?: |$)")
        self.hail = re.compile(rf"^(?:(?:{polite}) )*?(?P<hey>(?:{either(CALLS)}) )?(?P<name>{NAME})(?: |$)")
        self.between = re.compile(rf"(?: (?:{row(d['please'] + d.get('amid', []))}))+(?= )")
        self.go = {plain(x) for x in d["go"]}
        self.answer = re.compile(rf"(?:(?:{row(d['yes'] + d['please'] + d['no'] + d['stop'])})(?: |$))+")
        self.orders, self.tells = (re.compile(rf"(?:{either(d[k])})(?: |$)") for k in ("orders", "tells"))
        self.asks, self.points = (re.compile(rf"(?:^| )(?:{either(d[k])})(?: |$)") for k in ("asks", "points"))
        self.asking = re.compile(rf"(?:{either(d['asks'])})(?: |$)")
        self.more = re.compile(rf"(?:^| )(?:{either(d['more'])})$")
        self.nothing = re.compile("|".join(re.escape(plain(x)) + (".*" if x.endswith("*") else "") for x in d["nothing"]))
        self.the = re.compile("(?:" + "|".join(re.escape(plain(x)) + ("" if x.endswith("'") else " ") for x in d["the"]) + ")")
        self.then = re.compile(rf" (?:{either(d['and'])}) (?=(?:(?:{polite}) )*(?:{either(d['orders'] + d['asks'])})(?: |$))")
        self.join = re.compile(rf"\b(?:{either(d['and'])})\b")
        self.numbers = {plain(w): n for n, w in enumerate(d["numbers"]["words"])} | {plain(w): n for w, n in d["numbers"]["more"].items()}
        self.breaks = [(re.compile(rf"[ ,.]*\b(?:{'|'.join(re.escape(x) for x in d[k])})\b[,.]? *", re.I), mark) for k, mark in (("paragraph", "\n\n"), ("line", "\n"))]
        slots = dict(n=rf"(?P<n>\d+|{either(self.numbers)})", x=r"(?P<x>\S+(?: \S+){0,4})", words=r"(?P<words>\S.*)", site=rf"(?P<site>{reflex.WHERE})")
        self.fixed, self.open = {}, []          # whole sentences, and those with something in them to fill in
        for english, patterns in d["do"].items():
            for p in sorted((p for pattern in patterns for p in spread(tidy(pattern))), key=len, reverse=True):         # "press the button {x}" before "press {x}"
                bits = [slots[b[1:-1]] if b[:1] == "{" else re.sub(r"\S+", lambda m: re.escape(fold(m[0])), b.replace("-", " ")) for b in re.split(r"(\{\w+\})", " ".join(p.split()))]
                if len(bits) == 1:
                    self.fixed.setdefault(plain(p), english)
                else:
                    self.open.append((re.compile("".join(bits)), english))

    def peel(self, said):
        """Without the politeness around it, and how much of that was in front."""
        m = self.front.match(said)
        first = m.end() if m else 0
        m = self.back.search(said, first)
        return said[first:m.start() if m and m.start() > first else None], first

    def bare(self, said):
        """Without the politeness, and without its name in front."""
        return self.peel(self.hail.sub("", said))[0]

    def uncalled(self, text):
        """What he wants, without the name in front that he calls it by: "Hey TerpPilot, YouTube öffnen". Nothing if there is no such name, or if it may be the thing he talks about: "TerpPilot aktualisieren"."""
        said, where = flat(text)
        m = self.hail.match(said)
        if not m or m.end() >= len(said):
            return ""
        a, b, left = *m.span("name"), where[m.end()]
        marked, greeted = text[where[b - 1] + 1:left].strip(), m["hey"] and not text[where[a - 2] + 1:where[a]].strip()
        return text[left:] if marked or greeted or self.orders.match(said, m.end()) else ""

    def command(self, text):
        """The English command for one of this language, or nothing."""
        if (left := self.uncalled(text)) and (done := self.command(left)):
            return done
        whole, where = flat(text)
        said, first = self.peel(whole)
        if whole in self.fixed or said in self.fixed:           # "ya está" as well, though "ya" is only polite elsewhere
            return self.fixed.get(whole) or self.fixed[said]
        for rule, english in self.open:
            m = rule.fullmatch(said)
            if not m:
                continue
            fill = {}
            for slot, got in m.groupdict().items():
                a, b = (first + i for i in m.span(slot))
                if slot in ("n", "site"):
                    fill[slot] = self.numbers.get(got, got)
                    continue
                if slot == "x":                 # "the browser" is the browser
                    skip = re.match(rf"(?:{self.front.pattern}|{self.the.pattern})*", got).end()
                    a, got = a + skip, got[skip:]
                    if self.no.search(got) or self.join.search(got) or self.points.search(got):
                        return None             # more than a name, or a name that is none
                elif self.asking.match(got) or english == "search for {words}" and self.the.match(got):
                    return None                 # he wants an answer or a thing of his, not a page of results
                if not got or self.more.search(got):
                    return None                 # he is not done
                fill[slot] = text[where[a]:where[b] if b < len(where) else None].rstrip(" .,!?;:\u2026\"")      # as he wrote it: "C++" stays that
            return english.format(**fill)
        return None

    def pieces(self, text):
        """One request after the other, each in English if it is a command here, and whether it is."""
        out = []
        for part in ENDS.split(tidy(text).strip()):
            said, where = flat(part)
            if not said or self.hail.fullmatch(said) or not self.front.sub("", said + " ").strip():
                continue
            at = 0
            for m in self.then.finditer(said):
                out.append(part[where[at]:where[m.start()]])
                at = m.end()
            left = part[where[at]:]
            # "YouTube öffnen und nach unten scrollen": where the verb comes last, both halves have to be commands
            halves = next(((x, y) for m in self.join.finditer(said, at) if at < m.start() and m.end() < len(said)
                           for x, y in [(part[where[at]:where[m.start()]], part[where[m.end()]:])] if self.command(x) and self.command(y)), None) if not self.command(left) else None
            out += halves or [left]
        done = [self.command(p) for p in out]
        return [(d or p.strip(" ,;"), bool(d)) for d, p in zip(done, out)]


def spread(pattern):
    """All the sentences a pattern stands for."""
    m = re.search(r"\[([^][()]*)\]|\(([^][()]*)\)", pattern)
    if not m:
        return [pattern]
    return [p for x in (m[1] if m[1] is not None else m[2]).split("|") + [""] * (m[1] is not None) for p in spread(pattern[:m.start()] + x + pattern[m.end():])]


known = functools.lru_cache(None)(Words)


# ---- short commands --------------------------------------------------------
@functools.lru_cache(200)
def turned(of, text):
    return known(of).pieces(text)


def en(text):
    """The English command for these words, or the words as they are."""
    if code == "en":
        return text
    got = turned(code, text)
    return " and ".join(p for p, _ in got) if got and all(ok for _, ok in got) else text


def parts(text):
    """What was asked for, one thing after the other. In another language only if the first one is a command; what comes behind a search has to be one too."""
    import reflex
    if code != "en":
        got = turned(code, text)
        if got and got[0][1] and (all(ok for _, ok in got) or not reflex.HUNT.match(got[0][0])):
            return [p for p, _ in got]
    return reflex.parts(reflex.gist(text)) or [text]


# ---- stop, yes and no ------------------------------------------------------
STOPS = {plain(x) for d in ALL.values() for x in d["stop"]}
CALLS = {plain(x) for d in ALL.values() for x in d.get("calls", [])}


def stops(text):
    """The stop of every language works in every language, with its name in front or behind as well."""
    cut = re.sub(rf"(?i)\b(?:{NAME})\b", " , ", text)           # as good as a mark: "Hey TerpPilot stopp", "Não TerpPilot, para"
    said = plain(cut)
    if said in STOPS or code == "en" and cut == text:
        return said in STOPS
    *front, last = [plain(p) for p in re.split(r"[,.;:!\u2026\u2014]+", cut) if plain(p)] or [""]        # "Nein, stopp!". Without a mark "não para" is "don't stop"
    if code == "en":
        return last in STOPS and CALLS.issuperset(front)
    w = known(code)
    once = lambda x: re.sub(r"^(\S.*?)(?: \1)+$", r"\1", x)             # "para para para"
    ends = lambda x: not STOPS.isdisjoint(map(once, (w.peel(x)[0], w.peel(w.between.sub("", x))[0])))         # "hör bitte auf"
    said, last = w.sounds.sub("", said), w.sounds.sub("", last)         # "äh stopp"
    return ends(said) or ends(last) and all(map(w.nay.fullmatch, front))


def verdict(text):
    """True and False for a yes and a no of the language in force, None for everything else."""
    whole = plain(text) if code != "en" else ""
    if not whole or len(whole.split()) > 20:
        return None
    w = known(code)
    if len(whole.split()) > 8:                  # "Nein, bitte lösch die nicht, ich brauche die Dateien": only a no with a mark behind it, and only without any word of a yes
        first = plain(re.split(r"[,.;:!\u2026\u2014]", tidy(text), maxsplit=1)[0]) + " "
        return False if w.nope.fullmatch(first) and not w.yea.search(whole) else None
    text = spared(text)
    said = plain(text)
    if w.no.search(said) or w.no.search(plain(re.sub(r"([^\W\d_])\1{2,}", r"\1", tidy(text).casefold()))):          # "Neeein", "nãããão"
        return False
    if w.opens.search(said) or w.unsure.search(whole):          # "ja, kannst du kurz" goes on, and "mach's gut" is a goodbye
        return None
    return True if w.yes.fullmatch(said) and not w.join.fullmatch(said.split()[-1]) and "?" not in text else None      # "¿Sí?" is a question, and "sí, y" is not over


def harmless():
    """Words that are a no in English and something else in the language in force: "sim, manda no grupo"."""
    return set(ALL[code].get("harmless", ())) if code != "en" else set()


def asks(text):
    """Does it end with our own question before something risky?"""
    return code != "en" and any(p.rstrip().endswith("?") and plain(p) in known(code).go for p in ENDS.split(text))


def puts(said, label, need):
    """Was this our own question, word for word, about the button with this label, or with most of the words that it has to be about?"""
    if not asks(said):
        return False
    label, need, named = {fold(w) for w in label}, {fold(w) for w in need}, set(plain(said).split())
    return bool(label) and label <= named or 2 * len(need & named) >= len(need) > 0


def only_answer(text):
    return code != "en" and (bool(known(code).answer.fullmatch(plain(text))) or verdict(text) is True)


def spared(text):
    """Without what has a no in it and is none, at the end: "ja, warum nicht", "sí, ¿por qué no?". What is left says whether that is a yes."""
    if code == "en":
        return text
    whole = tidy(text)
    said, where = flat(whole)
    m = known(code).agrees.search(said)
    at = where[m.start() + said[m.start()].isspace()] if m else 0
    return text if not m or re.search(r"[.?!]", whole[at:].rstrip(" .?!")) else whole[:at]


def instead(part, begins=False):
    """What he says behind a no, up to the next mark: does it name something else, or ask for it? "das andere", "ich meinte die andere", "an Anna", "öffne nur den Ordner". begins: its first word has a capital anyway."""
    if code == "en":
        return False
    w, said = known(code), plain(part)
    for front in (w.front, w.nope, w.sounds) * 2:
        said = said[m.end():].strip() if (m := front.match(said)) else said
    if not said or w.sounds.fullmatch(said + " ") or only_answer(part):
        return False
    m = w.instead.match(said)                   # "lieber die blaue", but not "lieber nicht"
    if w.no.search(said[m.end():] if m else said):
        return False
    here = tidy(part).split()[-len(said.split()):]
    name = len(here) < 4 and any(x[:1].isupper() for x in (here[1:] if begins else here[:2]))         # "ad Anna", "Freitag"
    return bool(m or not w.tells.match(said) and (w.orders.match(said) or w.the.match(said) or name))


# ---- how a sentence is meant -----------------------------------------------
def has(kind, text):
    """asks, points, more, orders, tells, no, nothing: what these words of the file say about a sentence."""
    if code == "en":
        return False
    w, said = known(code), plain(text)
    rule = getattr(w, kind)
    return bool(rule.fullmatch(said) if kind == "nothing" else rule.match(w.bare(said)) if kind in ("orders", "tells") else rule.search(said))


def has_order(text):
    return code != "en" and (en(text) != text or any(has("orders", p) for p in ENDS.split(text)))


def edits(text):
    """Do these words begin like an order about marked text? A language without such a list has none."""
    if code == "en" or not ALL[code].get("edits"):
        return False
    w = known(code)
    return bool(re.match(rf"(?:{either(x for p in ALL[code]['edits'] for x in spread(tidy(p)))})(?: |$)", w.bare(plain(text))))


def breaks(text):
    """"Neue Zeile" while he dictates."""
    for rule, mark in known(code).breaks if code != "en" else ():
        text = rule.sub(mark, text)
    return text

THAT = re.compile(r"(?is)(?:^|\s)(?:(?:dass|daß|que|che)\s+|qu['’])(.+)$")
BESIDE = re.compile(r"(?i)(?:dir|mir|mal|bitte|doch|das|es|te|esto|eso|lo|bien|por favor|moi|ça|cela|le|s'il te plaît|ti|questo|isto|isso|aí|per favore|en (?:tête|mémoire|mente|cuenta|conta)|a mente|im (?:kopf|hinterkopf))\b(?=[\s,:.!]|$)[\s,:.!]*")
LEAD = re.compile(r"(?i)(?:^|[,.;:!?–-]|\b(?:und|dann|also|auch|bitte|doch|mal|jetzt|dir|du|das|kannst|könntest|et|puis|alors|aussi|s'il (?:te|vous) plaît|(?:peux|pourrais|veux)(?:[- ]tu)?|(?:pouvez|pourriez|voulez)(?:[- ]vous)?|y|luego|también|por favor|puedes?|podrías?|quieres|e|ed|poi|anche|per favore|puoi|può|potresti|potrebbe|vuoi|depois|também|podes?|podias|poderias?|queres|terp ?pilot))\s*$")
MINE = re.compile(r"(?i)\b(?:(?:muss|soll|sollte|will|möchte|kann|darf) (?:ich|man)|(?:ich|man) (?:muss|soll|sollte|will|möchte|kann|darf)|(?:wir|sie) (?:müssen|sollen|wollen|können)|(?:je|on|il|elle|nous|ils|elles) (?:ne )?(?:doi[st]|doivent|devons|veux|veut|peux|peut|vais|va|faut)|(?:tengo|tiene|tenemos|tienen|hay|tenho|tem|temos|têm) (?:que|de)|deb[oe]|debemos|quiero|quiere|puedo|voy a|dev[oe]|devemos|dobbiamo|bisogna|voglio|vuole|posso|preciso|precisa|quero|vou)\b")
NEVER = re.compile(r"(?i)\bverg[ei]ss\w*(?: [\w'’]+){0,4} nicht\b(?! mehr)|\boubli\w+(?: [\w'’]+){0,2} (?:pas|jamais)\b|\b(?:pas|jamais) oubli\w+|\bno (?:te |se |me )?olvid\w+|\b(?:não|nunca) (?:te |se )?esque\w+|\bnon (?:ti )?(?:scord|dimentic)\w+")
JOINS = re.compile(r"(?i)[\s,]+(?:und|also|y|et|e|ed)$")


@functools.lru_cache(None)
def wanting(of, kind):
    """One list of [xx.wants] as a rule."""
    bits = {"...": ".*", "*": r"\w*", "{n}": rf"(?:\d+|{either(w for w, n in known(of).numbers.items() if n != 1)})"}         # without "un" and "eine": those are articles as well
    ways = (p for x in ALL[of].get("wants", {}).get(kind, ()) for p in spread(tidy(x)))
    ways = ["".join(bits.get(b) or re.sub(r"\S+", lambda m: re.escape(fold(m[0])), b) for b in re.split(r"(\.\.\.|\*|\{n\})", p)) for p in ways]
    return re.compile(rf"\b(?:{'|'.join(ways) or '(?!)'})\b")


def wants(kind, text):
    """Did he ask for a routine, a watcher or a schedule in the language in force? ASKED in habits.py is the English of it."""
    return code != "en" and bool(wanting(code, kind).search(wanting(code, "not").sub(" ", plain(text))))


def rid(text):
    """Does he want a note gone, in the language in force? "Vergiss nicht" is the opposite."""
    return wants("drop", NEVER.sub(" ", text))


def told(text):
    """What he wants kept, out of one sentence of his in the language in force, without the words that ask for it: "Bevor ich es vergesse, merk dir, dass ..." and "Mein Code ist 4711, merk dir das".
    "Je dois garder les reçus" and "Sam garde les reçus" tell something with the same verb. Where that is not certain nothing comes back, and he is asked."""
    said, at = text.split(), 0
    while end := next((n for n in range(at + 1, len(said) + 1) if wants("keep", " ".join(said[at:n]))), 0):
        start = next(n for n in reversed(range(at, end)) if wants("keep", " ".join(said[n:end])))
        before, rest = " ".join(said[:start]), " ".join(said[end:])
        that, ended = THAT.match(rest.lstrip(" ,:")), said[end - 1][-1] in ",.:;!"
        beside = not ended and BESIDE.match(rest)
        if that or (ended or not rest or beside or LEAD.search(before)) and (LEAD.search(before) or beside) and not MINE.search(re.split(r"[,.;:!?]", before)[-1]):
            break
        at = end
    else:
        return ""
    if m := THAT.search(rest := rest.strip(" ,.:!")):
        return m[1].strip(" ,.:!")
    while m := BESIDE.match(rest):
        rest = rest[m.end():]
    return rest or JOINS.sub("", before.strip(" ,.:!"))


def only_told(text):
    """"Sag mir die Uhrzeit": the only word for a watcher in it is one that every question can have. "Sag mir, wenn ..." says what is to happen."""
    if code == "en":
        return False
    left = wanting(code, "told").sub(" ", plain(text))
    return left != plain(text) and not wants("watch", left) and not wanting(code, "event").search(left)


# ---- what it says ----------------------------------------------------------
def say(text):
    """One of the program's own lines, in his language. Anything else is the brain's, and that answers in his language by itself."""
    for rule, line in known(code).says if code != "en" else ():
        m = rule.fullmatch(text)
        if m:
            return line.format(*m.groups())
    return text


ZH_CONTEXT = (" The user speaks fast colloquial Mandarin, often omitting subjects and objects. "
    "Resolve pronouns and references (这个/那个/它/刚才那个/上面那个) from the screen, the last action and the conversation, not literally. "
    "Correct homophone and near-sound transcription errors from context (app names, people, places on screen) before acting. "
    "Tell instructions apart from noise: chatter, self-talk, TV/video audio and other people talking are not commands; only act on what is addressed to you or clearly meant for the computer. "
    "When he interrupts or changes his mind mid-task (等一下/不是/换成/改成), drop the old plan at once and follow the newest instruction. "
    "Split compound instructions and start the first complete part without waiting for the rest. Answer briefly in Mandarin.")


def note():
    """What the brain is told with a request. Nothing for English, so nothing gets longer there."""
    return "" if code == "en" else f"\n(The user speaks {ALL[code]['english']}. Write everything meant for them in {ALL[code]['english']}. Names on the screen stay as they are.)" + (ZH_CONTEXT if code == "zh" else "")


def voice():
    """What the live voice is told."""
    return f"The user speaks {'English' if code == 'en' else ALL[code]['english']} with you, so speak that too, whatever language you are given something in." + (
        "" if code == "en" else f" A question before something risky you ask word for word, up to its last words \"{next(iter(ALL[code]['go']))}\".") + (ZH_CONTEXT if code == "zh" else "")


# ---- what waits for a yes --------------------------------------------------
class Risky:
    """A rule about the words on a button, with those of the other languages. They always hold: it only ever asks more."""

    def __init__(self, english, *kinds):
        self.english = english
        lists = {k: [x for d in ALL.values() for x in d[k]] for k in kinds}
        rules = [rf"\b(?:{either(lists['risky'])})\b"] if "risky" in kinds else []
        rules += [rf"\b(?:{either(lists['link'])})\b"] if "link" in kinds else []
        rules += [rf"(?:{either(x for x in lists['first'] if x[0] != '=')})\b|(?:{either(x for x in lists['first'] if x[0] == '=')})$"] if "first" in kinds else []
        self.start = re.compile("|".join(rules))
        self.anywhere = re.compile(("^(?:%s)" if kinds == ("first",) else "%s") % "|".join(rules))

    def search(self, name):
        return self.english.search(name) or self.anywhere.search(plain(name))

    def match(self, name):
        return self.english.match(name) or self.start.match(plain(name))


# ---- Windows ---------------------------------------------------------------
def spoken(token):
    """The language of an installed voice, by the number Windows gives it: "C0A;40A" is Spanish."""
    return {int(x, 16) & 0x3FF for x in re.findall(r"[0-9A-Fa-f]+", token or "")}


def voiced():
    """Which of the languages have a voice on this PC."""
    import winreg
    have = set()
    for place in ("Speech_OneCore", "Speech"):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\{place}\Voices\Tokens") as all_:
                for i in range(winreg.QueryInfoKey(all_)[0]):
                    with winreg.OpenKey(all_, winreg.EnumKey(all_, i) + r"\Attributes") as one:
                        have |= spoken(winreg.QueryValueEx(one, "Language")[0])
        except OSError:
            pass
    return {c for c, d in ALL.items() if d["windows"] in have} | {"en"}


def choices():
    """For the settings page: the letters of a language, its name, and whether Windows has a voice for it."""
    have = voiced()
    return [["en", "English", True], *([c, d["name"], c in have] for c, d in ALL.items())]
