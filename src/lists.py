"""Shopping lists, to-do lists and quick notes, by voice and without a model.

"Add milk, a dozen eggs and bread to my shopping list", "what's on it?", "take the milk off", "copy it", "clear the list", "take a note: the plumber comes Tuesday".
Each list is a plain text file in data/lists, one thing per line. He can open and change it in any editor: lines that are not touched here stay byte for byte as they are.
quick() only takes what is certain. "Add Sam to the list on this page" is about the page, and "the ingredients of this recipe" have to be read first: those go to the brain.
"""
import re
import threading
import time

import privacy
import reflex
import undo
import words
from pc import Declined, Trouble, keep

NEAR, AGAIN = 600, 60           # seconds that "the list" means the one just spoken of; that "add bread" alone does
SHOPPING, TODO, NOTES = "shopping", "to-do", "notes"
SAME = {"shopping": SHOPPING, "grocery": SHOPPING, "groceries": SHOPPING, "supermarket": SHOPPING, "todo": TODO, "todos": TODO, "task": TODO, "tasks": TODO, "note": NOTES, "notes": NOTES}
# Lists that sites and apps have. Ours only if there is a file of that name
ELSE = re.compile(r"(?i)\b(?:wish|watch|play|friends?|mailing|e-?mail|contacts?|block|white|black|allow|waiting|price|reading|favou?rites?|follow(?:ing)?|netflix|amazon|spotify|youtube|steam|imdb|letterboxd|hulu|disney(?: plus)?|prime)$")
# Netflix, Amazon and others have a "My List" or "Add to List" of their own
THEIRS = re.compile(r"(?i)\W*(?:(?:add|added|save|saved) to (?:my |your )?|(?:go to |in )?(?:my |your ))list\W*")
# With one of these in front, his list may well be the one in there
APPS = re.compile(r"(?i)todoist|microsoft to[ -]do|any\.do|ticktick|trello|asana|notion|onenote|evernote|obsidian|google keep|keep\.google|tasks\.google|sticky notes|ourgroceries|getbring")

# ---- how he says it ----------------------------------------------------------
rule = lambda pattern: re.compile(pattern, re.I)
HEAD = rule(reflex.START.pattern.removesuffix(" )+") + r"[\s,.!?]+)+")         # the same politeness as everywhere, with the commas it was written down with
TAIL = rule(r"(?:[\s,]+(?:please|thanks|thank you|for me|right now|now|too|as well|real quick|bro|man|dude|terp))*[\s,.!?]*$")
_W = r"(?!(?:to|on|off|in|from|and|or|of|with|my|our|the|a|an|this|that|your|new)\b)[\w'-]+"
NAME = rf"(?P<name>to[ -]?dos?|{_W}(?: {_W}){{0,2}})"
LIST = rf"(?:(?P<whose>my|our|the|that)(?: new)? (?:{NAME} )?(?:check)?list|(?:my|our) (?P<alone>to[ -]?dos?|tasks|groceries|notes))"
IT = r"(?P<it>it|them)"
FIRST = dict(first=0, second=1, third=2, fourth=3, fifth=4, last=-1)
ADD = [rule(rf"(?:add|put|write|get|stick|throw|include)(?: down)? (?P<items>.+?),? (?:down )?(?:to|on|onto|in) {LIST}(?:[,.;]? (?:and also|and|also|plus) (?P<more>.+))?"),
       rule(rf"(?:to|on|in) {LIST}[,:]? (?:add|put|write)(?: down)? (?P<items>.+)")]
START = rule(rf"(?:make|start|create|begin)(?: me)? an?(?: new)? {NAME} list(?: with|:|,? and (?:add|put)(?: on it)?) (?P<items>.+)")
MORE = rule(r"add (?P<items>.+)")
OFF = rule(rf"(?:take|cross|tick|check|scratch|strike|remove|delete|drop|erase)(?: off| out)? (?P<items>.+?) (?:off|from|out of|on)(?: of)? {LIST}")
OFF_IT = [rule(r"(?:take|cross|tick|check|scratch|strike) off (?P<items>.+)"), rule(r"(?:take|cross|tick|check|scratch|strike|remove|delete|drop) (?P<items>.+?)(?: off| from it)")]
CLEAR = rule(rf"(?:clear|empty|wipe|erase|reset|delete|get rid of|throw away)(?: out)?(?: (?:all|everything)(?: (?:on|from|off|of))?)? {LIST}")
_BACK = r"(?: (?:back|to me|out|out loud|aloud|again|so far))*"
READ = [rule(rf"(?:what(?:'?s| is| do (?:i|we) (?:still )?have| have (?:i|we) got)(?: still| left)?|read(?: me| us)?(?: out| back)?|tell me(?: what'?s| what is)?|show(?: me)?(?: what'?s| what is)?|go through|give me|let me hear|check|"
             rf"is there (?:still )?anything(?: left)?)(?: everything)?(?: on| in)? (?:{LIST}|{IT}){_BACK}"),
        rule(rf"what are {LIST}|what did i note(?: down)?"), rule(rf"(?P<count>how many) (?:things|items|tasks|notes) (?:are|do i have)(?: there)?(?: left)? (?:on|in) (?:{LIST}|{IT})"), rule(r"(?P<count>how many) notes do i have"),
        rule(r"(?P<buy>what do (?:i|we) (?:still )?(?:need|have) to (?:buy|get|pick up)(?: (?:at|from) the (?:store|shop|supermarket|grocery store))?)")]
REST = rule(r"(?:read(?: me)?|tell me|what'?s|what is|and)? ?the rest(?: of (?:it|them|the list|my notes))?(?: to me)?")
HAS = rule(rf"(?:is|are|do (?:i|we) have|did (?:i|we) (?:put|add)|have (?:i|we) got) (?P<items>.+?) (?:already )?(?:on|to|in) {LIST}(?: already)?")
WHICH = rule(r"(?:what|which) lists (?:do i have|are there|have i got)|what are my lists|show me (?:all )?my lists|how many lists do i have")
COPY, OPEN = rule(rf"copy(?: everything on)? (?:{LIST}|{IT})(?: to (?:the|my) clipboard)?"), rule(rf"(?:open|edit|pull up|bring up)(?: up)? {LIST}")
CHANGE = [rule(rf"(?:change|set|update|make) (?:the )?(?P<items>.+?) on {LIST} (?:to|into) (?P<to>.+)"), rule(rf"(?:change|set|update|make) (?:the )?(?P<items>.+?) (?:to|into) (?P<to>.+?) on {LIST}")]
CHANGE_IT = [rule(r"(?:change|set|update|make) (?:the )?(?P<items>.+?) (?:to|into) (?P<to>.+)"), rule(r"make (?:it|that) (?P<to>.+)")]
NOTE = rule(r"(?:(?P<verb>take|make|write|leave)(?: me)?(?: down)? (?:a|another)(?: quick| new| little)? note(?: down)?|jot (?:this |that )?down|write (?:this|that) down(?= ?[:;,.])|(?:a )?(?:quick )?note to (?:self|myself))"
            r"(?: for me)?(?P<gap>[\s:;,.-]+)(?:(?:that|(?P<to>to)|saying) )?(?P<items>.+)")
MENTION = rule(r"\b(?:lists?|checklists?|notes?|jot|to[ -]?dos?|tasks|groceries|need to|have to|write (?:this|that) down)\b")       # without any of these it cannot be about a list, unless he just spoke of one
BARE = rule(r"\b(?:my|our|the|that)(?: new)? list\b")          # which one, he did not say
HIS = rule(r"\b(?:check)?lists?\b|\bnotes?\b|\bto[ -]?dos?\b|\btasks\b|\bgrocer|\bshopping\b|\blist[ae]n?\b|liste\b|\bnot(?:a|iz|es)\b")
PUTS = rule(r"\b(?:add|put|write|jot|note|save|include|remember|agreg\w*|añad\w*|anot\w*|pon|ajout\w*|mets|setz\w*|schreib\w*|füg\w*|notier\w*|aggiung\w*|adicion\w*)\b")
TAKES = rule(r"\b(?:take|off|cross|tick|scratch|remove|delete|drop|clear|empty|erase|bought|quit\w*|borr\w*|streich\w*|entfern\w*|enl[eè]ve\w*|togli\w*)\b")

# ---- several things in one sentence ----------------------------------------
LOOSE = rule(r"\b(?:this|that|these|those|here|there|it|them|they|no|wait|actually|i mean|sorry|never ?mind|selected|highlighted|marked|the list|my list|(?:my|our|the) [\w-]+ list|my notes)\b|\?|"
             r"^(?:all |all of )?(?:the )?(?:ingredients?|rest|same|stuff|things?|something|anything|everything|whatever|what|all|which|who|how|items?|nothing|on|an? (?:poem|e-?mail|letter|message|story|song|joke))\b|^(?:add|put|take|remove)\b|(?:^|\band )(?:go|switch|jump|return|scroll|move)(?: back| over)?$|"
             rf"^(?:some |{'|'.join([*reflex.NUMBERS, *reflex.TENS])}|\d)*\s*(?:more)?$")
_LOOK = "red green white black brown yellow orange blue sweet sour hot cold mild spicy big small large fresh frozen dark light".replace(" ", "|")
TWO = rule(r"\b(?:salt and (?:pepper|vinegar)|mac(?:aroni)? and cheese|half and half|peanut butter and jelly|ham and cheese|cream and onion|fish and chips|cookies and cream|black and decker|head and shoulders|ben and jerry'?s?|arm and hammer|"
           rf"johnson and johnson|m and m'?s?|gin and tonic|pork and beans|biscuits and gravy|dungeons and dragons|(?:{_LOOK}) and (?:{_LOOK})(?= \w))\b")
DOER = rule(r"(?:accept|answer|apply|arrange|ask|bake|book|bring|build|buy|call|cancel|change|charge|check|clean|collect|cook|deliver|do|draft|drop|edit|email|empty|feed|fill|find|finish|fix|follow|get|give|go|hang|install|iron|keep|learn|look|mail|"
            r"make|meet|message|mow|move|order|organize|pack|paint|pay|phone|pick|plan|post|practice|prepare|print|put|read|record|remind|renew|repair|replace|reply|return|review|schedule|sell|send|set|sign|start|stop|study|submit|take|talk|tell|"
            r"test|text|throw|try|update|upload|vacuum|visit|walk|wash|water|wrap|write)\b")
TITLES = rule(r"\b(?:movies?|films?|books?|songs?|music|albums?|shows?|series|games?|bands?)\b")     # "Fast and Furious" is one of them, "Alien and Dune" are two
UNIT = (r"(?:bottles?|cans?|bags?|box(?:es)?|packs?|packets?|packages?|cartons?|jars?|loa(?:f|ves)|pounds?|lbs?|kilos?|kilograms?|kg|grams?|g|liters?|litres?|l|ml|gallons?|dozen|bunch(?:es)?|heads?|sticks?|rolls?|cups?|ounces?|oz|slices?|pieces?|"
        r"cases?|tubs?|tins?|bars?|sacks?|pints?|quarts?|six-?packs?|pairs?|sets?)")
# "2 inch nails" and "9 am standup" are no two or nine of something: that number belongs to the name. "3 meters of rope" is an amount
SIZE = (r"(?! ?(?:inch(?:es)?|mm|cm|km|m(?! and\b)|(?:milli|centi|kilo)?met(?:er|re)s?|miles?|feet|foot|ft|yards?|by|gauge|grit|ply|mg|watts?|volts?|amps?|gb|tb|gigabytes?|terabytes?|percent|degrees?|"
        r"am|pm|a\.m|p\.m|o'?clock|minutes?|mins?|hours?|days?|weeks?|months?|years?)\b(?! of\b))")
AMOUNT = rule(rf"(?P<n>half a dozen|a dozen|a couple(?: of)?|an?(?= {UNIT}\b)|(?:\d+(?:[.,]\d+)?|{'|'.join([*reflex.NUMBERS, *reflex.TENS])}){SIZE})(?:(?P<more> more)?(?: (?P<unit>{UNIT})(?: of)?(?= ))?|(?P<short>kg|g|l|ml|oz|lbs?)(?: of)?) (?P<thing>.+)")
WORTH = {"half a dozen": 6, "a dozen": 12, "a couple": 2, "a couple of": 2, "a": 1, "an": 1, **reflex.NUMBERS, **reflex.TENS}
SECRET = "that looks like a password, a key or a card number, and I never keep those"


def one(text, n=400):
    return re.sub(r"\s+", " ", str(text or "")).strip()[:n].rstrip()


def listed(some):
    return ", ".join(some[:-1]) + " and " + some[-1] if len(some) > 1 else "".join(some)


def cap(text):
    return text[:1].upper() + text[1:]


def things(n):
    return f"{n} thing{'s' * (n != 1)}"


def single(word):
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    return word[:-2] if len(word) > 4 and re.search(r"(?:ch|sh|x|ss|o)es$", word) else word[:-1] if len(word) > 3 and re.search(r"[^su']s$", word) else word


def amount(item):
    """How many, of what kind, more of it or not, and of what: "two bottles of milk" is 2, bottle, False, milk."""
    m = AMOUNT.fullmatch(item)
    if not m:
        return None, "", False, item
    said = m["n"].casefold()
    return WORTH.get(said) or float(said.replace(",", ".")), single((m["unit"] or m["short"] or "").casefold()), bool(m["more"]), m["thing"]


def key(item):
    """What makes two entries the same thing: "Eggs", "12 eggs" and "the egg", or "ten minute walk" and "10 minute walk"."""
    thing = amount(item)[3]
    return tuple(single(words.DIGITS.get(w, w)) for w in words.clean(thing) if w not in ("the", "a", "an", "some", "my")) or (thing.casefold(),)


def merged(old, new):
    """An entry when the same thing is said again: the old one, one with the new amount, or None when the two cannot be added up."""
    (n, unit, _, _), (m, kind, more, _) = amount(old), amount(new)
    if m is None or not more and (n, unit) == (m, kind):
        return old
    if not more:
        return new
    if n is None:
        return without(new)
    return f"{n + m:g}{new[re.search(r'(?i) more', new).end():]}" if unit == kind else None


def less(old, want):
    """"Take two eggs off", when there are 12, leaves 10 eggs. None when all of it is meant."""
    (n, unit, _, _), (m, kind, _, _), at = amount(old), amount(want), AMOUNT.fullmatch(old)
    return f"{n - m:g}{old[at.end('n'):]}" if n and m and n > m and unit == kind else None


def without(item):
    """"Two more eggs", when there were none, are two eggs."""
    return re.sub(r"(?i) more\b", "", item, count=1) if amount(item)[2] else item


def clean(item, shop=False):
    item = re.sub(r"^(?:[-*•#]+ |\[[ xX]?\] )+", "", one(item)).strip(" ,;:").rstrip(".!")
    if shop:
        item = re.sub(r"(?i)^(?:some more|some|the|buy|get)\s+(?=\w)", "", item)
        if not AMOUNT.fullmatch(item) and not re.match(r"(?i)a (?:lot|few|couple|dozen|half)\b", item):
            item = re.sub(r"(?i)^an?\s+(?=\w)", "", item)
    return item


def pieces(text, name):
    """The things in "milk, two bottles of wine and salt and pepper", or None when that is not certain."""
    text = one(re.sub(r"(?i)(?:^|[\s,]+)\b(?:um+|uh+|uhm|hmm)\b,?", " ", text), 4000).strip(" ,.;:!")
    shop = name == SHOPPING
    if not text or LOOSE.search(text) or TITLES.search(name) and re.search(r"(?i)\band\b", text):
        return None
    if name == NOTES:
        return [cap(text)]
    if shop:                                    # he paused, and it was written down as sentences: "Milk. Eggs."
        text = re.sub(r"\.\s+[A-Z](?=[a-z])", lambda m: m[0].lower(), text)
    hold = TWO.sub(lambda m: re.sub(r"(?i) and ", "\0", m[0]), text)
    gap = r"(?:\s*[,;]\s+(?:and (?:also |then )?|also |plus )?" + r"|\.\s+(?:and |also )*" * shop + r"|\s+(?:and(?: also| then)?|plus|as well as)\s+)"
    if not shop and DOER.match(hold):
        gap += rf"(?={DOER.pattern})"           # "call mom and dad, and pay the rent" are two things to do
    out = [clean(x.replace("\0", " and "), shop) for x in re.split(gap, hold, flags=re.I)]
    if not all(out) or any(map(LOOSE.search, out)) or shop and any(len(x.split()) > 4 and " of " not in x for x in out):
        return None                             # "milk eggs bread cheese butter ham": somebody has to think about where one ends
    return out


class Sure(dict):
    """A step that his own words were, exactly. One that a model wrote is never this."""


class Lists:
    DO, PAGE, WHOLE = {"list"}, {"lists"}, True         # WHOLE: his words as they were written down, because of the commas and the capitals
    PROMPT = '''{"do":"list","act":"add|remove|read|clear|copy|open","list":"shopping","items":["2 eggs"]}  his lists and "notes"'''

    def __init__(self, host):
        self.host, self.lock, self.home = host, threading.RLock(), host.data / "lists"
        self.near, self.at, self.read_to = None, 0.0, 0         # the list he spoke of last, when, and how far it was read out
        self.new = {}                           # for "forget the last ten minutes": each entry written since the start, with when that was and what stood there before, for every change of it

    # ---- files ---------------------------------------------------------------
    def files(self):
        try:
            return sorted(p for p in self.home.iterdir() if p.suffix.casefold() == ".txt")
        except OSError:
            return []

    def called(self, name):
        """One name for "grocery", "Groceries" and the file "Shopping list.txt"."""
        name = one(name).replace("’", "'").casefold().removesuffix(" list")
        return SAME.get(re.sub(r"[ _-]", "", name)) or name

    def names(self):
        return list(dict.fromkeys(self.called(p.stem) for p in self.files()))

    def path(self, name):
        return next((p for p in self.files() if self.called(p.stem) == name), self.home / ("Notes.txt" if name == NOTES else f"{cap(name)} list.txt"))

    def load(self, name):
        """The path, the bytes, the lines with their ends, and how the file was written: by this program, by him, or by an old editor."""
        path = self.path(name)
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return path, None, [], "utf-8"
        except OSError:
            raise Trouble(f"{path.name} cannot be read right now")
        code = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig" if raw[:3] == b"\xef\xbb\xbf" else "utf-8"
        try:
            text = raw.decode(code)
        except UnicodeDecodeError:
            code, text = "cp1252", raw.decode("cp1252", "replace")
        return path, raw, re.findall(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$", text), code

    @staticmethod
    def item(line):
        """What stands on a line, or "" for an empty one, a heading, and one he ticked off himself."""
        line = line.strip()
        return "" if re.match(r"# |(?:[-*•] )?\[[xX]\]", line) else re.sub(r"^(?:(?:[-*•]|\d+[.)])\s+)?(?:\[ ?\]\s*)?", "", line)

    def items(self, name):
        return [x for x in map(self.item, self.load(name)[2]) if x]

    def save(self, name, change, back=True):
        """change(lines, end) gives the new lines. Read, changed and written in one go, so two at once lose nothing. "Undo that" puts the very same bytes back."""
        with self.lock:
            path, was, lines, code = self.load(name)
            new = change(list(lines), next((m[0] for x in lines if (m := re.search(r"[\r\n]+$", x))), "\r\n"))
            if new == lines:
                return
            try:
                raw = "".join(new).encode(code)
            except UnicodeEncodeError:
                raw = "".join(new).encode("utf-8-sig")
            keep(path, raw)
            if path.read_bytes() != raw:
                raise Trouble(f"{path.name} did not take that")
            olds, news = list(map(self.item, lines)), list(map(self.item, new))
            had = set(olds)
            for n, x in enumerate(news if back else ()):        # what lately() puts back is not new
                if x and x not in had:          # as long as nothing was taken off, they stand in the same order. Else it is the one that went and was the same thing
                    before = olds[n] if n < len(olds) <= len(news) else next((o for o in olds if o not in news and key(o) == key(x)), "")
                    self.new[name, x] = [*self.new.get((name, before), ()), (time.time(), before)]

        def put_back():
            with self.lock:
                if not path.exists() or path.read_bytes() != raw:
                    raise undo.Left(f"{cap(self.his(name))} changed since, so I left that alone.")
                path.unlink() if was is None else keep(path, was)
            self.show()
        if back:
            past = undo.past(self.host)         # a click in the panel is one thing by itself, whatever he asked for last or is still being done
            undo.note(self.host, "list", f"Put {self.his(name)} back as {'they were' if name == NOTES else 'it was'}.", put_back, job=past.job + (past.count + 1) / 1e6 if back == "click" and past else None)
        self.show()

    @staticmethod
    def his(name):
        return "your notes" if name == NOTES else f"your {name} list"

    # ---- his words -------------------------------------------------------------
    def recent(self, most=NEAR):
        return self.near if self.near and time.time() - self.at < most else None

    def which(self, m, make=False):
        """The list these words mean. "" when it could be several, None when it is none of these. make: a new one may be begun."""
        got = m.groupdict()
        whose = (got.get("whose") or "my").casefold()
        if got.get("alone"):
            return self.called(got["alone"])
        if got.get("it"):
            return self.recent(120)
        if not got.get("name"):
            if self.recent() or whose in ("the", "that"):
                return self.recent()
            full = [n for n in self.names() if n != NOTES and self.items(n)]
            return full[0] if len(full) == 1 else "" if full or not make else TODO if DOER.match(m["items"]) else SHOPPING
        name = self.called(got["name"])
        if name in SAME.values():
            return name
        hit = next((n for n in self.names() if single(n) == single(name)), None)
        return hit or (name if make and whose in ("my", "our") and not ELSE.search(name) and "'s" not in name else None)

    def elsewhere(self, name, window, bare=False):
        """Is a list of that name, or an app for lists, in front of him? Then he may mean that one."""
        title, app, url = (str(getattr(window, x, "") or "") for x in ("title", "app", "url"))
        if window is None or ".txt" in title or title.startswith("TerpPilot"):
            return False
        if bare and any(THEIRS.fullmatch(str(r.get("label") or "")) for r in list((getattr(window, "rows", None) or {}).values())):
            return True
        same = lambda text: re.sub(r"to[ -]?do\b", "to-do", text.casefold()).strip()
        return bool(APPS.search(f"{title} {app} {url}")) or name != NOTES and (f"{name} list" in same(title) or any(
            same(str(r.get("label") or "")) == f"{name} list" for r in list((getattr(window, "rows", None) or {}).values())))

    def quick(self, said, window=None):
        near = self.recent()
        if len(said) > 1500 or not (near or MENTION.search(said)):
            return None
        text = HEAD.sub("", one(said, 1500).replace("’", "'"))
        step = self.dictated(text) or self.meant(TAIL.sub("", text), near)
        if not step or step.get("list") and self.elsewhere(step["list"], window, not near and bool(BARE.search(text))):
            return None
        if step["act"] in ("read", "has", "lists"):
            rest = reflex.parts(reflex.gist(str(getattr(self.host.terppilot, "goal", "") or "")))
            if said in rest[:-1]:
                return None                     # "what's on my list, and open YouTube": an answer ends the request here, so the brain does both
        return Sure(step, do="list", aloud=True)

    def dictated(self, text):
        m = NOTE.fullmatch(text)
        what = m and re.sub(r"[\s,.]+$", "", m["items"])
        if not what or words.trails(m["items"]) or not words.clean(what):
            return None
        if ":" not in m["gap"] and re.match(r"(?i)(?:in|on|into|of|about|for|at|under|here|this|that|it|these|those|what|with|from|next|when|whenever|if)\b", what):
            return None                         # "take a note of this number", "... in Notion", "... when Ada calls"
        if m["to"] and ":" not in m["gap"] and not DOER.match(what):
            return None                         # "write a note to Ada": that is for her
        if (m["verb"] or "").casefold() == "make" and re.match(r"(?i)(?:my|our|i|i'm|i've|we)\b", what):
            return None                         # a fact about him: memory.py keeps those
        return dict(act="add", list=NOTES, items=[cap(what)], more=True)        # what he dictates has no clear end

    def meant(self, text, near):
        if WHICH.fullmatch(text):
            return dict(act="lists")
        if near and self.read_to and REST.fullmatch(text):
            return dict(act="read", list=near, rest=True)
        if m := CLEAR.fullmatch(text):
            name = self.which(m)
            return None if name is None else dict(act="clear", list=name)
        for act, rules in (("copy", [COPY]), ("open", [OPEN]), ("read", READ)):
            if m := first(rules, text):
                got = {k: v for k, v in m.groupdict().items() if v}
                name = SHOPPING if "buy" in got else NOTES if not got.keys() - {"count"} else self.which(m)
                if name is None or ("buy" in got or act == "open") and not (name and self.path(name).exists()):
                    return None
                return dict(act=act, list=name, count="count" in got)
        if m := OFF.fullmatch(text) or near and first(OFF_IT, text):
            name = self.which(m) if m.re is OFF else near
            if re.fullmatch(r"(?i)(?:everything|all(?: of (?:it|them)| (?:the )?(?:items|things))?|the whole thing)", m["items"]):
                return None if name is None else dict(act="clear", list=name)
            got = name and self.found(name, m["items"])
            return dict(act="remove", list=name, items=got) if got and (m.re is OFF or all(self.hits(name, x) for x in got)) else None
        m = first(CHANGE, text)
        if m := m or near and first(CHANGE_IT, text):
            name, to = self.which(m) if m.re in CHANGE else near, clean(m["to"], True)
            old = name and self.hits(name, m.groupdict().get("items") or amount(to)[3])
            just = AMOUNT.fullmatch(to + " x")
            if not old or len(old) > 1 or not (just and just["thing"] == "x") and LOOSE.search(to):
                return None
            if just and just["thing"] == "x":       # "change the eggs to 12"
                to += " of " * bool(just["unit"] or just["short"]) or " "
                to += amount(old[0])[3]
            return dict(act="change", list=name, items=old, to=to)
        if m := HAS.fullmatch(text):
            name = self.which(m)
            got = name and pieces(re.sub(r"(?i)^(?:any|the)\s+", "", m["items"]), name)
            return dict(act="has", list=name, items=got) if got else None
        if m := first(ADD, text) or START.fullmatch(text):
            name, more = self.which(m, True), m.groupdict().get("more")
            if not name or m.re is START and self.items(name):
                return None                     # he has one with things on it: a new one, or that one?
            if more and (DOER.match(more) or words.has_order(more) or MENTION.search(more)):
                return None                     # "... and call the dentist" is something else to do
            got, rest = pieces(m["items"], name), pieces(more, name) if more else []
            return dict(act="add", list=name, items=got + rest) if got and rest is not None else None
        if self.recent(AGAIN) == SHOPPING and (m := MORE.fullmatch(text)):
            got = pieces(m["items"], near) or []        # "add bread", right after it. Not "add a row": that is about the window
            other = re.search(r"(?i)\b(?:row|column|cell|caption|subtitle|chart|table|graph|music|sound|voice|effect|filter|layer|border|bold|italic|mode|colou?r|button|section|paragraph|heading|header|footer|formula|bookmark|extension|window|person|people|member|comment|tab|page|photo|picture|image|friend|note|event|file|folder|filter|link|contact|account|user|song|video|title|text|line|slide|reminder|timer|to|in|on|at|cart|basket|bag)s?\b", m["items"])
            if got and not other and not any(len(x.split()) > 4 or words.has_order(x) or DOER.match(x) for x in got):
                return dict(act="add", list=near, items=got)
        return None

    def hits(self, name, want):
        """The entries he means: that very thing, or else the ones with all his words in them."""
        have, wanted = self.items(name), key(clean(want, True))
        same = [x for x in have if x.casefold() == one(want).casefold()] or [x for x in have if key(x) == wanted]
        return list(dict.fromkeys(same or [x for x in have if set(wanted) <= set(key(x))]))

    def found(self, name, said):
        """What is to go: the things he names, one by one, or "the last one"."""
        if m := re.fullmatch(rf"(?i)the ({'|'.join(FIRST)})(?: (?:one|item|thing|entry|note))?", said):
            have, n = self.items(name), FIRST[m[1].casefold()]
            return [have[n]] if len(have) > n and have else None
        return None if LOOSE.search(said) or re.match(r"(?i)(?:the )?(?:first|last|next|other|top|bottom)\b", said) else [said] if self.hits(name, said) else pieces(said, name)

    # ---- doing it ----------------------------------------------------------------
    def serve(self, step, window=None):
        act, sure, items = str(step.get("act") or "read"), isinstance(step, Sure), step.get("items") or step.get("item") or []
        step["aloud"] = True                    # he may be in the kitchen, and there is no window to see it in
        if act == "lists":
            return self.lists()
        name = self.called(one(step.get("list"), 40))
        if not name:
            return "Which one? " * bool(self.names()) + self.lists()
        if re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or name.strip(". ") != name:
            raise Trouble(f"a list cannot be called {name!r}")
        items = [x for x in (clean(x, name == SHOPPING) for x in (items if isinstance(items, (list, tuple)) else [items])) if x]
        do = dict(add=self.add, remove=self.remove, clear=self.clear, read=self.tell, has=self.has, copy=self.copy, open=self.open, change=self.change).get(act)
        if not do:
            raise Trouble(f"there is no {act!r} for a list, only add, remove, read, clear, copy and open")
        out, tells = do(step, name, items, sure), act in ("read", "has")
        self.near, self.at = name, time.time()
        step["said"] = f"Looked at {self.his(name)}" if tells else out        # this goes into the call log, and what is on a list does not
        return None if sure and not tells else out          # told() says it then, and "add milk to my list and open YouTube" goes on to its second half

    def allowed(self, sure, items, how, what, both=False):
        """The things or the order have to be in his own words, and for taking off both. What a page wants on his list is his to decide."""
        said = str(self.host.said or "")
        about = HIS.search(said)                # "this list of posts" is not one of his: it takes "my", or that he just spoke of one
        about = about and (self.recent() or about[0].casefold() not in ("list", "lists", "checklist") or re.search(r"(?i)\b(?:my|our)\b", said))
        named = lambda x: (got := words.strange(amount(x)[3], said))[1] > len(got[0])          # "milk" is enough for "2 bottles of oat milk"
        if sure or about and (how.search(said) and all(map(named, items)) if both else how.search(said) or not any(words.strange(x, said)[0] for x in items)):
            return
        if not self.host.approve(what, ", ".join(items)):
            raise Declined("he said no, so nothing was changed")

    def add(self, step, name, items, sure):
        if not items:
            raise Trouble("there was nothing to put on it")
        if any(map(privacy.secret, items)):
            raise Trouble(SECRET)
        self.allowed(sure, items, PUTS, f"Add to {self.his(name)}")
        came, there, changed = [], [], []

        def put(lines, end):
            for item in items:
                at = next((n for n, x in enumerate(lines) if self.item(x) and (self.item(x) == item if name == NOTES else key(self.item(x)) == key(item))), None)
                old = "" if at is None else self.item(lines[at])
                now = old and (old if name == NOTES else merged(old, item))
                if now and now == old:
                    old in came or old in there or there.append(old)
                elif now:
                    lines[at] = lines[at].replace(old, now, 1)
                    changed.append((old, now))
                else:
                    if lines and not re.search(r"[\r\n]$", lines[-1]):
                        lines[-1] += end
                    # like the last line he has: with a dash, a box, or bare
                    mark = next((re.match(r"\s*(?:[-*•]\s+)?(?:\[ ?\]\s*)?", x)[0] for x in reversed(lines) if self.item(x)), "")
                    lines.append(mark + without(item) + end)
                    came.append(without(item))
            return lines
        self.save(name, put, sure if sure == "click" else True)
        if name == NOTES:
            return "Noted: " + "; ".join(came) + "." if came else "That is in your notes already."
        out = [f"Added {listed(came)} to {self.his(name)}."] if came else []
        out += [f"{cap(now)} now, it was {old}." for old, now in changed]
        out += [f"Already on {'it' if out else self.his(name)}: {listed(there)}."] if there else []
        return " ".join(out)

    def remove(self, step, name, items, sure):
        gone, missing, fewer = [], [], []
        for want in items:
            hit = self.hits(name, want)
            if len(hit) == 1 and (rest := less(hit[0], want)):
                fewer.append((hit[0], rest))
                continue
            if len(hit) > 1:
                return f"There is {listed(hit[:5])} on {self.his(name)}. Say which one."
            (gone if hit else missing).extend(hit or [want])
        gone = list(dict.fromkeys(gone))
        if not gone and not fewer:
            return f"Not on {self.his(name)}: {listed(missing) or 'that'}."
        left = [x for x in self.items(name) if x not in gone]
        if not sure and not left and len(gone) > 1:         # all of them, one by one, is clearing it
            return self.clear(step, name, items, sure)
        self.allowed(sure, gone + [old for old, _ in fewer], TAKES, f"Take off {self.his(name)}", both=True)
        now = dict(fewer)
        self.save(name, lambda lines, end: [x.replace(self.item(x), now.get(self.item(x), self.item(x)), 1) for x in lines if self.item(x) not in gone])
        return " ".join([f"Took {listed(gone)} off {self.his(name)}."] * bool(gone) + [f"{cap(new)} now, it was {old}." for old, new in fewer]) + (f" Not on it: {listed(missing)}." if missing else "") + ("" if left else " Nothing is left on it.")

    def change(self, step, name, items, sure):
        to = clean(step.get("to"), name == SHOPPING)
        hit = self.hits(name, items[0]) if items and to else []
        if len(hit) != 1:
            raise Trouble("it is not clear which one to change, or to what")
        if privacy.secret(to):
            raise Trouble(SECRET)
        self.allowed(sure, [to], PUTS, f"Change {hit[0]} on {self.his(name)}")
        self.save(name, lambda lines, end: [x.replace(hit[0], to, 1) if self.item(x) == hit[0] else x for x in lines])
        return f"{cap(to)} now, it was {hit[0]}."

    def clear(self, step, name, items, sure):
        """Always asks, with everything that would go in front of him. What is written on it meanwhile stays."""
        self.host.private()                     # the question holds all of it, and that stays out of the call log as well
        done = lambda x: not self.item(x) and bool(x.strip()) and not x.lstrip().startswith("# ")      # ticked off by him: it goes too, so it is shown
        ticked = [x.strip() for x in self.load(name)[2] if done(x)]
        had = self.items(name) + ticked
        if not had:
            return f"There is nothing on {self.his(name)}."
        if not self.host.approve(f"Clear {self.his(name)}, {things(len(had))}", many=had):
            return f"Okay, I left {self.his(name)} alone."
        self.save(name, lambda lines, end: [x for x in lines if (self.item(x) or done(x) and x.strip()) and (self.item(x) or x.strip()) not in had or x.lstrip().startswith("# ")])
        left = self.items(name)
        return f"Cleared {self.his(name)}." + (f" This came on it just now, so it stays: {listed(left)}." if left else "")

    def tell(self, step, name, items, sure):
        self.host.private()                     # what is on it stays out of the call log
        have = self.items(name)
        if not have or step.get("count"):
            return f"There {'is nothing' if not have else 'are ' + things(len(have)) if len(have) > 1 else 'is one thing'} on {self.his(name)}." if name != NOTES else f"You have {len(have) or 'no'} note{'s' * (len(have) != 1)}."
        if not sure:                            # the brain wants it for something, so it gets all there is room for
            return f"{things(len(have))} on {self.his(name)}: " + "; ".join(have)
        at, most = self.read_to if step.get("rest") else 0, 5 if name == NOTES else 15
        some, more = have[at:at + most], len(have) - at - most
        self.read_to = at + most if more > 0 else 0
        head = "" if at else f"You have {len(have)} note{'s' * (len(have) > 1)}: " if name == NOTES else f"{things(len(have))} on {self.his(name)}: "
        return head + (". ".join(x.rstrip(".") for x in some) if name == NOTES else ", ".join(some) if more > 0 else listed(some)) + "." + (f" And {more} more. Say the rest, or open {'my notes' if name == NOTES else 'the list'}." if more > 0 else "")

    def has(self, step, name, items, sure):
        self.host.private()
        got = {x: self.hits(name, x) for x in items}
        yes, no = [y for x in items for y in got[x]], [x for x in items if not got[x]]
        return " ".join(([f"Yes, on {self.his(name)}: {listed(yes)}."] if yes else []) + ([f"{'Not on it' if yes else f'No, not on {self.his(name)}'}: {listed(no)}."] if no else []))

    def copy(self, step, name, items, sure):
        have, clip = self.items(name), self.host.owner("sys")
        if not have:
            return f"There is nothing on {self.his(name)} to copy."
        if clip is None:
            raise Trouble("copying needs the part called Windows and files, and that is switched off")
        clip.serve(dict(do="sys", act="copy", text="\r\n".join(have)), None)
        return f"Copied {self.his(name)}, {things(len(have))}."

    def open(self, step, name, items, sure):
        import native
        path = self.path(name)
        if not path.exists():
            raise Trouble(f"there is nothing on {self.his(name)} yet")
        native.launch(f'"{path}"')
        return f"Opened {self.his(name)}."

    def lists(self):
        have = [("notes" if n == NOTES else f"a {n} list") + f" with {things(len(self.items(n)))}" for n in self.names()]
        return f"You have {listed(have)}." if have else "You have no lists yet. Say add milk to my shopping list."

    # ---- the panel, and the rest of the app ----------------------------------------
    def show(self):
        out = []
        for n in self.names():
            try:
                out.append(dict(name=n, title={"notes":"笔记","shopping":"购物","to-do":"待办"}.get(n, cap(n)), items=self.items(n)))
            except Trouble:
                continue                        # one that is locked just now must not make a change to another look as if it had failed
        self.host.push(t="lists", do="list", lists=out)

    def clicked(self, d):
        """His own click in the panel, so nothing is asked."""
        name, item, do = self.called(one(d.get("name"), 40)), one(d.get("item")), d.get("do")
        if name and item and do == "add":
            self.add({}, name, pieces(item, name) or [item], "click")
        elif name and item and do == "remove":
            self.save(name, lambda lines, end: [x for x in lines if one(self.item(x)) != item], "click")
        elif name and do == "open":
            self.open({}, name, [], True)
        self.show()

    def noted(self, goal, r):
        """Only right after it do "it" and "add bread" mean the list."""
        if not any(s.get("do") in ("list", "undo") for s in r.get("steps") or []):
            self.near = None

    def lately(self, since):
        """He wants the last minutes forgotten, and with them what he had written down in them. Gives the files that could not follow."""
        late, held = {k for k, past in self.new.items() if past[-1][0] >= since}, {}

        def before(name, line):                 # "eggs" from last week that he made "a dozen eggs" just now are eggs again
            x = self.item(line)
            old = next((old for at, old in self.new.get((name, x), ()) if at >= since), x)
            return line if old == x else old and line.replace(x, old, 1)
        for name in {n for n, _ in late}:
            try:
                self.save(name, lambda lines, end: [y for x in lines if (y := before(name, x))], back=False)
            except (Trouble, OSError):
                held[name] = self.path(name).name
        self.near, self.new = None, {k: past for k, past in self.new.items() if k not in late or k[0] in held}         # those that could not follow are there still, for when he says it again
        return list(held.values())

    def told(self, step):
        return str(step.get("said") or "Looked at the list").rstrip(".")

    def around(self):
        """Only when the request is about a list: every other one goes out as short as before."""
        near = self.recent()
        if not (near or HIS.search(str(getattr(self.host.terppilot, "goal", "") or ""))):
            return ""
        have = ", ".join(f"{n} ({len(self.items(n))})" for n in self.names()) or "none yet"
        return (f"His lists: {have}." + (f" The last one he spoke of: {near}." if near else "") +
                ' The list step is for these and for quick notes (list "notes"), never remember. One thing per item, with its amount. After read, look. A list in a window is not one of these.')

    def stop(self):
        pass

    def close(self):
        pass


def first(rules, text):
    return next((m for r in rules if (m := r.fullmatch(text))), None)
