"""Add-ons that somebody else wrote. kit/GUIDE.md says how to make one; kit/kit.py makes and checks them.

One runs only when its name stands in data/setup.toml, and it says in its addon.toml what it needs. That is checked in two places: its code is
read before it is loaded, and what it gets to work with has only the things it asked for. This keeps an honest add-on honest and makes a careless
one fail early. It is no cage: Python code that wants to get out can get out. So read an add-on, or let somebody you trust read it, before you use it.

The files are written down as they are when he switches it on. One that has changed since is not loaded, and does nothing any more, until he
switches it on again. That is no lock either: a program that can change the add-on can change the list as well.
"""
import ast
import hashlib
import importlib.machinery
import importlib.util
import inspect
import json
import re
import sys
import threading
import time
import tomllib
import traceback
from pathlib import Path

import pc

HERE = Path(__file__).resolve().parent
PLACES = (HERE.parent / "addons", HERE.parent / "data" / "addons")       # shipped ones, and his own
# What an add-on can ask for, in the words he reads, and what it gets for it.
MAY = dict(
    windows=("读前面窗口并在里面干活", {"desktop", "screens", "step"}),
    words=("知道你说了什么", {"said", "talk"}),
    speak=("出声说话", {"say", "know", "live", "waiting"}),
    show=("在胶囊条和屏幕上显示", {"push", "shell", "draw"}),
    brain=("问你的 AI 模型，算套餐用量", {"brain"}),
    files=("读写文件", set()),
    programs=("启动程序并直接用 Windows", set()),
    network=("上网", set()),
    private=("它找到的东西不进 TerpPilot 日志", set()))
ALWAYS = {"approve", "log", "data", "here", "name"}
PLAIN = set("""__future__ abc array base64 bisect calendar collections colorsys contextlib copy dataclasses datetime decimal difflib enum fractions functools hashlib heapq html
    itertools json locale logging math numbers operator queue random re secrets statistics string struct textwrap threading time tomllib traceback typing unicodedata uuid zoneinfo numpy""".split())
WANTS = {**dict.fromkeys("csv fnmatch glob gzip io os pathlib shutil sqlite3 tarfile tempfile zipfile PIL".split(), "files"),
         **dict.fromkeys("comtypes ctypes multiprocessing psutil subprocess win32api win32com win32con win32gui winreg winsound".split(), "programs"),
         **dict.fromkeys("aiohttp asyncio email ftplib http httpx imaplib mcp requests smtplib socket ssl urllib webbrowser websockets".split(), "network")}
ACTS = {"add", "put", "pour", "chars", "choose", "seek", "loud", "travel", "leave_full", "close_tab", "hands", "opener", "doc", "eyes"}      # and these, or they lead to what does
HANDS = {"click", "tap", "set", "write", "chord", "key", "type", "press", "drag", "visit"}      # on a window these act without asking anybody
SECRET = {"eval", "exec", "compile", "__import__", "globals", "vars", "breakpoint", "input"}
PARTS = dict(serve=2, quick=2, told=1, around=0, busy=0, there=0, stop=0, close=0)         # what the app calls on an Addon, and with how many things
SLIPS = (AttributeError, LookupError, NameError, TypeError, ArithmeticError, AssertionError, UnicodeError)        # a mistake in the code, never a sentence for the user


class Bad(RuntimeError):
    """Why an add-on is not loaded, in plain words."""


# ---- as it was when he switched it on -------------------------------------------
READ = {}                                       # the Python files that may be loaded: {path: what is in them}
ASKING = threading.local()                      # who: the add-on whose step this thread is doing


def prints(folder):
    """What is in each of its files, as {name: a number that only this content has}."""
    out = {}
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder)
        if not {"__pycache__", ".git"} & set(name.parts) and path.is_file():       # neither is ever loaded
            try:
                with open(path, "rb") as f:
                    out[name.as_posix()] = hashlib.file_digest(f, "sha256").hexdigest()
            except OSError as e:
                raise Bad(f"{folder.name}: {name.as_posix()} cannot be read: {e.strerror}")
    return out


def switched(data):
    """The files of every add-on as they were when he switched it on."""
    try:
        kept = json.loads((data / "addons-read.json").read_text("utf-8"))
        return kept if isinstance(kept, dict) else None
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None                             # nobody knows any more


def switch(data, name, now):
    was = switched(data)                        # "*": the list was damaged, so about all the others nobody knows any more
    pc.keep(data / "addons-read.json", json.dumps({**({"*": {}} if was is None else was), name: now}, indent=1))


def changed(data, name, now):
    """Why it may not run although it is switched on, or nothing."""
    kept = switched(data)
    was = kept.get(name, kept.get("*")) if kept is not None else {}
    if was is None or was == now:
        return ""
    files = [f for f in sorted({*now, *was}) if now.get(f) != was.get(f)] if was else []
    more = f" and {len(files) - 1} more" if len(files) > 1 else ""
    return f"{files[0][-60:]}{more} changed since you switched it on" if files else "nobody knows whether it changed since you switched it on"


class Source(importlib.machinery.SourceFileLoader):
    """Loads a file as it was read, also when that is much later. Never a compiled copy beside it: nobody read that one."""

    def get_code(self, name):
        data = self.get_data(self.path)
        if READ.get(self.path) != hashlib.sha256(data).hexdigest():
            raise Bad(f"{Path(self.path).name} changed after it was read")
        return self.source_to_code(data, self.path)


def place(e, folder):
    """Where in the add-on it went wrong, and how: "addon.py line 33: KeyError: 'n'"."""
    at = next((f for f in reversed(traceback.extract_tb(e.__traceback__)) if Path(f.filename).is_relative_to(folder)), None)
    return (f"{Path(at.filename).name} line {at.lineno}: " if at else "") + f"{type(e).__name__}: {str(e)[:120]}"


def heard():
    """What the bar and the settings listen to. An add-on with such a name could put up a question that nobody asked, or take one away."""
    return {"shell"}.union(*(re.findall(r"\bcase ?'(\w+)'", p.read_text("utf-8")) for p in (HERE / "ui").glob("*.html")))


def manifest(folder):
    """What the add-on says about itself."""
    try:
        m = tomllib.loads((folder / "addon.toml").read_text("utf-8-sig"))
    except OSError:
        raise Bad(f"{folder.name} has no addon.toml")
    except ValueError as e:
        raise Bad(f"{folder.name}: addon.toml cannot be read: {str(e)[:100]}")
    for field in ("name", "about", "author", "version"):
        if not isinstance(m.get(field), str) or not m[field].strip():
            raise Bad(f"{folder.name}: addon.toml does not say its {field}")
    if m["name"] != folder.name or not re.fullmatch(r"[a-z][a-z0-9_]{1,23}", m["name"]):
        raise Bad(f"{folder.name}: addon.toml says name = \"{m['name']}\". It has to be the folder's name, in small letters")
    unknown = [x for x in m.get("may", []) if x not in MAY] if isinstance(m.get("may"), list) else None
    if unknown is None:
        raise Bad(f"{folder.name}: addon.toml has no list called may. Without needs it is may = []")
    if unknown:
        raise Bad(f"{folder.name}: it asks for {', '.join(map(str, unknown))}. There are {', '.join(MAY)}")
    if "show" in m["may"] and m["name"] in heard():
        raise Bad(f"{folder.name}: the bar has messages of that name. Take another name")
    return m


def needs(folder):
    """What its code really uses: {permission: where}, and what no add-on may do at all."""
    used, never, own = {}, [], {p.stem for p in folder.glob("*.py")} | {p.name for p in folder.iterdir() if p.is_dir()}
    for path in sorted(folder.glob("**/*")):
        if path.suffix.casefold() in (".pyc", ".pyd", ".pyw") and not (path.parent.name == "__pycache__" and ".cpython-" in path.name):
            never.append(f"{path.name} is Python that is not read here. Only .py files can be used")
        if path.suffix.casefold() != ".py" or not path.is_file():
            continue
        if path.parent == folder and path.name == "test.py":        # by its letters: to Windows Test.py is the same file, to import it is not
            continue                            # runs only when somebody checks the add-on. So no other file may import it
        try:
            tree = ast.parse(path.read_text("utf-8-sig"))
        except (SyntaxError, ValueError) as e:
            raise Bad(f"{folder.name}: {path.name} is not valid Python: {str(e)[:100]}")
        for n in ast.walk(tree):
            at = f"{path.name}:{getattr(n, 'lineno', 0)}"
            if isinstance(n, ast.ImportFrom) and n.level:                   # a file of its own
                if n.level > 1 or "test" in [(n.module or "").split(".")[0], *(a.name for a in n.names if not n.module)]:
                    never.append(f"{at} imports {'test.py, which nobody checks' if n.level == 1 else 'from outside its own folder'}")
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                for full in [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""]:
                    top = full.split(".")[0]
                    if top in WANTS:
                        used.setdefault(WANTS[top], f"{at} imports {top}")
                    elif top not in PLAIN:
                        never.append(f"{at} imports {top}" + (f". For a file of its own, write: from .{top} import ..." if top in own else ", which add-ons cannot use"))
            elif isinstance(n, ast.Name) and n.id in SECRET:
                never.append(f"{at} uses {n.id}")
            elif isinstance(n, ast.Name) and n.id == "open":
                used.setdefault("files", f"{at} opens a file")
            elif isinstance(n, ast.Attribute) and n.attr in ("parent", "parents"):
                used.setdefault("files", f"{at} uses .{n.attr}, which leads out of its own folder")
            elif isinstance(n, ast.Attribute) and n.attr.startswith("__") and n.attr not in ("__name__", "__init__", "__doc__"):
                never.append(f"{at} uses {n.attr}")
            elif isinstance(n, ast.Attribute) and n.attr in ("hands", "terppilot", "_host", "approved"):
                never.append(f"{at} uses .{n.attr}, which goes around the user's yes")
            elif isinstance(n, ast.Attribute) and (isinstance(n.value, ast.Name) and n.value.id == "host" or isinstance(n.value, ast.Attribute) and n.value.attr == "host"):
                want = next((k for k, (_, gets) in MAY.items() if n.attr in gets), None)
                if want:
                    used.setdefault(want, f"{at} uses host.{n.attr}")
                elif n.attr not in ALWAYS:
                    never.append(f"{at} uses host.{n.attr}, which add-ons do not get")
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id == "window":
                if n.func.attr in HANDS:
                    never.append(f"{at} calls window.{n.func.attr}. Use host.step, so the user is asked where he has to be")
                used.setdefault("windows", f"{at} uses the window")
            elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "window":
                used.setdefault("windows", f"{at} uses the window")
    return used, never


class Glass:
    """A window, or the desktop with its windows, to look at. What presses or types in it is not there, whatever name the add-on gives it."""

    def __init__(self, real):
        object.__setattr__(self, "_host", real)

    def __getattr__(self, what):
        if what in HANDS or what in ACTS or what.startswith("_"):
            raise AttributeError(f"{what} would go around the user's yes. Use host.step")
        got = getattr(self._host, what)
        return (lambda *a, **k: glass(got(*a, **k))) if callable(got) else glass(got)

    def __setattr__(self, what, value):
        raise Bad(f"an add-on tried to change {what} of a window")


def glass(x):
    if isinstance(x, dict):                 # a row, or all of them: a copy, and without the handle that could press it
        return {k: glass(v) for k, v in x.items() if k != "el"}
    if isinstance(x, list):
        return [glass(v) for v in x]
    return Glass(x) if hasattr(x, "rows") and hasattr(x, "at") and not isinstance(x, Glass) else x


def does(step, window):
    """What a step really does, in TerpPilot's words."""
    row = window.rows.get(step.get("id")) or {}
    on, put, press = row.get("label") or step.get("target") or "", step.get("value") or step.get("text") or "", step.get("do") in ("click", "point", "key")
    what = step.get("keys") or on if press else put
    return f'{"Press" if press else "Type" if put else str(step.get("do")).capitalize()} "{what or on or "something without a name"}"' + (f' in "{on}"' if put and on else "")


class Pen:
    """The drawing, without the way back to everything else."""

    def __init__(self, real):
        object.__setattr__(self, "_host", real)

    def __getattr__(self, what):
        got = None if what.startswith("_") else getattr(self._host, what)
        if not callable(got):
            raise AttributeError(f"host.draw has no {what} for add-ons")
        return got

    def __setattr__(self, what, value):
        raise Bad(f"an add-on tried to change {what} of the drawing")


class Lent:
    """The host as an add-on sees it: only what it asked for."""

    def __init__(self, host, m, folder):
        own = lambda k, v: object.__setattr__(self, k, v)
        own("_host", host)
        own("_may", ALWAYS.union(*(MAY[p][1] for p in m["may"])))
        own("name", m["name"])
        own("here", str(folder))                # where its own files are. A text and no Path: reading them still needs "files"

    def __getattr__(self, what):
        if what not in self._may:
            raise Bad(f"{self.name} did not ask for {what}")
        got = getattr(self._host, what)
        return Glass(got) if what == "desktop" else Pen(got) if what == "draw" and got else got

    def __setattr__(self, what, value):
        raise Bad(f"{self.name} tried to change {what}")

    @property
    def data(self):
        """A folder of its own. It never gets the one with the user's notes and logs."""
        folder = self._host.data / "addons-data" / self.name
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def approve(self, what, item=""):
        """Its own words, so they stay one line, and its name stands in front of them."""
        what = " ".join(str(what).split())
        what = what if len(what) <= 200 else f"{what[:200]} ... and {len(what) - 200} more characters"
        return self._host.approve(what, item, f"The add-on {self.name}")

    def push(self, **what):
        if "push" not in self._may:
            raise Bad(f"{self.name} did not ask for show")
        if what.get("t") != self.name:
            raise Bad(f'{self.name}: host.push is for its own messages, so it needs t="{self.name}"')
        self._host.push(**what)

    def say(self, text, exact=False):
        self.aloud(self._host.say, text, exact)

    def know(self, text):
        self.aloud(self._host.know, text)

    def aloud(self, tell, *what):
        """Not while a question waits for his yes, for which it could pass. Then it is said afterwards, and nobody waits for it."""
        if "say" not in self._may:
            raise Bad(f"{self.name} did not ask for speak")
        asking = getattr(getattr(self._host, "s", None), "asking", None) or threading.Lock()

        def after():
            with asking:
                tell(*what)
        if not asking.acquire(blocking=False):
            return threading.Thread(target=after, daemon=True).start()
        try:
            tell(*what)
        finally:
            asking.release()

    def log(self, kind, **data):
        self._host.log("addon", name=self.name, what=str(kind)[:40], **{k: str(v)[:200] for k, v in data.items() if k not in ("name", "what", "kind")})

    def step(self, step, window):
        """Do one of the planner's own steps ("click", "set", "type", "key"...) in the window. The user is asked wherever he would be asked otherwise."""
        if "step" not in self._may:
            raise Bad(f"{self.name} did not ask for windows")
        window = object.__getattribute__(window, "_host") if isinstance(window, Glass) else window
        if step.get("careful"):                 # it wants him asked. What about, he is told by us
            step = dict(step, careful=does(step, window))
        was, ASKING.who = getattr(ASKING, "who", ""), f"The add-on {self.name}"
        try:
            self._host.terppilot.act(step, window)
        finally:
            ASKING.who = was


class Extra:
    """One of them, as the host uses it. It cannot be slow, loud or in the way."""
    OPEN = ()

    def __init__(self, host, folder):
        self.about = manifest(folder)
        self.name, self.host, self.late = self.about["name"], host, 0
        self.prints = prints(folder)
        why = changed(host.data, self.name, self.prints)
        if why:
            raise Bad(f"{why}. It stays off until you switch it on again in the settings")
        used, never = needs(folder)
        missing = [f"{p} ({where})" for p, where in used.items() if p not in self.about["may"]]
        if never:
            raise Bad(f"{self.name}: {never[0]}")
        if missing:
            raise Bad(f"{self.name} uses more than its addon.toml says: {missing[0]}")
        READ.update({str(folder / f): p for f, p in self.prints.items()})
        for d in (folder, *(p for p in folder.rglob("*") if p.is_dir())):       # so that its other files are loaded that way too
            sys.path_importer_cache[str(d)] = importlib.machinery.FileFinder(str(d), (Source, [".py"]))
        spec = importlib.util.spec_from_file_location(f"addon_{self.name}", folder / "addon.py", loader=Source(f"addon_{self.name}", str(folder / "addon.py")), submodule_search_locations=[str(folder)])
        if spec is None or not (folder / "addon.py").is_file():
            raise Bad(f"{self.name} has no addon.py")
        module = importlib.util.module_from_spec(spec)
        for old in [n for n in sys.modules if n.split(".")[0] == spec.name]:
            del sys.modules[old]
        sys.modules[spec.name] = module         # so that "from .helper import ..." finds the files beside it
        self.folder = folder
        try:
            spec.loader.exec_module(module)
            if not hasattr(module, "Addon"):
                raise Bad(f"{self.name}: addon.py has no class Addon")
            self.real = module.Addon(Lent(host, self.about, folder))
        except Bad:
            raise
        except (Exception, SystemExit) as e:
            raise Bad(f"{self.name} does not start. {place(e, folder)}")
        try:
            self.fits()
        except Bad:
            hasattr(self.real, "close") and self.real.close()       # what it started already ends with it
            raise

    def fits(self):
        """Is there everything the app calls, in the shape it is called?"""
        lacks = [x for x in ("DO", "PROMPT", "serve") if not hasattr(self.real, x)]
        if lacks:
            raise Bad(f"{self.name}: class Addon has no {lacks[0]}")
        for what, n in PARTS.items():
            if hasattr(self.real, what):
                try:
                    inspect.signature(getattr(self.real, what)).bind(*[None] * n)
                except TypeError:
                    raise Bad(f"{self.name}: {what} has to be def {what}({', '.join(('self', *dict(serve=('step', 'window'), quick=('text', 'window'), told=('step',)).get(what, ())))})")
        if not isinstance(self.real.DO, (set, list, tuple)) or not self.real.DO or not all(isinstance(d, str) and re.fullmatch(r"[a-z][a-z0-9_]{1,23}", d) for d in self.real.DO):
            raise Bad(f'{self.name}: DO has to name its steps, in small letters: DO = {{"{self.name}"}}')
        if not isinstance(self.real.PROMPT, str):
            raise Bad(f"{self.name}: PROMPT has to be a text")
        self.DO, self.PROMPT, self.WHOLE = set(self.real.DO), inspect.cleandoc(self.real.PROMPT), bool(getattr(self.real, "WHOLE", False))
        if len(self.PROMPT.split()) > 250:
            raise Bad(f"{self.name}: PROMPT has {len(self.PROMPT.split())} words, 250 is the most")

    def serve(self, step, window):
        if prints(self.folder) != self.prints:          # also a program or script beside it that it is about to start
            raise RuntimeError(f"The add-on {self.name} changed while it was on, so it did nothing. Switch it on again in the settings")
        if "private" in self.about["may"]:
            self.host.private()
        try:
            return self.real.serve(dict(step), glass(window) if "windows" in self.about["may"] else None)
        except SLIPS as e:                      # "'n'" out loud helps nobody
            raise RuntimeError(f"The add-on {self.name} has a mistake in it. {place(e, self.folder)}") from e

    def quick(self, text, window):
        """It is asked while he is still talking, so one that takes too long is not asked again."""
        if self.late > 3 or not hasattr(self.real, "quick"):
            return None
        start = time.perf_counter()
        try:
            step = self.real.quick(text, glass(window) if "windows" in self.about["may"] else None)
        except Exception as e:
            self.late += 1                      # neither is one that breaks
            raise RuntimeError(place(e, self.folder)) from e
        self.late += time.perf_counter() - start > .005
        return step if isinstance(step, dict) and step.get("do") in self.DO else None

    def around(self):
        return str(self.real.around() or "")[:300] if hasattr(self.real, "around") else ""

    def told(self, step):
        try:
            return str(self.real.told(step))[:120]
        except Exception:                       # what it did is done; only the line about it is missing
            return self.name

    def busy(self):
        return self.is_it("busy")

    def there(self):
        return self.is_it("there")

    def is_it(self, what):
        try:
            return bool(hasattr(self.real, what) and getattr(self.real, what)())
        except Exception:                       # one that cannot say is not: nothing waits for it
            return False

    def stop(self):
        hasattr(self.real, "stop") and self.real.stop()

    def close(self):
        hasattr(self.real, "close") and self.real.close()


def find(name):
    """Where it is. His own folder comes last, so nothing there can take a shipped one's place."""
    folder = next((p / name for p in PLACES if (p / name / "addon.toml").is_file()), None)
    if folder is None:
        raise Bad(f"there is no add-on called {name} in addons or data/addons")
    return folder


def those(host, what):
    """The add-ons that say so of themselves. "busy": at work without a job on the PC. "there": somebody he talks to is still there."""
    return [a for a in list(getattr(host, "addons", {}).values()) if isinstance(a, Extra) and getattr(a, what)()]


def load(host, name, taken, parts=()):
    """Build one. taken: the step names that exist already. parts: the add-ons that do."""
    if name in parts:
        raise Bad(f"there is a part called {name} already")
    x = Extra(host, find(name))
    twice = x.DO & set(taken)
    if twice:
        x.close()
        raise Bad(f"{name} wants the step {sorted(twice)[0]}, which exists already")
    return x
