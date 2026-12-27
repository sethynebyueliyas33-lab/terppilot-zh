"""What he is told when something did not go as it should. The steps write their troubles for the brain ("the user said no, so ...", "there is no control with id 5. Use set");
here they become one short sentence for him: what happened, in his words, and what comes next. Only words: nothing is decided here.
What is put together from parts is translated part by part, see languages.toml."""
import json
import re

import tongue

# It may have gone through all the same, so he is not told that it did not
LATE = re.compile(r"(?i)\btime(?:d[ -]?)?[ -]?out\b|\bthe window did not react\b")
NO = re.compile(r"(?s)(?:the user|he|you) (?:said no|did not say yes|wants? to keep (?:it|them))\b(?:, so (.+))?")
# Orders to the brain. They stand behind the trouble itself, so all of it goes from there on. What he has to do himself ("tick Enable, then ask again") stays.
ORDERS = re.compile(r"""(?isx)(?:[;.,]\s | ,?\s and\s | ,?\s so\s | ^) (?:(?:so|or|then|else)\s)? (?:
    put\sback\swhat\b | use\s(?:set|click|type|find|point|close|its|one|words|the\s(?:number|controls|name)|a\s(?:number|name))\b | give\s(?:its|it|that|the|a|more|words)\b | look\s(?:first|again|before|for)\b | go\sthere\b | search\swith\b
    | (?:ask|tell)\shim\b | try\sanother\sway\b | end\s(?:the\ssame|with)\b | click\s(?:the|it|where|into)\b | say\swith\b | if\s(?:that\smeans|it\sfails|he\ssays)\b | schedule\sit\b | some\sprograms\stake\b).*""")
# How the troubles of the steps read, and what he is told instead. The first that fits counts.
KNOWN = [(re.compile(r"(?is)" + rule), said) for rule, said in {
    LATE.pattern[4:]: "the program did not answer in time",
    r".*(?:unable to invoke any of the subscribers|\(-214\d{7},).*": "the page changed while I was doing that",
    r"approval was dropped": "the window changed while I was asking you",
    r"^ask him (which .+)": r"I do not know \1",
    r"proof that he is human": "a password, or the proof that you are human, is yours to give",
    r"was pressed already and nobody knows": "I pressed it once already and cannot see what came of it, so I did not press it again",
    r"no control with id|control is gone|ids are not there any more|control now says|has changed (?:there )?since": "it is not there any more",
    r"^(.+?) is disabled$": r"\1 cannot be pressed right now",
    r"permission denied|access is denied": "Windows did not let me",
    r"in a game nothing is ever pressed": "that is a game, and I never press or type in one",
    r"cursor is in no box": "the cursor is in no box",
    r"nothing in the picture changed": "nothing changed there",
    r"no window in front": "no window is open in front",
    r"^do not open a drop-down|^in a terminal, write|^you have no picture of|^it has no words, so|lies there and can be read": "I did not get that step right",
    r"\b(?:pid|hwnd|uia|(?<!\.)json|hresult|errno|traceback|element_token|com ?error)\b|background delivery|0x[0-9a-f]{4}|\bids?\b \d|[{}]|\w+(?:Error|Exception)\b": "the program did not take it"}.items()]
YOURS = [(re.compile(rule), said) for rule, said in {
    r"\bwhile (?:the user|he) was asked\b": "while I was asking you", r"\b(?:the user's|his)\b": "your", r"\b(?:the user|he)('s| is)\b": "you are", r"\b(?:the user|he) was\b": "you were", r"\b(?:the user|he) has\b": "you have",
    r"\b(?:the user|he) does\b": "you do", r"\b(?:the user|he) (say|want|need|show|name|see|mean|ask|like|keep|know|use|open)s\b": r"you \1",
    r"\b(?:the user|he|him)\b": "you", r"\bhimself\b": "yourself"}.items()]
QUOTED = re.compile(r"\"[^\"]*\"|(?<!\w)'[^']*'(?!\w)")


def short(text, most=160):
    """Cut between two words, never in the middle of one."""
    text = " ".join(str(text).split())
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0].rstrip(",;:") + " ..."


def yours(text):
    """The same about him, said to him."""
    for rule, said in YOURS:
        text = rule.sub(said, text)
    return text


def why(e):
    """The reason alone, without a full stop, to stand behind a colon."""
    names = []                                  # what stands in quotes is from the screen: no order, and not about him
    text = QUOTED.sub(lambda m: names.append(m[0]) or f"\0{len(names) - 1}\0", " ".join(str(e).split()).replace("\0", ""))       # a NUL in the trouble itself would be taken for a place held for a name
    text = next((hit.expand(said) for rule, said in KNOWN if (hit := rule.search(text))), None) or yours(ORDERS.sub(lambda m: m[0] if not m.start() and m[0][0].isupper() else "", text, count=1).rstrip(" ."))       # "Click into the box first": that one is for him
    return tongue.say(short(re.sub("\0(\\d+)\0", lambda m: names[int(m[1])], text)) or "the program did not take it")


def late(e):
    """Did it take too long, so that nobody knows? A button called "Timeout" is not meant."""
    return bool(LATE.search(QUOTED.sub("", str(e))))


def twice(e):
    """Was a step held back only because it had been done already? Then the first time is what counts."""
    return "was pressed already and nobody knows" in str(e)


def refused(e):
    """Was it he who did not want it?"""
    return bool(NO.match(" ".join(str(e).split())))


def failed(e):
    """All of it, for a short command that no brain looks at."""
    no = NO.match(" ".join(str(e).split()))
    if late(e):
        return UNKNOWN
    return f"Okay, {why(no[1] or 'I left it as it was')}." if no else f"That did not work: {why(e)}."


UNKNOWN = "The program did not answer in time, so I cannot tell whether that went through. If you do not see it done, ask me once more."


def declined(what, before=0, filled=(), other=0):
    """He said no to one step. before: how many had changed something already, because then "nothing was changed" is not true.
    filled: what was put into which field by then, so he knows; None instead of a password. other: whether anything else was done."""
    short = lambda text: json.dumps(" ".join(str(text).split())[:60], ensure_ascii=False)
    said = [name or "a password" if text is None else f"{name}: {short(text)}" if name else short(text) for name, text in filled if text != ""][:5]
    if before and said:
        return f"I did not do it: {str(what).split(': ')[0]}. " + ("What I had done before that stays, and so does" if other else "Nothing was sent, but it still has") + f" what I filled in: {', '.join(said)}."
    return f"I did not do it: {str(what).split(': ')[0]}. " + ("What I had done before that stays." if before else "Nothing was sent or changed.")


def stuck(step, name, e, ran):
    """One step did not go, and the brain found no way round it."""
    if late(e):
        return UNKNOWN
    name, do = " ".join(str(name or step.get("target") or step.get("keys") or "").split())[:60], step.get("do")
    what = "choose " + " > ".join(map(str, step["path"]))[:80] if do == "menu" and step.get("path") else f"fill in {name}" if do == "set" and name else \
        f"press {name}" if do in ("click", "point", "key") and name else "do one of the steps"
    before = f"The {ran} steps before it went through." if ran > 1 else "The step before it went through." if ran else ""
    return " ".join(tongue.say(x) for x in (f"I could not {what}: {why(e)}.", before, "Do that one yourself, or tell me another way.") if x)


def lacks(check, row=None):
    """What should be there by now and is not, said with what was looked for, so that he sees at one glance whether it matters. row: the control it is about."""
    x, q = dict(shows=check) if isinstance(check, str) else check if isinstance(check, dict) else {}, lambda t: json.dumps(short(t, 60), ensure_ascii=False)
    name = short((row or {}).get("label") or "", 60)
    if x.get("shows"):
        return f"I do not see {q(x['shows'])} anywhere"
    if x.get("gone"):
        return f"{q(x['gone'])} is still there"
    if "address" in x:
        return "it is not the page I expected"
    if name and "selected" in x:
        return f"{name} is still {'off' if x['selected'] else 'on'}"
    if name and "value" in x and row.get("value") and not row.get("is_password"):
        return f"{name} says {q(row['value'])} and not {q(x['value'])}"
    return "I cannot see that it changed anything"


def unseen(did, lack, new=()):
    """All steps ran, and nobody knows whether it worked."""
    says = " / ".join(json.dumps(short(t, 60), ensure_ascii=False) for t in new)
    return " ".join(tongue.say(x) for x in (f"I {did or 'did it'}, but {tongue.say(lack or 'I cannot see that it changed anything')}.", f"It says {says} now." if says else "", "Tell me if that is not what you wanted.") if x)


def unshown(say):
    """It ran, the brain says that it is done, and the window has no sign of it."""
    return f"{say or tongue.say('I did it.')} {tongue.say('The window does not show it, though.')}"


def broke(ran):
    """The program itself had an accident. After a step he is not told to ask for all of it again, because that would do the first half twice."""
    return f"Something broke on my side after {ran} step{'s' * (ran != 1)}, so I stopped. Tell me what is still missing." if ran else "Something broke on my side, so I stopped. If you do not see it done, ask me once more."
