import csv, shutil, sys
from pathlib import Path

run_dir = Path(sys.argv[1])
bucket = float(sys.argv[2]) if len(sys.argv) > 2 else 5.0
rp = run_dir / "resource_profile"
out = rp / "end_to_end_samples.csv"

owned = {p.parent.name for p in rp.glob("*/samples.csv")}   # phases the profiler covers
print("profiler owns:", ", ".join(sorted(owned)))

header, rows = None, []
sources = []
if out.exists():
    bak = rp / "end_to_end_samples.original.csv"
    if not bak.exists():
        shutil.copy(out, bak)
    sources.append((bak, 0.0, owned))      # monitor: skip phases the profiler owns
sources += [(p, bucket, set()) for p in sorted(rp.glob("*/samples.csv"))]

for path, b, skip in sources:
    with open(path) as fh:
        r = csv.reader(fh)
        h = next(r)
        if header is None:
            header = h
        elif h != header:
            print(f"SKIP (columns differ): {path}")
            continue
        last = {}
        for row in r:
            if row[1] in skip:
                continue
            if b:
                t, phase = float(row[0]), row[1]
                if phase in last and t - last[phase] < b:
                    continue
                last[phase] = t
            rows.append(row)

rows.sort(key=lambda r: float(r[0]))

with open(out, "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(header)
    w.writerows(rows)

counts = {}
for row in rows:
    counts[row[1]] = counts.get(row[1], 0) + 1
print(f"{out}: {len(rows)} rows")
for p, n in counts.items():
    print(f"  {p:34}{n:7}")