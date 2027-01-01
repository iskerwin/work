# @internal
"""Check the staged release snapshot without printing private values."""
import re
import subprocess
import tomllib
from pathlib import Path


def git(*args):
    return subprocess.check_output(["git", *args])


def allowed(name, text):
    if re.search(r"/(?:Users|home)/[^/\s]+/|[A-Za-z]:\\Users\\|(?<!\d)\d{11,}(?!\d)|"
                 r"\b[A-Z0-9]{18}\b|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|"
                 r"-----BEGIN [A-Z ]*PRIVATE KEY|(?:api_key|password|token)\s*=\s*['\"][^'\"]+", text):
        return False
    if name == "examples/company.toml":
        return tomllib.loads(text) == {
            "company": {"id": "demo", "display_name": "示例科技"},
            "invoice": dict.fromkeys(("title", "tax_id", "address", "phone", "bank", "account"), ""),
        }
    if name == "examples/projects.toml":
        return tomllib.loads(text) == {"project": []}
    if name == "examples/settings.toml":
        return tomllib.loads(text) == dict(migration="preview", workbuddy_enabled=False,
                                          work_root="~/Documents/Work", obsidian_root="~/Documents/Obsidian")
    return True


def check():
    # Only explicit file entries are allowed. Ignore directory exceptions.
    manifest = git("show", ":.gitignore").decode()
    wanted = {line[2:] for line in manifest.splitlines() if line.startswith("!/") and not line.endswith("/")}
    seen = set()
    for item in git("ls-files", "-s", "-z").split(b"\0"):
        if not item:
            continue
        meta, name = item.decode().split("\t", 1)
        mode, oid, stage = meta.split()
        if (name not in wanted or mode not in ("100644", "100755") or stage != "0" or
                (Path(name).suffix not in (".py", ".toml", ".md") and name not in {
                    ".gitignore", "LICENSE", ".python-version", "uv.lock", ".github/workflows/check.yml", ".githooks/pre-commit"})):
            return False
        if not allowed(name, git("cat-file", "blob", oid).decode()):
            return False
        seen.add(name)
    return seen == wanted and "SKILL.md" in seen


if __name__ == "__main__":
    try:
        safe = check()
    except (OSError, ValueError, subprocess.CalledProcessError):
        safe = False
    if not safe:
        raise SystemExit("公开范围、示例或隐私检查失败，请在本机核对暂存内容。")
