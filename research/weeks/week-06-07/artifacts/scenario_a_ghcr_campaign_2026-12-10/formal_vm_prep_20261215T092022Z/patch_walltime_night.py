#!/usr/bin/env python3
from pathlib import Path

p = Path(__file__).resolve().parent / "orchestrate_formal_vm_prep.sh"
text = p.read_text()
start = text.find('remain_secs=$(JOB_ID="$JOB_ID" python3 - <<\'PY\'')
end = text.find(")\nsay \"oar_remaining_secs=$remain_secs", start)
if start < 0 or end < 0:
    raise SystemExit(f"markers start={start} end={end}")

new = r"""remain_secs=$(JOB_ID="$JOB_ID" python3 - <<'PY'
import datetime, os, re, subprocess, sys
job = os.environ["JOB_ID"]
out = subprocess.check_output(["oarstat", "-j", job, "-f"], text=True)
fields = {}
types = ""
for line in out.splitlines():
    m = re.match(r"\s*(\w+)\s*=\s*(.*)$", line)
    if m:
        fields[m.group(1)] = m.group(2).strip()
    if "types =" in line:
        types = line.split("=", 1)[1].strip()
state = fields.get("state", "")
if state != "Running":
    print(f"NOT_RUNNING:{state}", file=sys.stderr)
    print(0)
    raise SystemExit(0)
now = datetime.datetime.now()
remain = None
stop = fields.get("stopTime") or fields.get("scheduledStop") or ""
try:
    remain = int(
        (datetime.datetime.strptime(stop, "%Y-%m-%d %H:%M:%S") - now).total_seconds()
    )
except Exception:
    remain = None
if remain is None:
    m = re.search(
        r"deadline=([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2})",
        types,
    )
    if m:
        try:
            remain = int(
                (
                    datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S") - now
                ).total_seconds()
            )
        except Exception:
            remain = None
if remain is None:
    wt = fields.get("walltime", "0:0:0") or "0:0:0"
    if not str(wt).strip():
        msg = fields.get("message", "")
        mw = re.search(r"W=([0-9:]+)", msg)
        wt = mw.group(1) if mw else "12:0:0"
    parts = [int(x) for x in str(wt).split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    total = parts[0] * 3600 + parts[1] * 60 + parts[2]
    start = fields.get("startTime") or ""
    try:
        start_dt = datetime.datetime.strptime(start, "%Y-%m-%d %H:%M:%S")
        remain = total - int((now - start_dt).total_seconds())
    except Exception:
        remain = total
print(max(0, int(remain or 0)))
PY
"""

text = text[:start] + new + text[end:]
p.write_text(text)
print("patched", p)
