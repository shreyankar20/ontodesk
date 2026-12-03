"""Fetch Apache Jena Fuseki, the reasoner (ROBOT) and make the small Java runtime both need, for the system this runs on.

    python packaging/fetch_fuseki.py

Writes build/fuseki-runtime.tar.gz, which packaging/build.py puts into the desktop app. Needs only Python: the
Java kit used to make the runtime is downloaded too and thrown away afterwards.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent.parent
FUSEKI_VERSION = "5.1.0"                         # keep in step with docker-compose.yml and ontodesk/data/bundled.py
FUSEKI_URL = f"https://archive.apache.org/dist/jena/binaries/apache-jena-fuseki-{FUSEKI_VERSION}.tar.gz"
FUSEKI_SHA512 = "50d33937092e8120d57f503b6e96ef988894602aa060ff945ec3aecf0349b0b22250e158bb379d0300589653dc9d6f3e6eb2b9790b5125144108dd6f19dc41e6"
# the reasoner: ROBOT, which runs ELK and HermiT; keep in step with the Dockerfile
ROBOT_URL = "https://github.com/ontodev/robot/releases/download/v1.9.11/robot.jar"
ROBOT_SHA256 = "53cd275c8e4c0dad1fc2c1c34174876795cd7d6b6926e1444adcbb0cb3c7ab26"
JAVA = "21"
# what Fuseki and the reasoner use of Java; the runtime made from these is a third of a full one
MODULES = ("java.base,java.compiler,java.desktop,java.logging,java.management,java.naming,java.net.http,java.rmi,java.scripting,"
           "java.security.jgss,java.sql,java.xml,java.instrument,jdk.unsupported,jdk.crypto.ec,jdk.zipfs,jdk.management")


def fetch(url: str, to: Path) -> Path:
    print("fetching", url, flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "ontodesk-build"})
    with urllib.request.urlopen(req, timeout=300) as res, open(to, "wb") as out:
        shutil.copyfileobj(res, out)
    return to


def unpack(archive: Path, to: Path) -> None:
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            z.extractall(to)
    else:
        with tarfile.open(archive) as t:
            t.extractall(to, filter="tar")


def main() -> None:
    work = ROOT / "build" / "fuseki-work"
    shutil.rmtree(work, ignore_errors=True)
    out = work / "runtime"
    out.mkdir(parents=True)

    got = fetch(FUSEKI_URL, work / "fuseki.tar.gz")
    if hashlib.sha512(got.read_bytes()).hexdigest() != FUSEKI_SHA512:
        sys.exit("The Fuseki download is not the file that was expected (checksum differs).")
    unpack(got, work / "fuseki")
    home = next((work / "fuseki").glob("apache-jena-fuseki-*"))
    shutil.copy2(home / "fuseki-server.jar", out / "fuseki-server.jar")
    shutil.copytree(home / "webapp", out / "webapp")
    for name in ("LICENSE", "NOTICE"):
        shutil.copy2(home / name, out / f"FUSEKI-{name}")

    robot = fetch(ROBOT_URL, out / "robot.jar")
    if hashlib.sha256(robot.read_bytes()).hexdigest() != ROBOT_SHA256:
        sys.exit("The ROBOT download is not the file that was expected (checksum differs).")

    system = {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux")
    arch = "aarch64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    kit = fetch(f"https://api.adoptium.net/v3/binary/latest/{JAVA}/ga/{system}/{arch}/jdk/hotspot/normal/eclipse", work / "jdk.archive")
    unpack(kit, work / "jdk")
    jlink = next(p for p in (work / "jdk").rglob("jlink*") if p.parent.name == "bin")
    if sys.platform != "win32":
        for tool in jlink.parent.iterdir():
            tool.chmod(0o755)
    subprocess.run([str(jlink), "--add-modules", MODULES, "--strip-debug", "--no-man-pages", "--no-header-files", "--compress", "zip-6",
                    "--output", str(out / "jre")], check=True)

    target = ROOT / "build" / "fuseki-runtime.tar.gz"
    with tarfile.open(target, "w:gz") as t:
        for p in sorted(out.iterdir()):
            t.add(p, arcname=p.name)
    shutil.rmtree(work, ignore_errors=True)
    print(f"wrote {target} ({target.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
