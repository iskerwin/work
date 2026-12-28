# @internal
"""Read reviewed local evidence. Never move, classify as safe, or send a file."""
import hashlib
import json
import tomllib
from pathlib import Path

HOME = Path.home()
INDEX = HOME / '.local/state/work/materials.json'
SETTINGS = HOME / '.config/work/settings.toml'


def fingerprint(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def reviewed(index=INDEX):
    if not index.exists():
        return []
    if index.is_symlink():
        raise ValueError('unexpected index link')
    return json.loads(index.read_text())


def matches(source, root, index=INDEX):
    """Only return live, identical files from the currently authorized company root."""
    if source.is_symlink() or not source.is_file():
        raise ValueError('invalid source')
    digest = fingerprint(source)
    base = root.resolve()
    hits = []
    for item in reviewed(index):
        if item['hash'] != digest:
            continue
        path = Path(item['path'])
        if path.is_absolute() or '..' in path.parts:
            raise ValueError('unsafe index path')
        file = next((parent / path for parent in (base, *base.parents)
                     if (parent / path).is_relative_to(base)
                     and (parent / path).resolve().is_relative_to(base)
                     and (parent / path).is_file()), None)
        if not file or file.is_symlink() or not file.resolve().is_relative_to(base):
            continue
        if file.is_file() and fingerprint(file) == digest:
            hits.append(item)
    return hits


def project_names(folder, index=INDEX, settings=SETTINGS):
    if not index.exists() or not settings.exists():
        return {}
    root = Path(tomllib.loads(settings.read_text())['work_root']).expanduser().resolve()
    if not folder.resolve().is_relative_to(root):
        return {}
    answers = {}
    for item in reviewed(index):
        if item['area'] != '项目资料':
            continue
        original = root / item['path']
        if original.parent != folder or not original.is_file() or original.is_symlink():
            continue
        new = Path(item['name'])
        if new.name != item['name'] or new.suffix != original.suffix or new.name.startswith(('.', '~$')):
            raise ValueError('invalid proposal')
        if fingerprint(original) != item['hash']:
            raise ValueError('文件内容已变化，需重新核对')
        answers[original.name] = new.name
    return answers

def evidence(company, terms, index=INDEX, *, work_root=None):
    """Return verified local sources, never a permission to send a file."""
    import unicodedata
    if company.is_symlink() or not company.is_dir():
        raise ValueError("invalid company")
    root = company.resolve()
    base = Path(work_root).expanduser().resolve() if work_root is not None else root.parent
    if not root.is_relative_to(base):
        raise ValueError("outside work root")

    def normalized(value):
        s = unicodedata.normalize("NFKC", value).casefold().replace("数智消防", "智慧消防")
        return "".join(ch for ch in s if ch.isalnum())

    if isinstance(terms, str):
        terms = terms.split()
    query = [normalized(word) for word in terms]
    if not query or not all(query):
        raise ValueError("empty search")
    results = []
    for row in reviewed(index):
        path = Path(row["path"])
        if path.is_absolute() or ".." in path.parts or not path.parts:
            continue
        file = base / path
        if not file.is_relative_to(root) or file.resolve() != file or not file.is_file():
            continue
        words = row.get("keys", {})
        values = [file.name, row["name"], row.get("note", ""), *row.get("aliases", []), *words]
        fields = [normalized(value) for value in values]
        if not all(any(word in field for field in fields) for word in query):
            continue
        if row["hash"] != fingerprint(file):
            raise ValueError("原件已更新，请重新核对命中内容及限制")
        results.append(dict(
            source=str(path), name=file.name, digest=row["hash"],
            basis=row.get("note", ""), restrictions=list(row.get("flags", [])),
            locations={k: v for k, v in words.items() if any(q in normalized(k) for q in query)},
            external_approval=False,
        ))
    return sorted(results, key=lambda item: item["source"])
