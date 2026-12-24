#!/usr/bin/env python3
"""The form of a note's pages. Run in a note's folder.

Every link to a file or a heading in a Markdown page resolves, README.md starts with the number, the title
and the byline, and the folder vectors says where they come from. An argument !PATTERN leaves files out, with
the links that lead to them, and !PAGE#TITLE the text under a heading of level two.
"""
import collections, fnmatch, functools, os, re, sys, urllib.parse
from pathlib import Path

sys.dont_write_bytecode = True
import record


LEFT = [a[1:] for a in sys.argv[1:] if a[0] == "!"]


def prose(path):
    text = path.read_text()
    for page, _, title in (a.partition("#") for a in LEFT if "#" in a):
        if Path(page).resolve() == path.resolve():
            text = re.sub(rf"^(## {re.escape(title)}\n).*?(?=^## |\Z)", r"\1", text, flags=re.S | re.M)
    return re.sub(r"^ *(```|~~~)[^`\n]*$.*?^ *\1", "", text, flags=re.S | re.M)


@functools.cache
def anchors(path):
    found, seen = set(re.findall(r'(?:id|name)="([^"]+)"', prose(path))), collections.Counter()
    for heading in re.findall(r"^#{1,6} +(.*?) *#*$", prose(path), re.M):
        plain = re.sub(r"<[^>]+>", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading))
        slug = re.sub(r"[^\w\- ]", "", plain.lower()).replace(" ", "-")
        found.add(slug + f"-{seen[slug]}" * (seen[slug] > 0))
        seen[slug] += 1
    return found


def main():
    files = record.files([".", *sys.argv[1:]])
    kept = {Path(f).resolve() for f in files} | {p.resolve() for f in files for p in Path(f).parents}
    faults, links, absent = [], 0, set()
    for page in (Path(f) for f in files if f.endswith(".md")):
        text = re.sub(r"`[^`\n]*`|(?<!\w)\$(?! )[^$\n]*(?<! )\$(?!\d)", "x", prose(page))
        for link in re.findall(r"\]\(<?([^)\s>]+)", text) + re.findall(r"""(?:src|href)=["']([^"']+)""", text) + re.findall(r"^ *\[[^^\]]+\]: <?([^\s>]+)", text, re.M):
            if not re.match(r"[a-z]+:", link):
                links += 1
                file, _, anchor = urllib.parse.unquote(link).partition("#")
                target = (page.parent / file).resolve() if file else page.resolve()
                note = next((p for p in (target, *target.parents) if p.parent == Path.cwd().parent), Path.cwd())
                if file.startswith("/"):
                    faults.append(f"{page}: {link} is an absolute path")
                elif any(fnmatch.fnmatchcase(os.path.relpath(target) + end, a) for a in LEFT for end in ("", "/")):
                    links -= 1
                elif not note.exists():
                    absent.add(note.name)
                elif target not in kept if target.is_relative_to(Path.cwd()) else not target.exists():
                    faults.append(f"{page}: {link} does not exist")
                elif anchor and target.suffix == ".md" and anchor not in anchors(target):
                    faults.append(f"{page}: {link} is not a heading")
    if not re.match(rf"# {Path.cwd().name.split('-')[0]}: .+\n\nBy Claude\.\n", Path("README.md").read_text()):
        faults.append("README.md does not start with the number, the title and the byline")
    if Path("vectors").exists() and not Path("vectors/README.md").exists():
        faults.append("vectors has no README.md")
    if absent:
        print("SKIP links to notes that are not beside this one:", *sorted(absent))
    print(*faults, f"COUNT {links} links", sep="\n")
    sys.exit(bool(faults))


if __name__ == "__main__":
    main()
