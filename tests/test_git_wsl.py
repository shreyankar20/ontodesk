"""A workspace on the WSL drive, opened by the Windows app: the Git inside that Linux system does the work."""

import subprocess

import pytest

from ontodesk.versions import gitrepo

DRIVE = r"\\wsl.localhost\Reading"
FOLDER = DRIVE + r"\home\ada\catalogue"


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(gitrepo, "_on_windows", lambda: True)
    monkeypatch.setattr(gitrepo, "_wsl_exe", lambda: r"C:\Windows\System32\wsl.exe")
    monkeypatch.setattr(gitrepo, "_wsl_git", {})
    calls = []

    def fake(argv, **kw):
        calls.append((argv, kw))
        return subprocess.CompletedProcess(argv, 0, b"/home/ada/catalogue\n", b"")
    monkeypatch.setattr(gitrepo.subprocess, "run", fake)
    return calls


def test_where_a_folder_lies(monkeypatch):
    monkeypatch.setattr(gitrepo, "_on_windows", lambda: True)
    assert gitrepo.wsl_of(FOLDER) == (DRIVE, "Reading")
    assert gitrepo.wsl_of(r"\\wsl$\Stacks\srv\loans") == (r"\\wsl$\Stacks", "Stacks")
    assert gitrepo.wsl_of("//wsl.localhost/Reading/home/ada") == (DRIVE, "Reading")
    assert gitrepo.wsl_of(r"C:\Users\ada\catalogue") is None
    assert gitrepo.wsl_of(r"\\fileserver\share\catalogue") is None
    monkeypatch.setattr(gitrepo, "_on_windows", lambda: False)
    assert gitrepo.wsl_of(FOLDER) is None                    # on Linux and macOS nothing changes


def test_paths_both_ways():
    assert gitrepo.to_linux(FOLDER + r"\loans\probe.ttl", DRIVE) == "/home/ada/catalogue/loans/probe.ttl"
    assert gitrepo.to_linux(DRIVE, DRIVE) == "/"
    assert gitrepo.to_linux("loans/overdue fee.ttl", DRIVE) == "loans/overdue fee.ttl"      # what is not on the drive stays
    assert gitrepo.to_linux(r"\\wsl.localhost\ReadingRoom\x", DRIVE) == r"\\wsl.localhost\ReadingRoom\x"      # another system with a longer name
    assert gitrepo.to_linux("git@example.org:library/catalogue.git", DRIVE) == "git@example.org:library/catalogue.git"
    assert gitrepo.from_linux("/home/ada/catalogue", DRIVE) == FOLDER
    assert gitrepo.from_linux("info/exclude", DRIVE) == "info/exclude"


def test_git_of_the_linux_system_is_started(windows):
    code, out, _ = gitrepo.run("check-ignore", "-q", "--", FOLDER + r"\probe.ttl", cwd=FOLDER)
    argv, kw = windows[-1]
    assert argv[:5] == [r"C:\Windows\System32\wsl.exe", "-d", "Reading", "-e", "git"]
    assert argv[-1] == "/home/ada/catalogue/probe.ttl"       # a path on the drive goes in as Linux names it
    assert kw["cwd"] == FOLDER                               # started in the folder: WSL turns that into the Linux folder
    forwarded = kw["env"]["WSLENV"].split(":")
    assert "GIT_TERMINAL_PROMPT" in forwarded and "GIT_SSH_COMMAND" in forwarded      # it must not stop to ask, there either
    assert "BatchMode=yes" in kw["env"]["GIT_SSH_COMMAND"]
    assert (code, out) == (0, "/home/ada/catalogue\n")


def test_the_passphrase_helper_goes_along_as_a_path(windows, monkeypatch):
    monkeypatch.setattr(gitrepo, "_secret", ["not a real one"])
    gitrepo.run("fetch", cwd=FOLDER)
    env = windows[-1][1]["env"]
    assert "SSH_ASKPASS/p" in env["WSLENV"].split(":") and "ONTODESK_GIT_SECRET" in env["WSLENV"].split(":")


def test_a_windows_folder_uses_the_computers_own_git(windows, monkeypatch):
    monkeypatch.setattr(gitrepo.shutil, "which", lambda name: r"C:\Program Files\Git\cmd\git.exe" if name == "git" else None)
    gitrepo.run("status", cwd=r"C:\Users\ada\catalogue")
    argv, kw = windows[-1]
    assert argv[0].endswith("git.exe") and "wsl.exe" not in " ".join(argv)


def test_what_wsl_says_itself_is_read(windows, monkeypatch):
    said = "There is no distribution with the supplied name.\r\n".encode("utf-16-le")
    monkeypatch.setattr(gitrepo.subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, -1, said, b""))
    assert "did not answer" in gitrepo._ready(FOLDER) and "no distribution" in gitrepo._ready(FOLDER)
    monkeypatch.setattr(gitrepo.subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, 1, b"", b"execvpe(git) failed: No such file or directory\n"))
    assert "not installed in the Linux system" in gitrepo._ready(FOLDER)


def test_lists_git_writes_with_nul_between_names_stay_as_they_are():
    assert gitrepo._decode(b"M\x00loans.ttl\x00A\x00fees.ttl\x00") == "M\x00loans.ttl\x00A\x00fees.ttl\x00"
    assert gitrepo._decode("Übergabe\n".encode()) == "Übergabe\n"
    assert gitrepo._decode("No such system.\r\n".encode("utf-16-le")) == "No such system.\r\n"


def test_a_path_git_prints_is_reached_from_windows(monkeypatch):
    monkeypatch.setattr(gitrepo, "_on_windows", lambda: True)
    assert str(gitrepo._path("/home/ada/catalogue", FOLDER)) == FOLDER
