"""Git for a workspace: working together on ontology files without a server of our own.

A workspace whose folder is (inside) a Git repository can be committed, pushed and pulled from the app. The app
runs the Git that is installed on the computer, so signing in to GitHub, GitLab and the like is whatever that
Git already uses (an SSH key, the system's credential store); the app never sees or keeps a password or token.

What the app adds over a Git tool is the view per term: which terms changed since the last commit, and which
terms other people changed."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from ontodesk.core import store
from ontodesk.core.display import display_term
from ontodesk.core.store import ApiError
from ontodesk.core.vocabulary import NS
from ontodesk.versions.tracking import statements_in

TIMEOUT_S = 120
TERMS_SHOWN = 60
OURS = (".ontodesk/", ".workspaces/")           # the app's own folders inside a workspace: history and other workspaces, not for the repository
_STATE = {"M": "changed", "A": "new", "D": "deleted", "R": "renamed", "C": "new", "?": "new", "U": "conflict", "T": "changed"}


# ---------------------------------------------------------------- which Git runs
# A folder inside WSL, opened by the Windows app, is the Linux system's folder: its Git, its name and email, its SSH
# keys. Windows Git refuses such a folder ("dubious ownership") and misreads line ends and file modes there. So for a
# workspace on the WSL drive the app runs the Git inside that Linux system; everywhere else, the computer's own Git.
_WSL_DRIVE = re.compile(r"^[\\/]{2}(wsl\.localhost|wsl\$)[\\/]([^\\/]+)", re.IGNORECASE)
_FORWARD = ("GIT_TERMINAL_PROMPT", "GCM_INTERACTIVE", "LC_ALL", "GIT_OPTIONAL_LOCKS", "GIT_EDITOR", "GIT_SEQUENCE_EDITOR", "GIT_SSH_COMMAND",
            "SSH_ASKPASS_REQUIRE", "ONTODESK_GIT_SECRET")      # what goes along into the Linux system (SSH_ASKPASS too, as a path)
_wsl_git: dict[str, str] = {}                     # per Linux system: "" when its Git answers, else why it does not


def _on_windows() -> bool:
    return os.name == "nt"


def wsl_of(folder) -> tuple[str, str] | None:
    """(the WSL drive of a Linux system, its name) when the folder lies in one and the app runs on Windows."""
    if not _on_windows():
        return None
    m = _WSL_DRIVE.match(str(folder))
    return ("\\\\" + m.group(1) + "\\" + m.group(2), m.group(2)) if m else None


def to_linux(text: str, drive: str) -> str:
    """A path on the WSL drive as the Linux system names it; anything else unchanged."""
    if len(text) >= len(drive) and text[:len(drive)].replace("/", "\\").lower() == drive.lower() and text[len(drive):len(drive) + 1] in ("", "\\", "/"):
        return text[len(drive):].replace("\\", "/") or "/"
    return text


def from_linux(text: str, drive: str) -> str:
    """A full Linux path as Windows reaches it; anything else unchanged."""
    return drive + text.replace("/", "\\") if text.startswith("/") else text


def _where(cwd: Path | None) -> tuple[Path, tuple[str, str] | None]:
    folder = cwd or _root()
    return folder, wsl_of(folder)


def _wsl_exe() -> str | None:
    found = shutil.which("wsl.exe") or shutil.which("wsl")
    if found:
        return found
    inbox = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "wsl.exe"
    return str(inbox) if inbox.is_file() else None


def _exe(cwd: Path | None = None) -> str | None:
    """The program that is started: Git itself, or the door into the Linux system the folder lies in."""
    try:
        linux = _where(cwd)[1]
    except ApiError:
        linux = None
    return _wsl_exe() if linux else shutil.which("git")


def _decode(raw: bytes) -> str:
    # what the door into WSL says itself comes in two-byte characters; what Git says, in UTF-8
    head = raw[:40]
    if len(head) >= 8 and len(head) % 2 == 0 and not any(head[1::2]) and all(head[0::2]):      # Git's own lists use single NULs between names, never every second byte
        return raw.decode("utf-16-le", "replace")
    return raw.decode("utf-8", "replace")


def _start(args: tuple[str, ...] | list[str], cwd: Path | None, *, data: bytes | None = None, timeout: int = TIMEOUT_S) -> subprocess.CompletedProcess:
    """Start Git for a folder and hand back what it wrote, as bytes."""
    folder, linux = _where(cwd)
    env = _env()
    if linux:
        drive, name = linux
        exe = _wsl_exe()
        if exe is None:
            raise ApiError(501, "no_git", "This folder is inside WSL, but WSL does not answer on this computer.")
        argv = [exe, "-d", name, "-e", "git", "-c", "core.quotepath=off", *[to_linux(a, drive) for a in args]]
        env["GIT_SSH_COMMAND"] = ("ssh -o StrictHostKeyChecking=accept-new -o NumberOfPasswordPrompts=1" if _secret
                                  else "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new")       # the Linux ssh, never one named for Windows
        also = [k for k in _FORWARD if k in env] + (["SSH_ASKPASS/p"] if "SSH_ASKPASS" in env else [])
        env["WSLENV"] = ":".join(x for x in [os.environ.get("WSLENV", ""), *also] if x)
    else:
        exe = shutil.which("git")
        if exe is None:
            raise ApiError(501, "no_git", "Git is not installed on this computer. Install it from https://git-scm.com and start the app again.")
        argv = [exe, "-c", "core.quotepath=off", *args]
    try:
        return subprocess.run(argv, cwd=str(folder), env=env, capture_output=True, timeout=timeout, input=data,
                              stdin=subprocess.DEVNULL if data is None else None, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as err:
        raise ApiError(504, "git", "Git did not answer in time. Check the network connection.") from err
    except OSError as err:
        raise ApiError(500, "git", f"Git could not be started: {err}") from err


def _ready(cwd: Path | None = None) -> str:
    """Why Git cannot be used for this folder; empty when it can."""
    try:
        linux = _where(cwd)[1]
    except ApiError:
        linux = None
    if not linux:
        return "" if shutil.which("git") else "Git is not installed on this computer. Install it from https://git-scm.com and start the app again."
    name = linux[1]
    if _wsl_git.get(name) != "":
        if _wsl_exe() is None:
            return "This folder is inside WSL, but WSL does not answer on this computer."
        try:
            done = _start(["--version"], cwd, timeout=30)
        except ApiError as err:
            return err.detail
        said = _decode(done.stdout + done.stderr)
        _wsl_git[name] = "" if done.returncode == 0 else (
            f"Git is not installed in the Linux system “{name}”. Install it there (for example: sudo apt install git) and open Git again." if "execvpe" in said or "not found" in said.lower()
            else f"The Linux system “{name}” did not answer: {' '.join(said.split())[:200]}")
    return _wsl_git[name]


def _root() -> Path:
    if store.WORKSPACE.root is None:
        raise ApiError(400, "no_workspace", "Git needs a workspace.")
    return Path(store.WORKSPACE.root)


def run(*args: str, cwd: Path | None = None, check: bool = True, timeout: int = TIMEOUT_S) -> tuple[int, str, str]:
    """Run git. It must never stop to ask for a password: what it cannot do with the sign-in the computer already has, it reports."""
    done = _start(args, cwd, timeout=timeout)
    out, err = _decode(done.stdout).replace("\r\n", "\n"), _decode(done.stderr).replace("\r\n", "\n")
    if check and done.returncode != 0:
        said = err or out
        raise ApiError(400, "sign_in" if _sign_in(said) else "git", _plain(said))
    return done.returncode, out, err


def _via(folder: Path) -> str:
    """Which Git works on the folder, where that is not the computer's own: the name of the Linux system."""
    linux = wsl_of(folder)
    return linux[1] if linux else ""


def _path(text: str, repo: Path) -> Path:
    """A path Git printed, as this computer reaches it."""
    linux = wsl_of(repo)
    if linux:
        text = from_linux(text, linux[0])
    return Path(text) if (Path(text).is_absolute() or text.startswith(("\\\\", "//"))) else repo / text


# The passphrase of an SSH key, when the user gave one. Held in memory until the app closes or it is forgotten:
# never written to disk, to the settings or to a log, and never sent back to the screen.
_secret: list[str] = []
_ASKPASS = """#!/bin/sh
# OntoDesk: answers ssh when it asks for the passphrase of a key. Holds no secret itself.
case "$1" in
  *assphrase*) printf '%s\\n' "$ONTODESK_GIT_SECRET" ;;
  *) exit 1 ;;
esac
"""


def set_passphrase(value: str) -> None:
    _secret[:] = [value] if value else []


def has_passphrase() -> bool:
    return bool(_secret)


def _askpass() -> str:
    """A small program ssh runs to get the passphrase. It only passes on what the app hands it for that one run."""
    path = Path(tempfile.gettempdir()) / f"ontodesk-askpass-{os.getuid() if hasattr(os, 'getuid') else 'u'}.sh"
    if not path.is_file() or path.read_text(encoding="utf-8") != _ASKPASS:
        path.write_text(_ASKPASS, encoding="utf-8", newline="\n")
        path.chmod(0o700)
    return str(path)


def _env() -> dict:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "LC_ALL": "C", "GIT_OPTIONAL_LOCKS": "0",
           "GIT_EDITOR": "true", "GIT_SEQUENCE_EDITOR": "true"}          # the app never waits in an editor: messages are taken as they are
    if _secret:
        # ssh may ask once for the passphrase, and only our helper answers; it still never waits for a person
        env.setdefault("GIT_SSH_COMMAND", "ssh -o StrictHostKeyChecking=accept-new -o NumberOfPasswordPrompts=1")
        env.update({"SSH_ASKPASS": _askpass(), "SSH_ASKPASS_REQUIRE": "force", "ONTODESK_GIT_SECRET": _secret[0]})
        env.setdefault("DISPLAY", ":0")
    else:
        env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new")
    return env


def _sign_in(text: str) -> bool:
    low = text.lower()
    return "could not read username" in low or "authentication failed" in low or "permission denied (publickey" in low or "terminal prompts disabled" in low


def _plain(text: str) -> str:
    """Git's own message, with the commonest ones said so that a person knows what to do."""
    t = text.strip()
    low = t.lower()
    if _sign_in(t):
        if _secret:
            return "Git still could not sign in. The passphrase is wrong, or this key has no access to the repository."
        where = " This copy runs in Docker, which has none of your computer's sign-ins: use the desktop app for repositories that need one." if os.path.exists("/.dockerenv") else ""
        return "Git could not sign in to the repository. If your SSH key has a passphrase, give it below. Otherwise sign in once with your usual Git tool, then try again." + where
    if ("could not resolve host" in low or "unable to access" in low or "connection timed out" in low or "connection closed by" in low
            or "connection refused" in low or "connection reset" in low or "network is unreachable" in low or "no route to host" in low):
        return "The repository's server could not be reached. Check the network connection (a VPN, if the server needs one) and the address."
    if "correct access rights" in low:
        return "The repository could not be read. Either you have no access to it, or there is no repository at that address."
    if "repository not found" in low or "does not appear to be a git repository" in low:
        return "There is no repository at that address, or you may not see it."
    if "please tell me who you are" in low or "unable to auto-detect email" in low:
        return "Git does not know your name and email yet. Give them under Your name in commits."
    if "non-fast-forward" in low or "fetch first" in low or "rejected" in low:
        return "Others have pushed changes you do not have yet. Pull first, then push."
    if "you have unstaged changes" in low or "your index contains uncommitted changes" in low:
        return "Commit your changes first, then try again."
    if "would be overwritten" in low:
        return "You have changes that are not committed yet in files the pull would change. Commit them first, then pull."
    lines = [line for line in t.splitlines() if line.strip() and not line.startswith("hint:")]
    return (" ".join(line.strip() for line in lines[-3:]) if lines else "Git reported an error.")[:400]


def _safe_url(url: str) -> str:
    return re.sub(r"(https?://)[^/@]+@", r"\1", url.strip())      # never show a token that is part of the address


_refused: list[str] = []                           # why Git would not read the workspace folder, when it said so
# Starting Git is slow on Windows (and slower through WSL), so what cannot change while the app runs is asked once:
# where the repository of a workspace is, where its own folder is, and whether the app's folders are kept out of it.
_where_is: dict[str, dict] = {}


def _located(root: Path) -> dict | None:
    """The repository a folder is in, and that repository's own folder: one question to Git, then remembered."""
    key = str(root)
    known = _where_is.get(key)
    if known is not None and (known["repo"] / ".git").exists():
        return known
    _where_is.pop(key, None)
    code, out, err = run("rev-parse", "--show-toplevel", "--absolute-git-dir", cwd=root, check=False)
    lines = out.strip().splitlines()
    if code != 0 or len(lines) < 2:
        if "dubious ownership" in err:
            _refused.append("owner")
        return None
    repo = _path(lines[0].strip(), root)
    found = {"repo": repo, "git_dir": _path(lines[1].strip(), repo), "ignored": None, "excluded": False}
    _where_is[key] = found
    return found


def top() -> Path | None:
    """The folder of the repository the workspace is in; None when it is not in one."""
    _refused.clear()
    if store.WORKSPACE.root is None or _ready():
        return None
    root = _root()
    found = _located(root)
    if found is None:
        return None
    repo = found["repo"]
    # A workspace folder that a surrounding repository ignores is not part of that repository (the app's own
    # `workspace` folder inside a checkout of the app is the usual case): its files would never be committed there.
    if repo.resolve() != root.resolve():
        # asked until the answer is "it belongs to the repository", which is then remembered
        if found["ignored"] is not False:
            found["ignored"] = run("check-ignore", "-q", "--", str(root / "probe.ttl"), check=False)[0] == 0
        if found["ignored"]:
            return None
    return repo


def trust() -> dict:
    """Tell Git that the workspace folder is the user's own, where Git refused it for belonging to someone else."""
    root = _root()
    run("config", "--global", "--add", "safe.directory", str(root).replace("\\", "/"))
    return state()


def _exclude_ours(repo: Path) -> None:
    """Keep the app's own folders out of the repository, without touching the .gitignore people share."""
    known = next((k for k in _where_is.values() if k["repo"] == repo), None)
    if known is not None:
        if known["excluded"]:
            return
        known["excluded"] = True
    code, out, _ = run("rev-parse", "--git-path", "info/exclude", cwd=repo, check=False)
    if code != 0:
        return
    path = _path(out.strip(), repo)
    try:
        have = path.read_text(encoding="utf-8") if path.is_file() else ""
        want = [x for x in OURS if x not in have.split()]
        if want:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(have + ("" if have.endswith("\n") or not have else "\n") + "# OntoDesk's own folders\n" + "\n".join(want) + "\n", encoding="utf-8")
    except OSError:
        pass


def _terms(old: bytes | None, new: bytes | None, base: str, prefixes: dict) -> dict:
    """Which terms differ between two versions of a file."""
    try:
        a = statements_in(base, old) if old is not None else {}
        b = statements_in(base, new) if new is not None else {}
    except Exception:                                # a version that cannot be read as Turtle: the file is still listed, without its terms
        return {"terms": [], "count": None}
    pre = {**NS, **prefixes}
    rows = ([{"iri": k, "display": display_term(k, pre), "kind": "changed"} for k in sorted(set(a) & set(b)) if a[k] != b[k]]
            + [{"iri": k, "display": display_term(k, pre), "kind": "added"} for k in sorted(set(b) - set(a))]
            + [{"iri": k, "display": display_term(k, pre), "kind": "removed"} for k in sorted(set(a) - set(b))])
    return {"terms": rows[:TERMS_SHOWN], "count": len(rows)}


def _show(repo: Path, ref: str, path: str) -> bytes | None:
    done = _start(["show", f"{ref}:{path}"], repo)
    return done.stdout if done.returncode == 0 else None


def _file_row(repo: Path, path: str, state: str, old: bytes | None, new: bytes | None) -> dict:
    row = {"path": path, "state": state}
    if path.lower().endswith(".ttl") and state != "conflict":
        info = next((f for f in store.WORKSPACE.files().values() if f.path == repo / path), None)
        prefixes = {}
        if info is not None:
            try:
                prefixes = store.load_file(info.id)["scan"]["prefixes"]
            except Exception:                        # a file with errors still shows as changed
                prefixes = {}
        row.update(_terms(old, new, info.base if info is not None else (repo / path).as_uri(), prefixes))
        row["file"] = info.id if info is not None else None
    return row


def _status(repo: Path) -> dict:
    """Branch, shared branch, how far ahead and behind, and the changed files: one question to Git."""
    _, out, _ = run("status", "--porcelain=v2", "--branch", "-z", "--untracked-files=all", cwd=repo, check=False)
    got = {"branch": "", "has_commits": True, "upstream": "", "ahead": 0, "behind": 0, "entries": []}
    parts = out.split("\0")
    i = 0
    while i < len(parts):
        entry = parts[i]
        i += 1
        if entry.startswith("# branch.oid "):
            got["has_commits"] = entry[13:].strip() != "(initial)"
        elif entry.startswith("# branch.head "):
            got["branch"] = "HEAD" if entry[14:].strip() == "(detached)" else entry[14:].strip()
        elif entry.startswith("# branch.upstream "):
            got["upstream"] = entry[18:].strip()
        elif entry.startswith("# branch.ab "):
            m = re.match(r"\+(\d+) -(\d+)", entry[12:].strip())
            if m:
                got["ahead"], got["behind"] = int(m.group(1)), int(m.group(2))
        elif entry.startswith("? "):
            got["entries"].append(("??", entry[2:]))
        elif entry[:2] in ("1 ", "2 ", "u "):
            fields = {"1": 8, "2": 9, "u": 10}[entry[0]]
            bits = entry.split(" ", fields)
            if len(bits) > fields:
                got["entries"].append((bits[1].replace(".", " "), bits[fields]))
            if entry[0] == "2":
                i += 1                               # the old name of a renamed file follows
    return got


def _show_many(repo: Path, wanted: list[tuple[str, str]]) -> dict[tuple[str, str], bytes | None]:
    """Several files as they are in a commit, with one start of Git instead of one each."""
    wanted = [w for w in dict.fromkeys(wanted) if "\n" not in w[1]]
    if not wanted:
        return {}
    done = _start(["cat-file", "--batch"], repo, data="".join(f"{ref}:{path}\n" for ref, path in wanted).encode("utf-8"))
    raw, at, found = done.stdout, 0, {}
    for want in wanted:
        end = raw.find(b"\n", at)
        if done.returncode != 0 or end < 0:
            found[want] = _show(repo, *want)          # an answer that cannot be read: ask for this one by itself
            continue
        head = raw[at:end].split(b" ")
        at = end + 1
        if len(head) == 3 and head[2].isdigit():
            size = int(head[2])
            found[want] = raw[at:at + size] if head[1] == b"blob" else None
            at += size + 1
        else:
            found[want] = None                       # "… missing": the file is not in that commit
    return found


def _together(*jobs):
    """Run questions to Git side by side: each start of Git is slow on Windows, so they should not wait for each other."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=max(1, len(jobs))) as pool:
        return [f.result() for f in [pool.submit(job) for job in jobs]]


def state() -> dict:
    """Everything the Git screen shows: is there a repository, where it stands against the shared one, and what changed here."""
    why = _ready() if store.WORKSPACE.root is not None else ("" if shutil.which("git") else "Git is not installed on this computer. Install it from https://git-scm.com and start the app again.")
    if why:
        return {"available": False, "repo": False, "reason": why}
    repo = top()
    if repo is None:
        return {"available": True, "repo": False, "passphrase": has_passphrase(), "refused": bool(_refused)}
    _exclude_ours(repo)
    st = _status(repo)
    has_commits, upstream, behind = st["has_commits"], st["upstream"], st["behind"]
    # what differs from the last commit: one row per file, with its terms
    rows = []
    for xy, path in st["entries"]:
        if any(path.startswith(o) or f"/{o}" in "/" + path for o in OURS):
            continue
        conflict = "U" in xy or xy in ("AA", "DD")
        rows.append((path, "conflict" if conflict else _STATE.get(xy[1] if xy[1] != " " else xy[0], "changed")))

    def settings() -> dict:
        out = run("config", "--get-regexp", r"^(user\.name|user\.email|pull\.rebase|remote\.origin\.url)$", cwd=repo, check=False)[1]
        return {k.lower(): v for k, _, v in (line.partition(" ") for line in out.splitlines() if line.strip())}      # a later line (the repository's own) wins

    def history() -> list:
        if not has_commits:
            return []
        out = run("log", "-15", "--format=%h%x1f%an%x1f%aI%x1f%s", cwd=repo, check=False)[1]
        return [dict(zip(("id", "who", "when", "what"), line.split("\x1f"))) for line in out.splitlines() if line.count("\x1f") == 3]

    def before() -> dict:
        return _show_many(repo, [("HEAD", path) for path, kind in rows if has_commits and kind != "new"])

    def theirs() -> list:
        # what others pushed that is not here yet (as of the last time the shared repository was looked at)
        if not (upstream and behind):
            return []
        out = run("diff", "--name-status", "-z", f"HEAD...{upstream}", cwd=repo, check=False)[1]
        bits = [b for b in out.split("\0") if b]
        pairs = [(bits[k][:1], bits[k + 1]) for k in range(0, len(bits) - 1, 2)]
        blobs = _show_many(repo, [(ref, path) for _, path in pairs for ref in ("HEAD", upstream)])
        return [_file_row(repo, path, _STATE.get(kind, "changed"), blobs.get(("HEAD", path)), blobs.get((upstream, path))) for kind, path in pairs]

    conf, log, old, incoming = _together(settings, history, before, theirs)
    changed = []
    for path, kind in rows:
        full = repo / path
        changed.append(_file_row(repo, path, kind, old.get(("HEAD", path)), full.read_bytes() if full.is_file() else None))
    return {"available": True, "repo": True, "via": _via(repo), "passphrase": has_passphrase(), "folder": repo.name, "branch": st["branch"],
            "remote": _safe_url(conf.get("remote.origin.url", "")), "upstream": upstream, "ahead": st["ahead"], "behind": behind, "changed": changed, "incoming": incoming, "log": log,
            "name": conf.get("user.name", ""), "email": conf.get("user.email", ""), "busy": _busy(repo), "checked": _checked(repo),
            "pullMode": "rebase" if conf.get("pull.rebase", "") == "true" else "merge"}


def _need_repo() -> Path:
    repo = top()
    if repo is None:
        raise ApiError(400, "no_repo", "This workspace is not in a Git repository.")
    return repo


def commit(message: str, paths: list[str] | None = None) -> dict:
    repo = _need_repo()
    _not_busy(repo)
    if not message.strip():
        raise ApiError(422, "bad_request", "Say in a few words what you changed.")
    if not run("config", "user.name", cwd=repo, check=False)[1].strip() or not run("config", "user.email", cwd=repo, check=False)[1].strip():
        raise ApiError(400, "no_identity", "Git does not know your name and email yet. Give them under Your name in commits.")
    _exclude_ours(repo)
    if paths:
        run("add", "-A", "--", *paths, cwd=repo)
    else:
        run("add", "-A", cwd=repo)
    if run("diff", "--cached", "--quiet", cwd=repo, check=False)[0] == 0:
        raise ApiError(400, "nothing", "Nothing has changed since the last commit.")
    run("commit", "-m", message.strip(), cwd=repo)
    return state()


def fetch() -> dict:
    repo = _need_repo()
    if run("remote", cwd=repo, check=False)[1].strip():
        run("fetch", "--prune", cwd=repo)
    return state()


def pull() -> dict:
    """Bring in what others pushed, by merging or (when set so) by putting your commits on top of theirs. Changes to
    different lines go together by themselves; where both changed the same lines, it stops and the app asks."""
    repo = _need_repo()
    _not_busy(repo)
    if not run("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", cwd=repo, check=False)[1].strip():
        raise ApiError(400, "no_upstream", "This branch is not connected to the shared repository yet. Push once to connect it.")
    if run("config", "--get", "pull.rebase", cwd=repo, check=False)[1].strip() == "true":
        _free_to_move(repo, "pull")
        code, out, err = run("pull", "--rebase", cwd=repo, check=False)
    else:
        code, out, err = run("pull", "--no-rebase", "--no-edit", cwd=repo, check=False)
    return _after(repo, code, err or out)


def _after(repo: Path, code: int, said: str) -> dict:
    """After a pull, merge or rebase: done, or stopped where both sides changed the same lines, or failed."""
    store.WORKSPACE.files(max_age=0)                 # the files changed under the app: look at them afresh
    if code != 0:
        if _busy(repo):
            raise ApiError(409, "conflict", "Both sides changed the same lines. Choose which version to keep.")
        raise ApiError(400, "sign_in" if _sign_in(said) else "git", _plain(said))
    return state()


def set_pull_mode(mode: str) -> dict:
    repo = _need_repo()
    run("config", "pull.rebase", "true" if mode == "rebase" else "false", cwd=repo)
    return state()


def push() -> dict:
    repo = _need_repo()
    _not_busy(repo)
    if not run("remote", cwd=repo, check=False)[1].strip():
        raise ApiError(400, "no_remote", "This repository has no shared address yet. Give one under Shared repository.")
    branch = run("rev-parse", "--abbrev-ref", "HEAD", cwd=repo)[1].strip()
    if run("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", cwd=repo, check=False)[1].strip():
        run("push", cwd=repo)
    else:
        run("push", "-u", "origin", branch, cwd=repo)
    return state()


def identity(name: str, email: str) -> dict:
    repo = _need_repo()
    if not name.strip() or "@" not in email:
        raise ApiError(422, "bad_request", "Give your name and an email address.")
    run("config", "user.name", name.strip(), cwd=repo)
    run("config", "user.email", email.strip(), cwd=repo)
    return state()


def init(remote: str = "") -> dict:
    """Make the workspace a repository of its own, connected to a shared one when its address is given."""
    if top() is not None:
        raise ApiError(400, "is_repo", "This workspace is already in a Git repository.")
    root = _root()
    run("init", "-b", "main", cwd=root)
    _exclude_ours(root)
    if remote.strip():
        run("remote", "add", "origin", remote.strip(), cwd=root)
    return state()


def set_remote(remote: str) -> dict:
    repo = _need_repo()
    if not remote.strip():
        raise ApiError(422, "bad_request", "Give the address of the shared repository.")
    has = run("remote", cwd=repo, check=False)[1].split()
    run("remote", "set-url" if "origin" in has else "add", "origin", remote.strip(), cwd=repo)
    return state()


def _repo_name(url: str) -> str:
    return re.sub(r"\.git$", "", url.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1]) or "repository"


def clone(url: str, folder: str = "") -> dict:
    """Get a shared repository as a new workspace, named after the repository. With `folder`, the repository is
    put there, in a folder of its own name, as `git clone` does; without, it is kept with the app's workspaces."""
    from ontodesk.versions import spaces
    url = url.strip()
    if not url:
        raise ApiError(422, "bad_request", "Give the address of the repository.")
    name = _repo_name(url)
    before = spaces.active_id()
    if folder.strip():
        if not store.LOCAL_FILES:
            raise ApiError(400, "bad_request", "This app cannot put files in a folder of this computer. Leave the folder empty.")
        parent = Path(folder.strip()).expanduser()
        if not parent.is_dir():
            raise ApiError(404, "no_folder", f"The folder {parent} does not exist.")
        target = parent / name
        if target.exists() and any(target.iterdir()):
            raise ApiError(409, "exists", f"There is already a folder {name} with files in it there. Choose another place.")
        run("clone", url, str(target), cwd=parent, timeout=600)
        made = spaces.add_folder(name, target)
    else:
        made = spaces.create(_free_name(name))       # an empty workspace, now the active one
        try:
            run("clone", url, ".", cwd=_root(), timeout=600)
        except ApiError:
            spaces.switch(before)
            spaces.delete(made["id"])                # nothing came: no empty workspace is left behind
            raise
    _exclude_ours(_root())
    store.WORKSPACE.files(max_age=0)
    return {"workspace": made, **state()}


def _free_name(name: str) -> str:
    """The repository's name as a workspace name; a number is added when there is one of that name already."""
    from ontodesk.versions import spaces
    have = {w["name"].lower() for w in spaces.listing()["workspaces"]}
    out, n = name, 2
    while out.lower() in have:
        out, n = f"{name} {n}", n + 1
    return out


# ---------------------------------------------------------------- branches

def _unsaved() -> list[str]:
    """Files with edits that are not saved yet: they belong to the files as they are on this branch."""
    return [info.name for info in store.WORKSPACE.files().values() if store.file_summary(info).get("dirty")]


def _uncommitted(repo: Path) -> list[str]:
    _, out, _ = run("status", "--porcelain=v1", "--untracked-files=no", cwd=repo, check=False)
    return [line[3:] for line in out.splitlines() if line.strip() and not any(line[3:].startswith(o) for o in OURS)]


def branches() -> dict:
    repo = _need_repo()
    _, out, _ = run("for-each-ref", "--format=%(refname)%1f%(objectname:short)%1f%(committerdate:iso-strict)%1f%(subject)%1f%(upstream:short)", "refs/heads", "refs/remotes", cwd=repo, check=False)
    current = run("rev-parse", "--abbrev-ref", "HEAD", cwd=repo, check=False)[1].strip()
    local, remote = [], []
    for line in out.splitlines():
        ref, sha, when, what, up = (line.split("\x1f") + [""] * 5)[:5]
        if ref.startswith("refs/heads/"):
            local.append({"name": ref[11:], "id": sha, "when": when, "what": what, "upstream": up, "current": ref[11:] == current})
        elif ref.startswith("refs/remotes/") and not ref.endswith("/HEAD"):
            remote.append({"name": ref[13:], "id": sha, "when": when, "what": what})
    have = {b["name"] for b in local}
    # branches others made that are not here yet: offered by their plain name
    only_remote = [{**r, "short": r["name"].split("/", 1)[1]} for r in remote if "/" in r["name"] and r["name"].split("/", 1)[1] not in have]
    return {"current": current, "local": sorted(local, key=lambda b: (not b["current"], b["name"].lower())), "remote": sorted(only_remote, key=lambda b: b["short"].lower())}


def _free_to_move(repo: Path, what: str) -> None:
    unsaved = _unsaved()
    if unsaved:
        raise ApiError(409, "unsaved", f"Save or discard your unsaved edits in {', '.join(unsaved[:3])} first, then {what}.")
    dirty = _uncommitted(repo)
    if dirty:
        raise ApiError(409, "uncommitted", f"Commit your changes in {', '.join(dirty[:3])}{' and others' if len(dirty) > 3 else ''} first, then {what}.")


def switch(name: str) -> dict:
    """Go to another branch. Refused while there is anything unsaved or uncommitted, so nothing can get lost or mixed up."""
    repo = _need_repo()
    _not_busy(repo)
    _free_to_move(repo, "switch")
    run("switch", name, cwd=repo)                    # a branch that only exists in the shared repository is set up to follow it
    store.WORKSPACE.files(max_age=0)
    return state()


def new_branch(name: str) -> dict:
    """Start a branch from where the current one stands, and go to it. Uncommitted changes come along."""
    repo = _need_repo()
    _not_busy(repo)
    name = name.strip()
    if run("check-ref-format", "--branch", name, cwd=repo, check=False)[0] != 0:
        raise ApiError(422, "bad_request", "That is not a name a branch can have. Use letters, digits, - and /, without spaces.")
    if run("rev-parse", "--verify", "--quiet", f"refs/heads/{name}", cwd=repo, check=False)[0] == 0:
        raise ApiError(409, "exists", f"There is already a branch called {name}.")
    run("switch", "-c", name, cwd=repo)
    return state()


# ---------------------------------------------------------------- history

def _prefixes_of(repo: Path, path: str) -> tuple[str, dict]:
    info = next((f for f in store.WORKSPACE.files().values() if f.path == repo / path), None)
    if info is None:
        return (repo / path).as_uri(), {}
    try:
        return info.base, store.load_file(info.id)["scan"]["prefixes"]
    except Exception:
        return info.base, {}


def history(limit: int = 50, skip: int = 0, everything: bool = False) -> dict:
    """The commits of the current branch, newest first, each with the commits it came from (so the lines of work
    and where they were merged can be drawn) and the branch names that point at it. `everything`: of all branches."""
    repo = _need_repo()
    if run("rev-parse", "--verify", "--quiet", "HEAD", cwd=repo, check=False)[0] != 0:
        return {"commits": [], "more": False}
    scope = ["--all"] if everything else []
    _, out, _ = run("log", *scope, "--topo-order", f"-{int(limit) + 1}", f"--skip={int(skip)}", "--format=%H%x1f%h%x1f%an%x1f%aI%x1f%s%x1f%P%x1f%D", cwd=repo, check=False)
    rows = [dict(zip(("full", "id", "who", "when", "what", "parents", "refs"), line.split("\x1f"))) for line in out.splitlines() if line.count("\x1f") == 6]
    for r in rows:
        r["parents"] = r["parents"].split()
        r["merge"] = len(r["parents"]) > 1
        r["refs"] = [x.strip() for x in r["refs"].split(",") if x.strip() and not x.strip().endswith("/HEAD")]
    return {"commits": rows[:limit], "more": len(rows) > limit}


def commit_detail(commit: str) -> dict:
    """What one commit changed: its files, and in each ontology file the terms."""
    repo = _need_repo()
    if not re.fullmatch(r"[0-9a-fA-F]{4,40}", commit):
        raise ApiError(422, "bad_request", "Not a commit.")
    _, head, _ = run("show", "-s", "--format=%H%x1f%h%x1f%an%x1f%ae%x1f%aI%x1f%s%x1f%b%x1f%P", commit, cwd=repo)
    full, short, who, mail, when, what, more, parents = (head.strip("\n").split("\x1f") + [""] * 8)[:8]
    parent = parents.split()[0] if parents.split() else None
    args = ["diff-tree", "--no-commit-id", "--name-status", "-r", "-z"] + ([parent, full] if parent else ["--root", full])
    _, out, _ = run(*args, cwd=repo, check=False)
    bits = [b for b in out.split("\0") if b]
    files = []
    for k in range(0, len(bits) - 1, 2):
        st, path = bits[k][:1], bits[k + 1]
        row = {"path": path, "state": _STATE.get(st, "changed")}
        if path.lower().endswith(".ttl"):
            base, prefixes = _prefixes_of(repo, path)
            row.update(_terms(_show(repo, parent, path) if parent else None, _show(repo, full, path), base, prefixes))
            row["file"] = next((f.id for f in store.WORKSPACE.files().values() if f.path == repo / path), None)    # open here: its terms' history can be asked for
        files.append(row)
    return {"id": short, "full": full, "who": who, "email": mail, "when": when, "what": what, "more": more.strip(), "merge": len(parents.split()) > 1, "files": files}


TERM_HISTORY_COMMITS = 60                        # how far back the history of one term is searched


def term_history(file_id: str, iri: str) -> dict:
    """The commits that changed one term, newest first, with what it said before and after each."""
    from ontodesk.core.display import show_statement
    repo = _need_repo()
    info = store.file_info(file_id)
    try:
        path = info.path.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError as err:
        raise ApiError(400, "not_in_repo", f"{info.name} is not in the repository.") from err
    base, prefixes = _prefixes_of(repo, path)
    _, out, _ = run("log", f"-{TERM_HISTORY_COMMITS + 1}", "--format=%H%x1f%h%x1f%an%x1f%aI%x1f%s", "--", path, cwd=repo, check=False)
    commits = [line.split("\x1f") for line in out.splitlines() if line.count("\x1f") == 4]
    searched_all = len(commits) <= TERM_HISTORY_COMMITS
    commits = commits[:TERM_HISTORY_COMMITS]
    # the term as each of these commits left it; a commit changed the term when it differs from the one before
    said = [statements_in(base, _show(repo, c[0], path)).get(iri, frozenset()) for c in commits]
    said.append(frozenset())                         # before the oldest commit looked at
    show = lambda stmts: [show_statement(k, prefixes) for k in sorted(stmts, key=repr)]        # noqa: E731
    rows = []
    for i, (full, short, who, when, what) in enumerate(commits):
        after, before = said[i], said[i + 1]
        if after == before or (i == len(commits) - 1 and not searched_all):
            continue                                 # the oldest one looked at has nothing older to be compared with
        rows.append({"id": short, "full": full, "who": who, "when": when, "what": what, "kind": "added" if not before else "removed" if not after else "changed",
                     "before": show(before - after), "after": show(after - before)})
    now = statements_in(base, info.path.read_bytes()).get(iri, frozenset()) if info.path.is_file() else frozenset()
    return {"iri": iri, "display": display_term(iri, {**NS, **prefixes}), "file": path, "commits": rows, "searchedAll": searched_all,
            "uncommitted": bool(commits) and now != said[0]}


# ---------------------------------------------------------------- one term at a time, before a commit

def _file_in_repo(repo: Path, path: str) -> tuple[Path, str, dict]:
    """A changed file of the repository by its path there: where it is, and how its names are read."""
    full = (repo / path).resolve()
    if repo.resolve() not in full.parents or not path.lower().endswith(".ttl"):
        raise ApiError(400, "bad_request", "Terms can be compared in the ontology (.ttl) files of the repository.")
    base, prefixes = _prefixes_of(repo, path)
    return full, base, prefixes


def term_diff(path: str, iri: str) -> dict:
    """One term as the last commit has it and as the file has it now, statement by statement."""
    from ontodesk.core.display import show_statement
    repo = _need_repo()
    full, base, prefixes = _file_in_repo(repo, path)
    before = statements_in(base, _show(repo, "HEAD", path)).get(iri, frozenset())
    after = statements_in(base, full.read_bytes() if full.is_file() else None).get(iri, frozenset())
    show = lambda stmts: [show_statement(k, prefixes) for k in sorted(stmts, key=repr)]        # noqa: E731
    return {"iri": iri, "display": display_term(iri, {**NS, **prefixes}), "before": show(before), "after": show(after)}


def _rewrite(text: str, base: str, changes: list[tuple[str, frozenset, frozenset]], what: str) -> str:
    """`text` with the given terms turned from what it says about them into what is wanted. Only the lines of those
    terms change, as with any edit in the app."""
    from ontodesk.api.exchange import _term_ops
    from ontodesk.core.store import parse_turtle
    from ontodesk.editing import edits as editing
    ops, stuck = [], []
    for iri, have, want in changes:
        got, skipped = _term_ops(iri, have, want)
        if skipped:
            stuck.append(iri)
        ops += got
    if stuck:
        raise ApiError(422, "bracketed", f"{len(stuck)} of these terms use bracketed values, which cannot be {what} one term at a time. Do it for the whole file.")
    if not ops:
        return text
    try:
        return editing.apply_ops(text, base, ops, lambda t: parse_turtle(t, base)[0])["text"]
    except editing.EditError as err:
        raise ApiError(422, err.code, f"{err.detail} Do it for the whole file instead.") from err


def revert_term(path: str, iri: str) -> dict:
    """Put one term back to how the last commit has it. The other changes in the file stay."""
    repo = _need_repo()
    full, base, _ = _file_in_repo(repo, path)
    head = _show(repo, "HEAD", path)
    if head is None or not full.is_file():
        raise ApiError(400, "bad_request", "Only a file that was committed before and is still there can have single terms put back.")
    if any(store.file_summary(i).get("dirty") for i in store.WORKSPACE.files().values() if i.path == full):
        raise ApiError(409, "unsaved", "Save or discard your unsaved edits in this file first.")
    raw = full.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = (raw[3:] if bom else raw).decode("utf-8")
    was, now = statements_in(base, head).get(iri, frozenset()), statements_in(base, raw).get(iri, frozenset())
    new = _rewrite(text, base, [(iri, now, was)], "put back")
    if new != text:
        from ontodesk.versions import workspace as wsmod
        wsmod.atomic_write(full, (b"\xef\xbb\xbf" if bom else b"") + new.encode("utf-8"))
        store.WORKSPACE.files(max_age=0)
    return state()


def revert_file(path: str) -> dict:
    """Put a whole file back to how the last commit has it."""
    repo = _need_repo()
    full = (repo / path).resolve()
    if repo.resolve() not in full.parents:
        raise ApiError(400, "bad_request", "That file is not in the repository.")
    if _show(repo, "HEAD", path) is None:
        raise ApiError(400, "bad_request", "This file is new: there is no committed version to go back to.")
    if any(store.file_summary(i).get("dirty") for i in store.WORKSPACE.files().values() if i.path == full):
        raise ApiError(409, "unsaved", "Save or discard your unsaved edits in this file first.")
    run("checkout", "HEAD", "--", path, cwd=repo)
    store.WORKSPACE.files(max_age=0)
    return state()


def commit_chosen(message: str, files: list[dict]) -> dict:
    """Commit the chosen files, and of a file only the chosen terms when some are left out: those stay as changes
    that are not committed yet."""
    repo = _need_repo()
    _not_busy(repo)
    if not message.strip():
        raise ApiError(422, "bad_request", "Say in a few words what you changed.")
    if not run("config", "user.name", cwd=repo, check=False)[1].strip() or not run("config", "user.email", cwd=repo, check=False)[1].strip():
        raise ApiError(400, "no_identity", "Git does not know your name and email yet. Give them under Your name in commits.")
    if not files:
        raise ApiError(422, "bad_request", "Tick at least one file or term.")
    _exclude_ours(repo)
    staged = []                                      # (path, content) of files that are committed in part
    for f in files:
        path, terms = f["path"], f.get("terms")
        if terms is None:
            continue
        full, base, _ = _file_in_repo(repo, path)
        head = _show(repo, "HEAD", path)
        if head is None:
            raise ApiError(422, "bad_request", f"{path} is new: it can only be committed as a whole.")
        was, now = statements_in(base, head), statements_in(base, full.read_bytes())
        changed = {k for k in set(was) | set(now) if was.get(k) != now.get(k)}
        chosen = [t for t in terms if t in changed]
        if not chosen:
            continue
        if set(chosen) == changed:
            f["terms"] = None                        # every changed term of it: the file as it is
            continue
        bom = head.startswith(b"\xef\xbb\xbf")
        text = _rewrite((head[3:] if bom else head).decode("utf-8"), base, [(t, was.get(t, frozenset()), now.get(t, frozenset())) for t in chosen], "committed")
        staged.append((path, (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")))
    whole = [f["path"] for f in files if f.get("terms") is None]
    if not whole and not staged:
        raise ApiError(400, "nothing", "Nothing of what is ticked has changed since the last commit.")
    run("reset", "-q", cwd=repo, check=False)        # start from the last commit: only what is chosen now goes in
    if whole:
        run("add", "-A", "--", *whole, cwd=repo)
    for path, data in staged:
        done = _start(["hash-object", "-w", "--stdin"], repo, data=data)
        if done.returncode != 0:
            raise ApiError(500, "git", _plain(done.stderr.decode("utf-8", "replace")))
        mode = (run("ls-files", "-s", "--", path, cwd=repo, check=False)[1].split() or ["100644"])[0]
        run("update-index", "--cacheinfo", f"{mode},{done.stdout.decode().strip()},{path}", cwd=repo)
    if run("diff", "--cached", "--quiet", cwd=repo, check=False)[0] == 0:
        raise ApiError(400, "nothing", "Nothing has changed since the last commit.")
    run("commit", "-m", message.strip(), cwd=repo)
    return state()


# ---------------------------------------------------------------- merge, rebase, and choosing a side where both changed

def _git_dir(repo: Path) -> Path:
    known = next((k for k in _where_is.values() if k["repo"] == repo), None)
    if known is not None:
        return known["git_dir"]
    out = run("rev-parse", "--absolute-git-dir", cwd=repo, check=False)[1].strip()
    return _path(out, repo) if out else repo / ".git"


def _checked(repo: Path) -> str | None:
    """When the shared repository was last looked at."""
    from datetime import datetime, timezone
    mark = _git_dir(repo) / "FETCH_HEAD"
    try:
        return datetime.fromtimestamp(mark.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
    except OSError:
        return None


def _busy(repo: Path) -> dict | None:
    """A merge or rebase that is not finished: which one, how far, and how many files still clash."""
    g = _git_dir(repo)
    kind = "merge" if (g / "MERGE_HEAD").exists() else "rebase" if (g / "rebase-merge").is_dir() or (g / "rebase-apply").is_dir() else None
    if kind is None:
        return None
    read = lambda name: (g / "rebase-merge" / name).read_text(encoding="utf-8", errors="replace").strip() if (g / "rebase-merge" / name).is_file() else ""   # noqa: E731
    out = {"kind": kind, "clashes": len(_unmerged(repo))}
    if kind == "rebase":
        out.update({"step": int(read("msgnum") or 0), "steps": int(read("end") or 0), "what": (read("message").splitlines() or [""])[0]})
    else:
        msg = g / "MERGE_MSG"
        out["what"] = (msg.read_text(encoding="utf-8", errors="replace").splitlines() or [""])[0] if msg.is_file() else ""
    return out


def _not_busy(repo: Path) -> None:
    busy = _busy(repo)
    if busy:
        raise ApiError(409, "busy", f"A {busy['kind']} is not finished yet. Finish or abort it first.")


def _unmerged(repo: Path) -> dict[str, set[int]]:
    """Files where both sides clash, with the sides that have the file (1 before, 2 and 3 the two sides)."""
    _, out, _ = run("ls-files", "-u", "-z", cwd=repo, check=False)
    files: dict[str, set[int]] = {}
    for entry in out.split("\0"):
        if "\t" in entry:
            meta, path = entry.split("\t", 1)
            files.setdefault(path, set()).add(int(meta.split()[2]))
    return files


def _other(repo: Path, other: str) -> tuple[str, str]:
    """The branch that is merged in or rebased onto: its commit and its name."""
    other = other.strip()
    if not other or other.startswith("-"):
        raise ApiError(422, "bad_request", "Name a branch.")
    code, sha, _ = run("rev-parse", "--verify", "--quiet", other + "^{commit}", cwd=repo, check=False)
    if code != 0:
        raise ApiError(404, "not_found", f"There is no branch called {other}.")
    return sha.strip(), other


def _need_identity(repo: Path) -> None:
    if not run("config", "user.name", cwd=repo, check=False)[1].strip() or not run("config", "user.email", cwd=repo, check=False)[1].strip():
        raise ApiError(400, "no_identity", "Git does not know your name and email yet. Give them under Your name in commits.")


def merge(other: str) -> dict:
    """Bring another branch into the one you are on."""
    repo = _need_repo()
    _not_busy(repo)
    _free_to_move(repo, "merge")
    _need_identity(repo)
    sha, label = _other(repo, other)
    here = run("rev-parse", "--abbrev-ref", "HEAD", cwd=repo)[1].strip()
    code, out, err = run("merge", "--no-edit", "-m", f"Merge {label} into {here}", sha, cwd=repo, check=False)
    return _after(repo, code, err or out)


def rebase(onto: str) -> dict:
    """Put the commits of the branch you are on on top of another branch. Commits that are already in the shared
    repository are not rewritten: that would break the branch for everyone who has them."""
    repo = _need_repo()
    _not_busy(repo)
    _free_to_move(repo, "rebase")
    _need_identity(repo)
    sha, label = _other(repo, onto)
    up = run("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", cwd=repo, check=False)[1].strip()
    if up:
        moved = set(run("rev-list", f"{sha}..HEAD", cwd=repo, check=False)[1].split())
        pushed = set(run("rev-list", f"{sha}..{up}", cwd=repo, check=False)[1].split())
        if moved & pushed:
            raise ApiError(409, "pushed", f"{len(moved & pushed)} of your commits are already in the shared repository, so they cannot be rebased. Merge {label} instead.")
    code, out, err = run("rebase", sha, cwd=repo, check=False)
    return _after(repo, code, err or out)


def _conflict_files(repo: Path) -> tuple[dict, list[dict]]:
    """The unfinished merge or rebase and its clashing files, each read term by term where that is possible.
    In a rebase your commit is the side being put on top (3); in a merge it is where you are (2)."""
    busy = _busy(repo)
    if busy is None:
        raise ApiError(409, "not_busy", "There is no merge or rebase to finish.")
    mine_at, theirs_at = (3, 2) if busy["kind"] == "rebase" else (2, 3)
    files = []
    for path, stages in sorted(_unmerged(repo).items()):
        raw = {"base": _show(repo, ":1", path) if 1 in stages else b"", "mine": _show(repo, f":{mine_at}", path) if mine_at in stages else None,
               "theirs": _show(repo, f":{theirs_at}", path) if theirs_at in stages else None}
        f = {"path": path, "raw": raw, "kind": "file"}
        if path.lower().endswith(".ttl") and raw["mine"] is not None and raw["theirs"] is not None:
            base = _prefixes_of(repo, path)[0]
            # the file on disk holds Git's markers right now, so the short names are read from your side of it
            prefixes = dict(re.findall(r"(?mi)^\s*@?prefix\s+([\w.-]*):\s*<([^>]*)>", raw["mine"].decode("utf-8", "replace")))
            st = {k: statements_in(base, v) for k, v in raw.items()}
            if not any(raw[k].strip() and not st[k] for k in ("mine", "theirs")):       # both sides can be read as Turtle
                b, m, t = st["base"], st["mine"], st["theirs"]
                mine_only, theirs_only, both = [], [], []
                for k in sorted(set(b) | set(m) | set(t)):
                    mc, tc = m.get(k) != b.get(k), t.get(k) != b.get(k)
                    if mc and tc and m.get(k) != t.get(k):
                        both.append(k)
                    elif mc and not tc:
                        mine_only.append(k)
                    elif tc and not mc:
                        theirs_only.append(k)
                f.update({"kind": "terms", "base": base, "prefixes": prefixes, "mine": m, "theirs": t, "mineOnly": mine_only, "theirsOnly": theirs_only, "both": both})
        files.append(f)
    return busy, files


def conflicts() -> dict:
    """What has to be chosen before the merge or rebase can go on."""
    from ontodesk.core.display import show_statement
    repo = _need_repo()
    busy, files = _conflict_files(repo)
    out = []
    for f in files:
        if f["kind"] == "file":
            out.append({"path": f["path"], "kind": "file", "mineGone": f["raw"]["mine"] is None, "theirsGone": f["raw"]["theirs"] is None})
            continue
        pre = {**NS, **f["prefixes"]}
        show = lambda stmts, f=f: [show_statement(k, f["prefixes"]) for k in sorted(stmts, key=repr)]        # noqa: E731
        out.append({"path": f["path"], "kind": "terms", "mineOnly": len(f["mineOnly"]), "theirsOnly": len(f["theirsOnly"]),
                    "terms": [{"iri": k, "display": display_term(k, pre), "mine": show(f["mine"].get(k, frozenset())), "theirs": show(f["theirs"].get(k, frozenset())),
                               "mineGone": k not in f["mine"], "theirsGone": k not in f["theirs"]} for k in f["both"]]})
    return {"busy": busy, "files": out}


def _merged_text(f: dict, take: dict) -> bytes:
    """One file with every term on the side that was chosen. Starts from their file and writes your terms into it;
    if that cannot be done term by term, from your file with their terms written into it."""
    m, t = f["mine"], f["theirs"]
    mine = set(f["mineOnly"]) | {k for k in f["both"] if take.get(k) == "mine"}
    theirs = set(f["theirsOnly"]) | {k for k in f["both"] if take.get(k) != "mine"}
    want = {k: (m if k in mine else t).get(k) for k in set(m) | set(t)}
    last = None
    for start, other, moved in (("theirs", m, mine), ("mine", t, theirs)):
        raw = f["raw"][start]
        bom = raw.startswith(b"\xef\xbb\xbf")
        have = t if start == "theirs" else m
        try:
            text = _rewrite((raw[3:] if bom else raw).decode("utf-8"), f["base"], [(k, have.get(k, frozenset()), other.get(k, frozenset())) for k in sorted(moved)], "merged")
        except ApiError as err:
            last = err
            continue
        data = (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")
        got = statements_in(f["base"], data)
        if all(got.get(k) == v for k, v in want.items()) and set(got) == {k for k, v in want.items() if v is not None}:
            return data
        last = ApiError(500, "verify_failed", f"{f['path']} did not come out as chosen, so it was not written.")
    raise ApiError(422, "whole_file", f"{f['path']} cannot be put together term by term ({last.detail if last else 'unknown reason'}) Choose Mine or Theirs for the whole file.")


def resolve(choices: dict, whole: dict) -> dict:
    """Write every clashing file with the chosen sides, then go on with the merge or rebase. `choices` gives a side
    per term of a file, `whole` a side for a whole file (any kind of file, or a Turtle file taken as it is)."""
    repo = _need_repo()
    busy, files = _conflict_files(repo)
    _need_identity(repo)
    todo = []                                        # all worked out before anything is written
    for f in files:
        side = whole.get(f["path"])
        if side in ("mine", "theirs"):
            todo.append((f["path"], f["raw"][side]))
            continue
        if f["kind"] == "file":
            raise ApiError(422, "bad_request", f"Choose Mine or Theirs for {f['path']}.")
        take = choices.get(f["path"]) or {}
        left = [k for k in f["both"] if take.get(k) not in ("mine", "theirs")]
        if left:
            raise ApiError(422, "bad_request", f"Choose a side for every term in {f['path']} ({len(left)} left).")
        todo.append((f["path"], _merged_text(f, take)))
    from ontodesk.versions import workspace as wsmod
    for path, data in todo:
        if data is None:                             # the chosen side has no such file
            run("rm", "-q", "-f", "--", path, cwd=repo, check=False)
            (repo / path).unlink(missing_ok=True)
        else:
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            wsmod.atomic_write(repo / path, data)
            run("add", "--", path, cwd=repo)
    return go_on()


def go_on() -> dict:
    """Finish the merge, or take the rebase to its next step. A rebase can stop again at a later commit."""
    repo = _need_repo()
    busy = _busy(repo)
    if busy is None:
        raise ApiError(409, "not_busy", "There is no merge or rebase to finish.")
    if _unmerged(repo):
        raise ApiError(409, "conflict", "Some files still clash. Choose a side for each.")
    _need_identity(repo)
    if busy["kind"] == "merge":
        run("commit", "-q", "--no-edit", cwd=repo)
    else:
        code, out, err = run("rebase", "--continue", cwd=repo, check=False)
        if code != 0 and not _unmerged(repo) and _busy(repo) and "no changes" in (out + err).lower():
            code, out, err = run("rebase", "--skip", cwd=repo, check=False)      # this commit added nothing after the choices: leave it out
        if code != 0 and not _busy(repo):
            raise ApiError(400, "git", _plain(err or out))
    store.WORKSPACE.files(max_age=0)
    return state()


def abort() -> dict:
    """Put everything back to how it was before the merge or rebase started."""
    repo = _need_repo()
    busy = _busy(repo)
    if busy is None:
        raise ApiError(409, "not_busy", "There is no merge or rebase to abort.")
    run("merge" if busy["kind"] == "merge" else "rebase", "--abort", cwd=repo)
    store.WORKSPACE.files(max_age=0)
    return state()
