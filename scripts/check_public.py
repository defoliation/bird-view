"""Check an explicit public file policy. Reports only categories and relative paths."""

import argparse
import hashlib
import io
import re
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "scripts/public-files.txt"
REQUIRED = frozenset((ROOT / MANIFEST).read_text("utf8").splitlines())
STANDARD = {
    "LICENSE": "d8a6cc31abc16b6748c7a21f21611f5a1ec33f67d22ca23d7da1c19b95496bee",
    "licenses/Apache-2.0.txt": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "licenses/DINOv2.txt": "600cc67cc4cb2f5ea317dcfc687ad1c74dc4bec8782bbe9db0afd83513b935b7",
    "licenses/GPL-2.txt": "8177f97513213526df2cf6184d8ff986c675afb514d4e68a404010521b880643",
    "licenses/GPL-3.txt": "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986",
    "licenses/LGPL-2.1.txt": "dc626520dcd53a22f727af3ee42c770e56c97a64fe3adb063799d8ab032fe551",
    "licenses/LGPL-3.txt": "e3a994d82e644b03a792a930f574002658412f62407f5fee083f2555c5f23118",
    "licenses/media-notices.txt": "9f96c70f9e69e9059e783f904a3db3c2fb3bcd9b9e62164d8d57bbb509e4703a",
    "licenses/Tcl-8.6.15.txt": "c0a69a2bfd757361ec7e6143973b103c90409316b49e9c88db26ad6388e79f16",
}

# Approved browser captures only. Any changed pixels or metadata require review.
SCREENSHOTS = {
    "docs/images/monitor.png": "42ca73830b10689cb7d3671dc05aac49f75c1d5b7c1c4a1fd7afbc7d1feb4393",
    "docs/images/journal.png": "f4a3f4fab36f38f6142506781324a8fe9ed13d53eb14357b190bbfa2cbd2d2e3",
    "docs/images/visit.png": "bc8baca1c71253e0b57c8e60ccb221120b42c6504469f77c518e8d5e400282ce",
}

CHECKS = {
    "private address": r"(?<![\d.])(?:192\.168|172\.(?:1[6-9]|2\d|3[01])|10\.\d{1,3})\.\d{1,3}\.\d{1,3}(?!\d|/)",
    "local path": r"(?i)\b[a-z]:[\\/](?:users|program files|code[a-z]*)[\\/]|/(?:home|users)/[^/]+/",
    "personal recording": r"bird_\d{8}_\d{6}_\d{6}|obs-\d{6}-\d+",
    "mail address": r"(?i)(?<!\w)[\w.+-]+@[\w.-]+\.[a-z]{2,}\b",
    "key material": r"(?i)(?:sk-[a-z0-9_-]{24,}|gh[pousr]_[a-z0-9]{25,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)",
    "camera credentials": r"(?i)rtsp://[^/\s{}]+:[^/\s{}]+@",
}


def validate(name, data):
    if name not in REQUIRED and name != "PKG-INFO":
        return ["unexpected file"]
    if name in SCREENSHOTS:
        return (
            []
            if hashlib.sha256(data).hexdigest() == SCREENSHOTS[name]
            else ["unreviewed screenshot"]
        )
    if name in STANDARD:
        # Do not redact upstream copyright holders in exact, vetted licenses.
        digest = hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
        return [] if digest == STANDARD[name] else ["license digest mismatch"]
    try:
        text = data.decode("utf8")
    except UnicodeError:
        return ["not UTF-8"]
    findings = [label for label, pattern in CHECKS.items() if re.search(pattern, text)]
    if name.startswith("docs/images/") and name != "docs/images/platforms.svg":
        findings.append("unreviewed image")
    if not text.strip():
        findings.append("empty file")
    if name == "pyproject.toml" and 'license = "AGPL-3.0-only"' not in text:
        findings.append("wrong license expression")
    if name == MANIFEST and text.splitlines() != sorted(REQUIRED):
        findings.append("manifest mismatch")
    return findings


def git(*args, data=None):
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
    ).stdout


def index_files():
    rows = []
    for item in git("ls-files", "--stage", "-z").split(b"\0"):
        if not item:
            continue
        header, path = item.split(b"\t", 1)
        mode, oid, stage = header.split()
        if not mode.startswith(b"100") or stage != b"0":
            raise ValueError("non-regular or conflicted Git entry")
        rows.append((path.decode(), oid))
    blobs = io.BytesIO(git("cat-file", "--batch", data=b"".join(oid + b"\n" for _, oid in rows)))
    for name, oid in rows:
        actual, kind, size = blobs.readline().split()
        if actual != oid or kind != b"blob":
            raise ValueError("unexpected Git object")
        payload = blobs.read(int(size))
        if blobs.read(1) != b"\n":
            raise ValueError("truncated Git object")
        yield name, payload


def identities():
    # This optional personal-release guard never prints email addresses or names.
    public = re.compile(rb"[0-9A-Za-z+._-]+@users\.noreply\.github\.com", re.IGNORECASE)
    for key in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        identity = git("var", key)
        found = re.search(rb"<([^>]+)>", identity)
        if not found or not public.fullmatch(found[1]):
            yield "non-noreply Git identity"
    for row in git("log", "--all", "--format=%ae%x09%ce").splitlines():
        if any(
            not public.fullmatch(mail) and mail != b"noreply" + b"@github.com"
            for mail in row.split(b"\t")
        ):
            yield "review historical email"


def project_files():
    for path in sorted(ROOT.rglob("*")):
        rel = path.relative_to(ROOT)
        if rel.parts[0] == ".git":
            continue
        if path.is_symlink() or path.is_junction():
            raise ValueError("link in project")
        if path.is_file():
            yield (
                rel.as_posix(),
                path.read_bytes()
                if rel.as_posix() in REQUIRED or rel.as_posix() == "PKG-INFO"
                else b"",
            )


def package_files(path):
    if path.name.endswith((".whl", ".zip")):
        with zipfile.ZipFile(path) as z:
            if z.comment:
                raise ValueError("unexpected ZIP comment")
            for item in z.infolist():
                if stat.S_ISLNK(item.external_attr >> 16) or item.comment:
                    raise ValueError("unexpected ZIP metadata")
                if not item.is_dir():
                    yield item.filename, z.read(item)
    elif path.name.endswith(".tar.gz"):
        with tarfile.open(path, "r:gz") as tar:
            for item in tar:
                if item.isfile():
                    yield item.name, tar.extractfile(item).read()
                elif not item.isdir():
                    raise ValueError("link in archive")
    else:
        raise ValueError("expected a wheel, source ZIP or sdist")


def normalized(items, wheel):
    for path, data in items:
        if wheel and path.startswith("birdview/"):
            yield "src/" + path, data
        elif wheel:
            prefix, sep, relative = path.partition(".dist-info/")
            if not sep or "/" in prefix:
                raise ValueError("unexpected wheel path")
            if relative.startswith("licenses/"):
                yield relative.removeprefix("licenses/"), data
            elif relative in ("METADATA", "WHEEL", "RECORD", "entry_points.txt"):
                yield "PKG-INFO", data
            else:
                raise ValueError("unexpected wheel metadata")
        else:
            yield path, data


def audit(entries, wheel=False):
    expected = set(REQUIRED)
    if wheel:
        expected = {
            n
            for n in expected
            if n.startswith("src/") or n in STANDARD or n == "THIRD_PARTY_NOTICES.md"
        }
    # Always require both templates even if someone also edits the inventory.
    expected.update(
        (
            "src/birdview/web/templates/console.html",
            "src/birdview/web/templates/gallery.html",
            "LICENSE",
        )
    )
    seen = set()
    for name, data in entries:
        if name in seen and name != "PKG-INFO":
            yield "duplicate file", name
        seen.add(name)
        for label in validate(name, data):
            yield label, name
    for name in sorted(expected - seen):
        yield "missing required file", name


def check(path=None, staged=False, check_git=False):
    wheel = bool(path and path.name.endswith(".whl"))
    if path:
        raw = list(package_files(path))
        if not wheel:
            if any("../" in name or "\\" in name or name.startswith("/") for name, _ in raw):
                raise ValueError("invalid archive path")
            if raw and len({name.partition("/")[0] for name, _ in raw}) == 1:
                raw = [(name.partition("/")[2], data) for name, data in raw]
        entries = list(normalized(raw, wheel))
    else:
        entries = list(index_files() if staged else project_files())
    issues = list(audit(entries, wheel))
    if check_git:
        issues.extend((issue, "Git") for issue in identities())
    for issue, name in issues:
        print(issue, name if name in REQUIRED or name in ("Git", "PKG-INFO") else "(unlisted)")
    print(f"Checked {len(entries)} files, {len(issues)} findings")
    return int(bool(issues))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("path", type=Path, nargs="?")
    group.add_argument("--staged", action="store_true")
    parser.add_argument(
        "--identity",
        action="store_true",
        help="check author and historical emails before publishing",
    )
    args = parser.parse_args()
    try:
        return check(args.path, args.staged, args.identity)
    except (
        subprocess.CalledProcessError,
        OSError,
        ValueError,
        tarfile.TarError,
        zipfile.BadZipFile,
    ) as exc:
        print("Release check failed:", type(exc).__name__)
        return 1


if __name__ == "__main__":
    sys.exit(main())
