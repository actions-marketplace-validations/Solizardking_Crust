# R17-05 · Which README does the CLI cite?

[Crust #716](https://github.com/Solizardking/Crust/issues/716) · Documentation comparison

The CLI cites Lean `54c7ebe`. Following that pointer explains the reference to `TypedCertifiedIndex`. The manifest wording comes from a later snapshot, `8504f03c9f`.

## Follow the citation

**1. CLI at `9aa6ff63b8`.** The round description identifies the Lean revision ([L12](https://github.com/aeyakovenko/percolator-cli/blob/9aa6ff63b80e403426ba4390a1e23ddefb0c7159/README.md#L12)). The verification paragraph names the index ([L85-L86](https://github.com/aeyakovenko/percolator-cli/blob/9aa6ff63b80e403426ba4390a1e23ddefb0c7159/README.md#L85-L86)).

```text
The programs are percolator-lean `54c7ebe`.
```

```text
These are the hashes of the certified build, in
`Percolator/Verify/TypedCertifiedIndex.lean` of percolator-lean.
```

**2. Lean at the cited `54c7ebe`.** The README links that filename and explains what the index records ([L17](https://github.com/aeyakovenko/percolator-lean/blob/54c7ebe641d4ea6b3f3f0e343fb0c023d74c83cd/README.md#L17)).

```text
[`TypedCertifiedIndex`](Percolator/Verify/TypedCertifiedIndex.lean) pins the byte size and SHA-256 digest of the 9:
```

**3. Lean at `8504f03c9f`.** Under “Programs and bytes”, the README identifies the subject of the proofs ([L50](https://github.com/aeyakovenko/percolator-lean/blob/8504f03c9fceba94c1f2bf6dcb0d2b74b3236329/README.md#L50)) and describes the manifest check ([L53-L54](https://github.com/aeyakovenko/percolator-lean/blob/8504f03c9fceba94c1f2bf6dcb0d2b74b3236329/README.md#L53-L54)).

```text
The promises are proved about the Lean programs.
```

```text
`programs.json` pins the size and SHA-256 of each of the 9, the compile reproduces them, and the script
fails if one differs.
```

The same section states the limit of that proof claim ([L56](https://github.com/aeyakovenko/percolator-lean/blob/8504f03c9fceba94c1f2bf6dcb0d2b74b3236329/README.md#L56)).

```text
**There is at the moment no theorem in this repository that ties a promise to the bytes.**
```

The CLI and its cited README agree on the index name. The later README points readers to `programs.json` for sizes and digests and describes the proofs as covering Lean programs. Reading that later snapshot in place of the cited one would obscure why the CLI names `TypedCertifiedIndex`. These excerpts alone cannot tell us whether any program bytes changed.

## Reproduce the text comparison offline

Inputs are complete, unmodified `README.md` blobs. SHA-256 values below cover the Markdown bytes, including line endings. They say nothing about program binaries.

| Local copy | Repository and file | Full revision | README SHA-256 |
| --- | --- | --- | --- |
| `cli.md` | `aeyakovenko/percolator-cli/README.md` | `9aa6ff63b80e403426ba4390a1e23ddefb0c7159` | `faf0ede1386621ae47c994a64f3cf47460c079ef9b319a0f0a14070739e81d56` |
| `old.md` | `aeyakovenko/percolator-lean/README.md` | `54c7ebe641d4ea6b3f3f0e343fb0c023d74c83cd` | `85e555fc4b1445e10b94eb72e153d9fe1b36431f141215cabcee253c751c994e` |
| `lean.md` | `aeyakovenko/percolator-lean/README.md` | `8504f03c9fceba94c1f2bf6dcb0d2b74b3236329` | `0292aa02d955d63abd2d0523cbf84b8154dff504b506f505e60d682f341ad39d` |

The comparison used Git 2.56.1 and Python 3.12.14. Each saved input matched its published Git blob ID under `git hash-object`. The Python check below ran on those same inputs. The optional extraction commands show how to prepare the same inputs from existing, complete local repositories. Use an empty scratch directory and set `CLI`, `LEAN` and `NOTE` to the two repository paths and this Markdown file's path.

```sh
set -eu
git --no-lazy-fetch -C "$CLI" cat-file blob 9aa6ff63b80e403426ba4390a1e23ddefb0c7159:README.md > cli.md
git --no-lazy-fetch -C "$LEAN" cat-file blob 54c7ebe641d4ea6b3f3f0e343fb0c023d74c83cd:README.md > old.md
git --no-lazy-fetch -C "$LEAN" cat-file blob 8504f03c9fceba94c1f2bf6dcb0d2b74b3236329:README.md > lean.md
```

Check all three input digests and the six excerpts against their stated line ranges. The excerpts preserve the original Markdown and internal line breaks.

```sh
python3 - "$NOTE" <<'PYTHON'
from hashlib import sha256
from pathlib import Path
import re, sys

note = Path(sys.argv[1]).read_text(encoding="utf-8")
quotes = re.findall(r"^```text\n(.*?)\n```$", note, re.M | re.S)
ranges = [("cli", 12, 12), ("cli", 85, 86), ("old", 17, 17),
          ("lean", 50, 50), ("lean", 53, 54), ("lean", 56, 56)]
if len(quotes) != len(ranges):
    raise SystemExit("Expected six excerpts")
docs = {}
for key in ("cli", "old", "lean"):
    data = Path(key + ".md").read_bytes()
    row = next(s for s in note.splitlines() if s.startswith(f"| `{key}.md` |"))
    if sha256(data).hexdigest() != row.split("|")[-2].strip(" `"):
        raise SystemExit(f"Digest mismatch in {key}.md")
    docs[key] = data.decode("utf-8").splitlines()
for excerpt, (key, first, last) in zip(quotes, ranges):
    if not excerpt or excerpt not in "\n".join(docs[key][first-1:last]):
        raise SystemExit(f"Excerpt mismatch in {key}.md at {first}-{last}")
print("3 README digests and 6 excerpts match")
PYTHON
```

## Scope and results

| Check | Result |
| --- | --- |
| README digests and excerpt comparison | passed |
| Build | not run |
| Runtime replay (LiteSVM / Agave) | not run |
| Scoped proof | not run |
| Lean exact-ELF proof | not run |
| Deployment | not run |

Only the three published documents were compared. No program was built or executed, no cluster or RPC was queried, and no conclusion is drawn about which bytes are deployed. This independent note makes no audit or affiliation claim.

**AI assistance.** OpenAI Codex prepared the draft and the local verification commands, compared the source text at the pinned revisions and ran the digest and excerpt checks.
