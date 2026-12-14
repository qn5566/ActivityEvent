#!/usr/bin/env python3
"""Preview, install, or check the Travelpayouts website integration."""

import argparse
from pathlib import Path
import os
import tempfile

ROOT = Path(__file__).resolve().parents[1]
URL = "https://tpembars.com/NjE3MDM0.js?t=617034"
MARKER = "<!-- Travelpayouts 617034 -->"
SNIPPET = '''<!-- Travelpayouts 617034 -->
<script nowprocket data-noptimize="1" data-cfasync="false" data-wpfc-render="false" seraph-accel-crit="1" data-no-defer="1" data-cmp-ab="2">
  (function () {
    if (window.__activityEventTravelpayoutsLoaded) return;
    window.__activityEventTravelpayoutsLoaded = true;
    var script = document.createElement("script");
    script.async = true;
    script.setAttribute("data-cmp-ab", "2");
    script.src = "https://tpembars.com/NjE3MDM0.js?t=617034";
    document.head.appendChild(script);
  })();
</script>
'''
TARGETS = {
    "index.html": "</head>",
    "taiwan-travel-map.html": '<script src="affiliate.js" defer></script>',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Write the integration")
    mode.add_argument("--check", action="store_true", help="Exit with failure if installation is incomplete")
    args = parser.parse_args()
    pending = []
    # Validate every target before changing any files. Re-running completes partial installs.
    for name, anchor in TARGETS.items():
        path = ROOT / name
        source = path.read_text(encoding="utf-8")
        if SNIPPET in source and source.count(MARKER) == 1 and source.count("tpembars.com/") == 1:
            print(f"Installed: {name}")
            continue
        if MARKER in source or "tpembars.com/" in source or URL in source:
            raise SystemExit(f"Review existing Travelpayouts code before continuing: {name}")
        if source.count(anchor) != 1:
            raise SystemExit(f"Expected exactly one insertion point in {name}")
        pending.append((path, source.replace(anchor, SNIPPET + anchor, 1)))
        print(f"Pending: {name}")
    if args.check:
        return int(bool(pending))
    if not args.apply:
        print("Preview complete. Run with --apply to install.")
        return 0
    for path, updated in pending:
        descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as output:
                output.write(updated)
            os.chmod(temporary, path.stat().st_mode)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        print(f"Updated: {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
