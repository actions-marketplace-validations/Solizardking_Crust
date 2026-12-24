"""Validate deterministic index against declared source metadata and files."""
from build_registry import REGISTRY, build, encoded, load

def main():
    actual = load(REGISTRY / "index.json")
    expected = build()
    if actual != expected or (REGISTRY / "index.json").read_text(encoding="utf-8") != encoded(expected):
        raise SystemExit("Registry mismatch")
    print(f"Validated {len(actual['notes'])} note records; no proof replay performed.")

if __name__ == "__main__":
    main()
