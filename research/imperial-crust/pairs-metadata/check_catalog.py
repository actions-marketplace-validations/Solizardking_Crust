#!/usr/bin/env python3
"""IMP-06 catalog checker: offline, deterministic, standard library only.

Verifies catalog.json internal consistency against the rules stated in
README.md and replays fixtures.json. Writes nothing; prints a summary and
exits non-zero on any failure. With --write-results it also rewrites
results.json from the same computation.
"""
import json
import re
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def main():
    catalog = load("catalog.json")
    fixtures = load("fixtures.json")
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    source_ids = {s["id"] for s in catalog["sources"]}
    check("sources-have-pins-and-license-labels",
          all(s.get("version_pin") and s.get("license") for s in catalog["sources"]))
    check("current-docs-sources-have-content-hashes",
          all(re.fullmatch(r"[0-9a-f]{64}", s.get("content_sha256", ""))
              and s.get("content_sha256_of") == s.get("markdown_url")
              for s in catalog["sources"] if s["id"] != "prior-sources"))
    check("categories-reference-known-sources",
          all(c["source"] in source_ids for c in catalog["categories"]))
    check("every-category-availability-unknown-live",
          all(c["availability"] == "unknown-live" for c in catalog["categories"]))
    check("no-duplicate-example-symbols",
          len([e for c in catalog["categories"] for e in c["examples"]])
          == len({e for c in catalog["categories"] for e in c["examples"]}))
    check("pair-product-not-defined-and-unknown",
          catalog["pair_product"]["defined_in_sources_read"] is False
          and catalog["pair_product"]["availability"] == "unknown")
    check("unknowns-listed", len(catalog["unknowns"]) >= 5)
    check("prices-three-documented",
          [p["name"] for p in catalog["prices"]]
          == ["fill price", "mark price", "verification price"])
    check("wire-scales-unknown",
          any("unknown" in u["definition"] for u in catalog["unit_conventions"]
              if "wire" in u["unit"]))

    # Fixture replay: a pair product is confirmed only if a source defines
    # one. catalog.json records that none does, so every pair query yields
    # zero confirmed pair products and unknown availability, regardless of
    # how many underlyings are documented.
    pair_defined = catalog["pair_product"]["defined_in_sources_read"]
    fx_examples = {e for c in catalog["categories"] if c["category"] == "FX"
                   for e in c["examples"]}
    results = []
    for case in fixtures["cases"]:
        got = {}
        if case["pair_query"] is not None:
            got["confirmed_pair_products"] = 1 if pair_defined else 0
            got["pair_availability"] = "documented" if pair_defined else "unknown"
            joined = "".join(case["pair_query"])
            if joined in fx_examples:
                got["base_quote_decomposition"] = "unknown"
        else:
            got["live_availability"] = "unknown-live"
        ok = got == case["expected"]
        results.append({"id": case["id"], "expected": case["expected"],
                        "got": got, "pass": ok})
        check("fixture:" + case["id"], ok)

    summary = {
        "slot": "IMP-06",
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["pass"]),
        "fixtures_total": len(results),
        "fixtures_passed": sum(1 for r in results if r["pass"]),
        "categories": len(catalog["categories"]),
        "example_symbols": sum(len(c["examples"]) for c in catalog["categories"]),
        "confirmed_pair_products": 0,
        "pair_availability": "unknown",
        "checks": checks,
        "fixtures": results,
    }
    if "--write-results" in sys.argv:
        (HERE / "results.json").write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in
                      ("slot", "checks_total", "checks_passed",
                       "fixtures_total", "fixtures_passed", "categories",
                       "example_symbols", "confirmed_pair_products",
                       "pair_availability")}, indent=2))
    return 0 if summary["checks_passed"] == summary["checks_total"] else 1


if __name__ == "__main__":
    sys.exit(main())
