"""Dictation that fits the program, and saved texts that a short phrase puts in.

In a chat the last full stop is left out, a mail gets its greeting and its closing on lines of their own, a search box and a code editor get no capital and
no full stop he did not ask for. "Insert my address" puts in the text he saved under that name. All of it is one small file, data/dictation.toml:

  Kept       that file, read again whenever it has changed
  shape()    what he said, as it is written in that kind of place. Rules only: no word is added, and none is lost
  Styles     what he can say and click about it
"""
import re
import threading
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import tomllib

import pilot
import pc
import privacy
import reflex
import tongue
import undo
import words
from native import c, k
from pc import Trouble

KINDS = dict(plain="照你说的", chat="结尾不加句号", casual="小写字母，结尾不加句号", mail="称呼和落款单独成行",
             search="不大写，不加句号", code="开头不大写，结尾不加句号")
GROUPS = dict(chat=("聊天", ("plain", "chat", "casual")), mail=("邮件", ("plain", "mail")), search=("搜索框", ("plain", "search")), code=("代码编辑器", ("plain", "code")))
flat = lambda name: " ".join(re.sub(r"[-_.\s]+", " ", re.sub(r"(?i)\.exe$", "", str(name or ""))).casefold().split())        # "ms-teams.exe" is "ms teams", and Notepad++ is not Notepad
# What is known from the start: what he calls it, then its programs and sites.
KNOWN = [(kind, name, {x if "." in x else flat(x) for x in also.split(", ")}) for kind, lines in dict(
    chat="""discord: discord, discordptb, discordcanary, discord.com
            slack: slack, slack.com
            teams: teams, ms teams, msteams, teams.microsoft.com, teams.live.com, teams.cloud.microsoft
            whatsapp: whatsapp, whatsapp root, web.whatsapp.com
            telegram: telegram, web.telegram.org
            signal: signal
            messenger: messenger, messenger.com
            google chat: chat.google.com
            element: element, app.element.io
            zulip: zulip, zulipchat.com
            mattermost: mattermost""",
    mail="""outlook: outlook, olk, hxoutlook, outlook.live.com, outlook.office.com, outlook.office365.com, outlook.cloud.microsoft
            gmail: mail.google.com
            thunderbird: thunderbird, betterbird
            proton mail: proton mail, mail.proton.me
            yahoo mail: mail.yahoo.com
            fastmail: app.fastmail.com
            mailspring: mailspring""",
    code="""vs code: code, code insiders, vscodium, vscode.dev, github.dev, visual studio code
            cursor: cursor
            windsurf: windsurf
            visual studio: devenv
            sublime text: sublime_text
            notepad++: notepad++
            zed: zed
            jetbrains: idea64, pycharm64, webstorm64, phpstorm64, rider64, clion64, goland64, rustrover64
            android studio: studio64""").items() for name, also in (line.strip().split(": ") for line in lines.splitlines())]
MOST, LONG = 200, 5000                      # how many texts, and how long one may be
HEAD = """# How dictation writes in each kind of program, and your saved texts.
# Change it here, in Settings or by voice. It counts from the next dictation. Lines like this one are not kept.
#
# [programs]  chat = "casual"  is for all chats, and  slack = "plain"  or  "news.example.com" = "chat"  for one program or site.
#             There is: %s
# [texts]     "my address" = "12 Oak Street"  goes in when you say "insert my address". {date}, {time} and {clipboard} are filled in.
""" % ", ".join(KINDS)

# A box to search in, in the languages it can be spoken to.
SEARCH = re.compile(r"^\W*(?:search|find (?:in|on)|suchen?|buscar?|pesquisar?|procurar|recherche[rz]?|chercher|cerca)\b|^(?!\W*(?:message|reply|nachricht|mensaje|mensagem|messaggio)\b).*(?<![#\w-])(?:search(?: (?:box|bar|field))?|suche)\W*$", re.I)          # "Message #job-search" is a chat
TALKS = re.compile(r"\b(?:chat|message|ask|prompt|comment|commit|source control|reply)\b", re.I)          # in a code editor, a box for sentences
squash = lambda name: "".join(words.DIGITS.get(w, w) for w in words.clean(str(name))).replace("'", "")


# ---- how it is written -------------------------------------------------------
SHORT = {"etc", "inc", "ltd", "corp", "jr", "sr", "approx", "usw", "ecc"}       # their full stop is part of the word
GREET = dict(en=r"dear|hi|hello|hey|good (?:morning|afternoon|evening)", de=r"sehr geehrte[rs]?|liebe[rs]?|hallo|guten (?:morgen|tag|abend)", es=r"querid[oa]s?|estimad[oa]s?|hola|buenos d\u00edas|buenas (?:tardes|noches)",
             fr=r"cher|ch\u00e8re|chers|bonjour|bonsoir|salut", pt=r"prezad[oa]s?|car[oa]s?|ol\u00e1|oi|bom dia|boa (?:tarde|noite)", it=r"gentil[ei]|car[oaie]|ciao|buongiorno|buonasera")
CLOSE = dict(en=r"(?:(?:kind|best|warm) )?regards|best wishes|yours (?:sincerely|truly|faithfully)|sincerely(?: yours)?|all the best", de=r"mit (?:freundlichen|besten|lieben|herzlichen) gr\u00fc\u00dfen|(?:viele|liebe|beste|sch\u00f6ne) gr\u00fc\u00dfe",
             es=r"(?:un )?saludos?(?: cordial(?:es)?)?|atentamente", fr=r"(?:bien )?cordialement|bien \u00e0 vous", pt=r"atenciosamente|cumprimentos|abra\u00e7os", it=r"(?:cordiali |distinti )?saluti")
WEAK = r"(?:many )?thanks|thank you|cheers|best|talk soon"                       # these close a mail only with a name behind them, and only a mail that began with a greeting
WHO = "(?:(?:Dr|Mr|Mrs|Ms|Prof|St)\\. ?|[A-Z\u00c0-\u00de][\\w'\u2019-]* ?|(?:all|everyone|everybody|team|both|there|again|folks|and|or|sir|madam)\\b ?)"


def unstopped(text):
    """Without the full stop at the very end. The one in "etc." and "p.m." stays."""
    if text.endswith("\u3002"):
        return text[:-1]
    last = text.split()[-1][:-1] if text.endswith(".") and not text.endswith("..") else ""
    return text[:-1] if last and last.casefold() not in SHORT and not re.fullmatch(r"(?:[^\W\d_]\.)+[^\W\d_]", last) else text


def small(word):
    """In small letters, unless its capitals mean something: USB, TerpPilot."""
    return word.lower() if word[1:].islower() or word in ("A", "I") or word[:2] in ("I'", "I\u2019") else word


def letter(text):
    """A mail that was said in one go: "Hi Tom, thanks for the call. Best regards, Anna." The marks he puts himself stay as they are."""
    code = tongue.code if tongue.code in GREET else "en"
    hello = re.match(rf"((?i:{GREET[code]}))\b(?:,? ((?:{WHO}){{1,5}}))?([,.!:]) +(?=\S)", text)
    who = (hello[2] or "").strip(" ,") if hello else ""
    if hello:
        rest = text[hello.end():]
        text = hello[1] + (" " + who if who else "") + (hello[3] if hello[3] in "!:" else ",") + "\n\n" + (rest if code in ("de", "pt", "it") else rest[0].upper() + rest[1:])
    name = rf"(?P<who>(?!(?:and|or) )(?:{WHO}){{1,3}})"
    end = re.search(rf"(?:(?<=[.!?\u2026]) +|(?<=[\ue000-\uf8ff])\s+)(?P<bye>(?i:{CLOSE[code]}))(?:[,.]? {name})?(?:[.!,]? *$|[.!] +(?=\S))", text)
    if not end and hello and code == "en":
        end = re.search(rf"(?<=[.!?\u2026]) +(?P<bye>(?i:{WEAK})),? {name}[.!]? *$", text)
        end = end if end and end["who"].strip(" ,").casefold() != who.casefold() else None           # "Hi Tom, ... Thanks, Tom" thanks him
    if end:
        by, rest = (end["who"] or "").strip(" ,"), text[end.end():]
        text = text[:end.start()] + "\n\n" + end["bye"] + (("" if code == "de" else ",") + "\n" + by if by else "") + ("\n\n" + rest if rest else "")
    return text


def shape(text, kind, own=(), start=True):
    """own: words he wants written just so. start: nothing stands before it in the box."""
    if not text or kind == "plain":
        return text
    if kind == "mail":
        return letter(text) if start or not re.match(rf"(?i:{GREET.get(tongue.code, GREET['en'])})\b", text) else text
    text, keep = unstopped(text), {x for name in own for x in name.split()}
    if kind == "casual":
        return re.sub(r"(?<![\w@#/.:])[^\W\d_][\w'\u2019]*", lambda m: m[0] if m[0] in keep else small(m[0]), text)
    if kind in ("search", "code"):
        first = re.match(r"[^\W\d_][\w'\u2019]*", text)
        if first and first[0] not in keep and first[0] != "I" and first[0][:2] not in ("I'", "I\u2019"):
            text = small(first[0]) + text[first.end():]
        return " ".join(text.split()) if kind == "search" else text
    return text


# ---- the file ------------------------------------------------------------------
def quoted(text):
    """A piece of text as TOML has it, over several lines where it has them."""
    lines = ["".join(f"\\u{ord(x):04x}" if x < " " and x != "\t" or x == "\x7f" else "\\" + x if x in "\\\"" else x for x in line) for line in text.split("\n")]
    return f'"{lines[0]}"' if len(lines) < 2 else '"""\n' + "\n".join(lines) + '"""'


class Kept:
    def __init__(self, path=None, clip=lambda: ""):
        self.path, self.clip, self.lock, self.stamp = path and Path(path), clip, threading.RLock(), None
        self.programs, self.texts, self.wrong, self.rule = {}, {}, "", None

    def look(self):
        """As it is now. A slip in the file costs him nothing: what was good before it still counts, and he is told where it is."""
        try:
            s = self.path and self.path.stat()
            stamp = s and (s.st_mtime_ns, s.st_size)
        except OSError:
            stamp = None
        with self.lock:
            if stamp == self.stamp:
                return self
            try:
                d = tomllib.loads(self.path.read_text("utf-8-sig")) if stamp else {}
                programs, texts = d.get("programs", {}), d.get("texts", {})
                if not isinstance(programs, dict) or not isinstance(texts, dict):
                    raise ValueError("[programs] and [texts] stand in brackets")
                odd = [str(n) for n, v in programs.items() if not isinstance(v, str) or v not in KINDS or n in GROUPS and v not in GROUPS[n][1]] + [n for n, v in texts.items() if not isinstance(v, str) or not squash(n)]
                self.programs = {Styles.key(n): v for n, v in programs.items() if n not in odd}
                self.texts = {n: v[:LONG] for n, v in list(texts.items())[:MOST] if n not in odd}
                self.wrong = f"In dictation.toml I do not understand {', '.join(odd[:3])}" if odd else ""
            except OSError:                     # an editor has it open right now
                return self
            except ValueError as e:             # tomllib's own mistake is one, and so is a file in another writing
                self.wrong = f"dictation.toml has a mistake: {e}"[:200]
            self.stamp, self.rule = stamp, self.phrases()
        return self

    def write(self, programs=None, texts=None):
        with self.lock:
            self.look()
            if self.wrong:                      # writing it anew would throw away what he wrote there
                raise Trouble(f"{self.wrong}. Mend that first")
            programs, texts = self.programs if programs is None else programs, self.texts if texts is None else texts
            text = (HEAD + "\n[programs]\n" + "".join(f"{quoted(n)} = {quoted(v)}\n" for n, v in programs.items()) + "\n[texts]\n" + "".join(f"{quoted(n)} = {quoted(v)}\n" for n, v in texts.items()))
            try:
                pc.keep(self.path, text)
            except Trouble:                     # what he wanted saved does not stay behind in a half-finished file either
                self.path.with_name(self.path.name + ".new").unlink(missing_ok=True)
                raise
            self.stamp = 0
            self.look()

    # ---- which way where
    @staticmethod
    def place(window):
        """What it is: the program and the site as they are called, what it is known as, and how its title ends."""
        app, url = flat(getattr(window, "app", "")), str(getattr(window, "url", "") or "")
        site = (urlsplit(url).hostname or "").removeprefix("www.") if url.startswith("http") and app + ".exe" in reflex.BROWSERS else ""
        known = next((x for x in KNOWN if (any("." in a and (site == a or site.endswith("." + a)) for a in x[2]) if site else app in x[2])), None)
        return app, site, known, flat(re.split(r" [-\u2013\u2014|] ", privacy.BROWSER.sub("", str(getattr(window, "title", "") or "")))[-1])

    def style(self, window, label="", search=False):
        """label: what the box is called. search: it says of itself that it is one."""
        if not self.path:
            return "plain"
        app, site, known, title = self.place(window)
        own = next((v for n, v in self.look().programs.items() if n not in GROUPS and (known and n == flat(known[1]) or flat(n) == app and not site or n == title or "." in n and (site == n or site.endswith("." + n)) or n in site.split(".")[:-1])), None)
        kind = known[0] if known else "plain"
        if own != "plain" and (search or SEARCH.search(label)):
            own, kind = None, "search"
        elif kind == "code" and TALKS.search(label):
            kind = "plain"
        return own or self.programs.get(kind, kind)

    # ---- his texts
    def phrases(self):
        """What puts one in: "insert my address" as a sentence of its own, "snippet my address" anywhere, or a name of two words and more said on its own."""
        def rule(name):
            digit = {n: w for w, n in words.DIGITS.items()}
            return r"[\s-]*".join(f"(?:{x}|{digit[x]})" if x in digit else re.escape(x).replace("'", "['\u2019]?") for x in (words.DIGITS.get(w, w) for w in words.clean(name)))
        names = sorted(self.texts, key=len, reverse=True)
        if not names:
            return None
        every, long_ = "|".join(map(rule, names)), "|".join(rule(n) for n in names if len(words.clean(n)) > 1) or "(?!)"
        saved, begins = r"(?:snippet|saved text)(?: (?:called|named))?[,:]? ", r"(?:^|(?<=[.!?:] )|(?<=\n))"
        no, says = "".join(rf"(?<!\b{w} )" for w in "the a my this that your his her our each every".split()), "|".join(rf"(?<=\b{w} )" for w in ("is", "is,", "are", "at", "it's"))
        return re.compile(rf"(?:\b(?:insert|paste|put in|type) (?:the |my )?{saved}|{no}\b{saved}|(?:{says})insert )(?P<a>{every})(?!\w)(?P<mark>[.!?](?= |$))?"
                          rf"|{begins}(?:(?:please )?insert (?:the |my )?(?P<b>{every})|(?P<c>{long_}))(?P<end>[.!?](?= |$)|(?=\n|$))", re.I)

    def find(self, name):
        want = squash(name)
        return next((n for n in self.look().texts if squash(n) == want), None) or next((n for n in self.texts if want and squash(n).removeprefix("my") == want.removeprefix("my")), None)

    def fill(self, name):
        def now(what, how, *more):              # as he has set it in Windows
            out = c.create_unicode_buffer(80)
            what(None, how, None, None, out, 80, *more)
            return out.value
        text = self.texts[name].replace("{date}", now(k.GetDateFormatEx, 1, None)).replace("{time}", now(k.GetTimeFormatEx, 2))
        text = text.replace("{clipboard}", self.clip()[:LONG]) if "{clipboard}" in text else text
        return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text.replace("\r\n", "\n").replace("\r", "\n"))         # those would be keys, not letters

    def marked(self, text, had, whole=True):
        """The text with a sign in place of each saved text, and those texts: they go in as they are, whatever the style.
        had: what was filled in before, so that it stays the same while he speaks. whole: he is not in the middle of a phrase."""
        rule, held = self.look().rule, []

        def put(m):
            name, last = self.find(m["a"] or m["b"] or m["c"]), m.end() == len(text)
            if not name or last and not whole:          # "my address" may still become "my address is wrong"
                return m[0]
            if name not in had:
                had[name] = self.fill(name)
            body, mark = had[name], m["end"] or m["mark"] or ""
            held.append(body)
            lines, alone = "\n" in body, not text[:m.start()].rstrip(" ") or text[:m.start()].rstrip(" ")[-1] in ".!?:\n"
            if mark and (last and alone or lines or not body[-1:].isalnum() or "://" in body.split()[-1]):       # his full stop was the end of the order, not of the text
                mark = "\n" if lines and not last else ""
            return chr(SIGN + len(held) - 1) + mark
        text = rule.sub(put, text) if rule and text else text
        text = re.sub(r"([\ue000-\uf8ff]\n) ", r"\1", text)          # several lines, said as a sentence of their own, stand on their own lines
        return re.sub(r"(?<=[.!?:]) +([\ue000-\uf8ff])(?=\n|$)", lambda m: ("\n" if "\n" in held[ord(m[1]) - SIGN] else " ") + m[1], text), held

    def filled(self, text, had):
        return back(*self.marked(text, had))


SIGN = 0xE000                   # a letter that no font and no sentence has


def back(text, held, one_line=False):
    """The saved texts in place of their signs."""
    for n, body in enumerate(held):
        text = text.replace(chr(SIGN + n), " ".join(body.split()) if one_line else body)
    return text


def outward(me, text, window, row=None):
    """What to ask before this goes into a sheet: a formula in it, or on the clipboard, can send cells away. Nothing for all other places. me: the planner, which knows what stands there already."""
    return pilot.formula(me, dict(do="type", text=text), window, row)


def meant(name, said):
    """Did he say this name himself, as words of their own? "Start" is not "art". "Insert address" is meant for "my address", "the address bar" is not."""
    want, said = squash(name), [squash(w) for w in words.clean(said)]
    at = lambda name: [i for i in range(len(said)) if any("".join(said[i:j]) == name for j in range(i + 1, min(i + 12, len(said)) + 1))]
    return bool(at(want)) or any(re.search(r"\b(?:insert|paste|put in|type|write|snippet|saved text|called|named)(?: the)?$", " ".join(said[:i])) for i in at(want.removeprefix("my")))


kept = Kept()                   # the session puts his file here


# ---- what he can say -------------------------------------------------------------
WAY = {"plain": "plain", "normal": "plain", "plainly": "plain", "normally": "plain", "chat": "chat", "casual": "casual", "casually": "casual", "in small letters": "casual", "mail": "mail", "email": "mail", "e-mail": "mail", "e mail": "mail", "search": "search", "code": "code"}
_W, _HERE = "(?P<way>" + "|".join(sorted(WAY, key=len, reverse=True)) + ")", r"(?:here|(?:in|for|on) (?P<app>.+))"
SET = [re.compile(p) for p in (rf"(?:use|set|switch to|take) (?:the |a |an )?{_W} (?:dictation |writing )?style(?: {_HERE})?", rf"dictate (?=like |plain|normal|casual|in small)(?:like (?:a |an )?)?{_W}(?: message)? {_HERE}",
                               rf"(?:make|set|keep) (?:my |the )?dictation (?:to |to be )?{_W} {_HERE}", rf"(?:make|set|keep) (?:my |the )?dictation (?:here|(?:in|for|on) (?P<app>.+?)) (?:to |to be )?{_W}")]
HOW = re.compile(r"(?:what|which) (?:dictation |writing )?style (?:do you use|is used|is this|is on|do i have)(?: (?:here|in this app))?|how do you write (?:here|in this app)(?: when i dictate)?")
_S, _N = r"(?:snippet|saved text)", r"(?: (?:called|named))? (?!(?:of|from|for|that|which|with|about|in|on|to|at|by) )(?P<name>.+)"           # "a snippet that sorts" is code he wants
PUT = re.compile(rf"(?:insert|paste|put in|type|write) (?:the |my )?(?P<sure>{_S}(?: (?:called|named))? )?(?P<name>.+?)(?P<sure2> {_S})?(?: (?:in )?here)?")
KEEP = re.compile(rf"(?:save|keep|store|add|make) (?P<what>this|that|it|(?:the |my )?(?:marked|selected|highlighted) text|(?:what's on )?(?:the|my) clipboard|what i copied) (?:as )?(?:a |an |the |my )?(?:new )?{_S}(?:{_N})?|(?:add|make|create) (?:a |a new )?{_S}{_N.replace('name', 'name2')}")
DROP = re.compile(rf"(?:delete|remove|forget) (?:the |my )?{_S}{_N}|(?:delete|remove|forget) (?:the |my )?(?P<name2>.+) {_S}")
LIST = re.compile(rf"(?:what|which) {_S}s (?:do i have|are there|have i saved)|(?:list|show|read|tell) (?:me )?(?:all )?(?:of )?(?:my |the )?{_S}s|what are my {_S}s")
HERE = {"", "here", "this app", "this program", "this site", "this one", "this window"}
MANY = {"chat": "chat", "chats": "chat", "all chats": "chat", "chat apps": "chat", "mail": "mail", "mails": "mail", "email": "mail", "emails": "mail", "all mails": "mail", "search boxes": "search", "code editors": "code", "editors": "code"}


class Styles:
    DO, PROMPT, PAGE = {"saved"}, "", {"styles"}          # no standing words for the planner: it learns of the saved texts from around(), once there are any

    def __init__(self, host):
        self.host = host
        kept.path, kept.clip, kept.stamp = Path(host.data) / "dictation.toml", self.copied, 0         # 0: read it, whatever was there before
        kept.look()

    def copied(self):
        """What is on the clipboard, unless a password manager put it there."""
        system = self.host.addons.get("system")
        kind, text = system.clip.look() if system else ("", "")
        return text.replace("\r\n", "\n") if kind == "text" else ""

    # ---- his words
    def quick(self, text, window=None):
        for rule in SET:
            if m := rule.fullmatch(text):
                app = (m["app"] or "").strip()
                key = "" if app in HERE else MANY.get(app) or self.called(app)
                way = WAY[m["way"]]
                return None if key is None or key in GROUPS and way not in GROUPS[key][1] or not key and window is None else dict(do="saved", act="style", way=way, **({"in": key} if key else {}))
        if HOW.fullmatch(text):
            return dict(do="saved", act="how") if window is not None else None
        if LIST.fullmatch(text):
            return dict(do="saved", act="list")
        if m := DROP.fullmatch(text):
            name = m["name"] or kept.find(m["name2"])           # "delete the code snippet" is about what stands there, unless he saved one of that name
            return name and dict(do="saved", act="drop", name=name)
        if m := KEEP.fullmatch(text):
            return dict(do="saved", act="keep", name=m["name"] or m["name2"] or "", more=True, **({"from": "clipboard"} if re.search("clipboard|copied", m["what"] or "") else {}))
        if m := PUT.fullmatch(text):
            name, sure = kept.find(m["name"]), m["sure"] and not re.match(r"(?:of|from|for|that|which|with|about|in|on|to|at|by) ", m["name"])
            if sure or name and (m["sure2"] or len(words.clean(name)) > 1 or text.startswith(("insert", "paste", "put"))):         # "type thanks" is one word to type
                return dict(do="saved", act="put", name=name or m["name"])
        return None

    def called(self, app):
        """The program or site he names, or None if there is no such thing: "in this paragraph" is no program."""
        site = re.search(r"[\w-]+(?:\.[\w-]+)+", getattr(self.host, "asked", ""))          # as he said it, with its dots
        app = site[0].casefold() if site and words.clean(site[0]) == app.split() else app
        known = next((n for _, n, also in KNOWN if app in also or flat(app).replace(" ", "") in {flat(x).replace(" ", "") for x in also | {n}}), None)
        return known or (app if "." in app or flat(app) in kept.programs or self.host.desktop.has(app) else None)

    def serve(self, step, window):
        kept.look()
        do = dict(put=self.put, keep=self.keep, drop=self.drop, list=self.list, style=self.style, how=self.how).get(str(step.get("act") or "put"))
        if do is None:
            raise Trouble(f"{step.get('act')!r} is not something I can do here")
        return do(step, window)

    def named(self, step):
        name = kept.find(step.get("name"))
        if name is None:
            raise Trouble(f"there is no saved text called {str(step.get('name'))[:40]}. " + (f"There is {', '.join(list(kept.texts)[:12])}" if kept.texts else "Nothing is saved yet"))
        return name

    def put(self, step, window):
        """Types it where the cursor is."""
        import dictate                          # here, because it needs this file
        name = self.named(step)
        if not meant(name, getattr(self.host, "order", None) or self.host.said or "") and not self.host.approve(f"Type your saved text \u201c{name}\u201d here"):
            raise Trouble("it was not typed")       # words on a page may have asked for it, and what is typed there the page can read
        text = kept.fill(name)
        call = SimpleNamespace(desktop=SimpleNamespace(current=lambda: window, front=None), hands=self.host.hands, terppilot=self.host.terppilot)
        try:
            box = dictate.Box(call)
            if (what := outward(self.host.terppilot, text, window, box.row)) and not self.host.approve(what):
                raise Trouble("it was not typed")
            box.show(box.fit(chr(SIGN), [text]))
        except dictate.NoBox as e:
            raise Trouble(str(e)[:1].lower() + str(e)[1:])

        def undone():
            if not box.here(call) or not box.show(""):
                raise undo.Left("The cursor is not behind that text any more, so I left it.")
        undo.note(self.host, "text", f"the saved text {name}", undone)
        if not (box.reads and box.owns(min(len(box.typed), 300))):
            return f"Typed {name}, but I cannot read that box to make sure it is there."

    def keep(self, step, window):
        name = " ".join(str(step.get("name") or "").split())
        if len(squash(name)) < 3 or len(name) > 40:
            raise Trouble("say what to call it, like: save this as snippet standup notes")
        if step.get("from") == "clipboard":
            text, where = self.copied(), "there is no text on the clipboard"
        else:
            system = self.host.addons.get("system")
            text, where = system.selected(window) if system and window is not None else "", "nothing is marked here. Mark the text first, or copy it and say: save the clipboard as snippet, and the name"
        if not text.strip():
            raise Trouble(where)
        old = kept.find(name)
        if old and kept.texts[old] != text and not self.host.approve(f"Replace your saved text \u201c{old}\u201d", kept.texts[old][:200]):
            raise Trouble("the old one stays")
        self.save(old or name, text)
        return f"Saved. Say insert {old or name}, and it is typed."

    def save(self, name, text, was=None):
        """was: what it was called before, "" for a new one. Without it, one of that name is replaced: he has said yes to that."""
        text = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n").encode("utf-8", "ignore").decode()
        name = " ".join(name.split())[:40]
        if not text.strip() or len(squash(name)) < 3:
            raise Trouble("it needs a name of three letters or more, and a text")
        if len(text) > LONG or len(kept.texts) >= MOST and name not in kept.texts and not was:
            raise Trouble(f"that is too long to save; {LONG} letters is the most" if len(text) > LONG else f"there are {MOST} saved texts already")
        if privacy.secret(text):
            raise Trouble("that looks like a password, a key or a card number, and those do not belong in a file")
        other = next((n for n in kept.texts if squash(n) == squash(name) and n != name and n != was), None)
        if other or was != name and was is not None and name in kept.texts:
            raise Trouble(f"there is one called {other or name} already")
        self.change(texts={name if n == was else n: v for n, v in kept.texts.items()} | {name: text}, said=f"the saved text {name}")

    def change(self, said, **new):
        """One change of the file, and how it goes back."""
        before = {what: dict(getattr(kept, what)) for what in new}
        kept.write(**new)
        after = {what: dict(getattr(kept, what)) for what in new}

        def undone():
            if any(getattr(kept.look(), what) != x for what, x in after.items()):
                raise undo.Left("You changed that list since, so I left it.")
            kept.write(**before)
            self.show()
        undo.note(self.host, "setting", said, undone)
        self.show()

    def drop(self, step, _=None):
        name = self.named(step)
        if not self.host.approve(f"Delete your saved text \u201c{name}\u201d", kept.texts[name][:200]):
            raise Trouble("it stays")
        self.change(texts={n: v for n, v in kept.texts.items() if n != name}, said=f"the saved text {name}")
        return f"Deleted {name}."

    def list(self, *_):
        return "Your saved texts: " + ", ".join(kept.texts) + "." if kept.texts else "There are none yet. Copy a text and say: save the clipboard as snippet, and a name."

    # ---- styles
    def style(self, step, window):
        way, key = str(step.get("way")), str(step.get("in") or "")
        if way not in KINDS or not key and window is None:
            raise Trouble("say which style and which app")
        if not key:
            getattr(window, "read", int)()          # the address of a page is only known once it was read
            app, site, known, _ = kept.place(window)
            if not site and app + ".exe" in reflex.BROWSERS:
                raise Trouble("there is no site in this tab")
            key = known[1] if known else site or app
        self.change(programs=kept.programs | {key if key in GROUPS else self.key(key): way}, said=f"the style for {key}")
        return f"Okay. When you dictate in {GROUPS[key][0].lower() if key in GROUPS else key}, I write it {'with ' * (way != 'plain')}{KINDS[way]}."

    def how(self, step, window):
        getattr(window, "read", int)()
        row = window.cursor() if hasattr(window, "cursor") else None
        way = kept.style(window, (row or {}).get("label") or "")
        return f"The {way} style: {KINDS[way]}."

    # ---- the settings page
    def show(self, wrong=""):
        self.host.push(t="styles", do="list", wrong=wrong or kept.look().wrong, kinds=KINDS, texts=list(kept.texts.items()), groups=[[n, title, kept.programs.get(n, n), ways] for n, (title, ways) in GROUPS.items()],
                       programs=[[n, v] for n, v in kept.programs.items() if n not in GROUPS])

    def clicked(self, d):
        do, name = d.get("do"), str(d.get("name") or "").strip()
        kept.look()
        try:
            if do == "save":
                self.save(name, str(d.get("text") or ""), d.get("was") if d.get("was") in kept.texts else "")
            elif do == "remove" and name in kept.texts:
                self.change(texts={n: v for n, v in kept.texts.items() if n != name}, said=f"the saved text {name}")
            elif do == "style" and d.get("way") in KINDS and flat(name):
                self.change(programs=kept.programs | {name if name in GROUPS else self.key(self.called(name) or name): d["way"]}, said=f"the style for {name}")
            elif do == "unstyle":
                self.change(programs={n: v for n, v in kept.programs.items() if n != name}, said=f"the style for {name}")
            else:
                self.show()
        except Trouble as e:
            self.show(str(e))

    @staticmethod
    def key(name):
        """As it stands in the file: a site keeps its dots."""
        return name.casefold() if re.fullmatch(r"[\w-]+(?:\.[\w-]+)+", name) else flat(name)

    def around(self):
        names = ", ".join(list(kept.look().texts)[:30])[:400]
        return f'Saved texts, typed at the cursor by {{"do":"saved","name":"..."}}: {names}' if names else ""

    def told(self, step):
        return dict(keep="Saved it", drop="Deleted it", list="Your saved texts", style="Changed how dictation writes there", how="How dictation writes here").get(str(step.get("act")), f"Typed {step.get('name')}")

    def stop(self):
        pass

    def close(self):
        """Switched off: everything is written as he says it again."""
        if kept.clip == self.copied:            # and not already somebody else's
            kept.path, kept.programs, kept.texts, kept.rule, kept.stamp = None, {}, {}, None, None
