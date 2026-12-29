#!/usr/bin/env python3
"""
Lightweight, zero-cost weekly watcher for airline_rules.json officialUrl pages.
Fetches each URL politely, extracts lines mentioning baggage/power-bank keywords,
and compares SHA-256 hashes against rules_baseline.json.
Writes changed carriers to changed_airlines.md when changes are detected.
"""
import hashlib
import json
import os
import re
import sys
import urllib.request
from html import unescape

KEYWORDS = re.compile(
    r"(power\s*bank|lithium|watt[\s-]*hour|\bwh\b|100\s*wh|160\s*wh|overhead|carry[\s-]*on|personal\s*item|cabin\s*bag|\b\d+\s*kg\b)",
    re.I,
)

def extract_signal(html: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "\n", text)
    text = unescape(text)
    lines = []
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if 20 <= len(line) <= 280 and KEYWORDS.search(line):
            lines.append(line)
    # Keep deterministic sorted unique sample so minor layout shifts reduce noise
    return "\n".join(sorted(set(lines))[:120])

def fetch_hash(url: str) -> tuple[str | None, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "CabinCheck-RuleMonitor/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status >= 400:
                return None, f"HTTP {resp.status}"
            raw = resp.read(1_000_000).decode("utf-8", errors="ignore")
            signal = extract_signal(raw)
            if not signal:
                return None, "No keyword text extracted (JS-rendered)"
            return hashlib.sha256(signal.encode("utf-8")).hexdigest()[:16], "ok"
    except Exception as exc:
        return None, str(exc)[:80]

def main() -> int:
    rules_path = "airline_rules.json"
    baseline_path = "rules_baseline.json"
    report_path = "changed_airlines.md"

    with open(rules_path, encoding="utf-8") as f:
        data = json.load(f)

    baseline = {}
    if os.path.exists(baseline_path):
        with open(baseline_path, encoding="utf-8") as f:
            baseline = json.load(f)

    new_baseline = dict(baseline)
    changes = []

    for airline in data.get("airlines", []):
        code = airline["iataCode"]
        url = airline["officialUrl"]
        if code == "ZZ":
            continue
        digest, status = fetch_hash(url)
        if not digest:
            continue
        old = baseline.get(code)
        new_baseline[code] = digest
        if old and old != digest:
            changes.append(f"- **{code} — {airline['name']}**: policy text changed — [Verify official page]({url})")

    with open(baseline_path, "w", encoding="utf-8") as f:
        json.dump(new_baseline, f, indent=2, sort_keys=True)

    if changes:
        with open(report_path, "w", encoding="utf-8") as f:
            f.write("## Airline Rule Pages With Detected Changes\n\n")
            f.write("Review the official links below and update `airline_rules.json` if baggage or power-bank limits changed.\n\n")
            f.write("\n".join(changes) + "\n")
        print(f"Detected {len(changes)} changed airline pages.")
    else:
        if os.path.exists(report_path):
            os.remove(report_path)
        print("No policy text changes detected.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
