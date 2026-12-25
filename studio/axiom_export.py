"""Export the public Crust catalog from an explicit operator-run host command."""
import argparse
import json
from pathlib import Path
from studio.axiom_stream import snapshot, send, log_event

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send", action="store_true", help="send the public metadata snapshot, if enabled")
    args = parser.parse_args()
    catalog = json.loads((Path(__file__).resolve().parents[1] / "site/research-catalog.json").read_text())
    events = snapshot(catalog) + [log_event("catalog_snapshot")]
    if args.send:
        result = send(events)
    else:
        result = {"mode": "preview", "events": len(events), "kinds": sorted({e["kind"] for e in events})}
    print(json.dumps(result))
if __name__ == "__main__":
    main()
