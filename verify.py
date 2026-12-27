"""Reproduce the published measurements from local files, with no board or package."""
from pathlib import Path
import argparse
import csv
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT / "host"))
from metrics import read_log, status, static
from verify_replay import read_csv, require, check_tilt

# Transport before power-off: UART, SWD memory snapshot, UART, respectively.
PAIRS = [
    ("223953", "224653", "223536", "224550"),
    ("230456", "231007", None, "230936"),
    ("175529", "175858", "175529", "175858"),
]


def path(hhmmss, ext):
    matches = list(DATA.glob(f"202612??_{hhmmss}_*.{ext}"))
    require(len(matches) == 1, (hhmmss, ext))
    return matches[0]


def uart(hhmmss, expected):
    lines = [s.split()[-1] for s in path(hhmmss, "txt").read_text("ascii").splitlines() if s]
    require(lines.count("BEGIN,FLASH,300,200") == 1, "Missing or ambiguous replay")
    start = lines.index("BEGIN,FLASH,300,200")
    frames = ["F," + ",".join(map(str, row)) for row in expected]
    require(lines[start+1:start+302] == frames + ["END,300"], hhmmss)
    if hhmmss in ("223536", "175529"):
        require("SAVE,OK" in lines[:start], "No successful save")
    if hhmmss == "175858":
        require(not any(s.startswith("SAVE,") for s in lines), "Unexpected new record")
    if hhmmss == "230936":
        require(lines.count("ERR,IMU_READ") == 1, "Review incident note")
        require(lines[start-1] == "TILT,-80", "Unexpected reference")
        return int(lines[start-1].split(",")[1])
    return None


def events():
    items = []
    for i, (pre, post, first, last) in enumerate(PAIRS, 1):
        a, b = path(pre, "csv"), path(post, "csv")
        rows = read_csv(b)
        require(a.read_bytes() == b.read_bytes() and rows == read_csv(a), b.name)
        if first:
            uart(first, rows)
        base = uart(last, rows)
        if i == 2:
            edge, yz = check_tilt(rows, base)
            require(rows[200][-1] == -3545 and round(edge, 2) == 30.14
                    and round(yz, 3) == 0.838, "Check automatic event annotations")
            print(f"  #180..200: min |delta| = {edge:.2f} deg, min YZ = {yz:.3f} g")
        if i == 3:
            require(all(y*y + z*z < 8192**2 for _, y, z, *_ in rows), "Review YZ limit")
        require(rows[200][-1] == (-238, -3545, -1720)[i-1], "Trigger label")
        print(f"Event {i}: 300/300 frames match, roll[200] = {rows[200][-1]/100:.2f} deg")
        items.append(dict(rows=rows, base=base, files=[a.name, b.name],
                          csv=b.read_bytes().decode("utf-8-sig"),
                          sha=hashlib.sha256(b.read_bytes()).hexdigest()))
    return items


def stationary(hhmmss, n):
    samples = [status(t, s) for t, s in read_log(path(hhmmss, "txt"))]
    result = static(samples)
    require(len(samples) == n and result["span_s"] >= n/2-1, hhmmss)
    result["rows"] = [[p.t, p.acc, p.roll] for p in samples]
    return result


def poses():
    for src in sorted(DATA.glob("*_pose_*.txt")):
        selected = [status(t, s) for t, s in read_log(src) if s.startswith("S,")][10:70]
        with src.with_suffix(".csv").open(encoding="utf-8-sig", newline="") as f:
            saved = list(csv.DictReader(f))
        require(len(selected) == len(saved) == 60, src.name)
        for p, r in zip(selected, saved):
            require((p.t, p.acc, p.roll, p.count, p.state, p.who, p.flash) ==
                    (float(r["host_s"]), float(r["acc_deg"]), float(r["roll_deg"]),
                     int(r["stored"]), r["state"], r["imu_id"], r["flash_id"]), src.name)
        stats = static(selected)
        a, b = stats["acc"], stats["roll"]
        ok = (max(abs(v[k]) for v in (a, b) for k in ("low","high")) <= 80
              and a["span"] <= 3 and b["span"] <= 1)
        print(f"Pose {src.name[9:15]}: mean {b['mean']:.4f}, SD {b['sd']:.4f} deg",
              "(within limits)" if ok else "(excluded)")


def timing():
    with (DATA/"20261227_BXB2_TIM3.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["run"] == "soak"]
    def col(k):
        return [int(r[k]) for r in rows]
    require(col("window") == list(range(1, 15)) and col("interval_count") == [500]*14, "windows")
    result = dict(n=sum(col("interval_count")), lo=min(col("min_us")), hi=max(col("max_us")))
    require(result == dict(n=7000, lo=9992, hi=10008), "TIM3")
    late, read = max(col("late_max_us")), max(col("read_max_us"))
    require((late, read) == (27, 5928), "PERF maxima")
    print(f"TIM3: {result['n']} intervals, {result['lo']}..{result['hi']} us,"
          f" mean {sum(col('sum_us'))/result['n']:.4f} us, max late/read {late}/{read} us")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true", help="regenerate the offline viewer")
    args = parser.parse_args()
    items = events()
    watch = stationary("142500", 360)
    still = stationary("145628", 600)
    require(round(still["sd_drop"], 1) == 70.2 and round(still["delta"], 3) == -1.105, "SD")
    print(f"600 READY messages: SD {still['acc']['sd']:.4f} -> {still['roll']['sd']:.4f} deg,"
          f" reduction {still['sd_drop']:.1f}%, mean difference {still['delta']:.3f} deg")
    require(len(list(DATA.glob("*_pose_*.txt"))) == 5, "Pose logs")
    poses()
    payload = dict(items=items, watch=dict(total=watch["count"], ready=watch["count"], err=0),
                   still=still, clock=timing(), third=items[2]["sha"])
    demo = ROOT / "demo"
    template = (demo/"viewer.template").read_text(encoding="utf8")
    require(template.count("@@DATA@@") == 1, "Viewer template")
    obj = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    html = template.replace("@@DATA@@", obj.replace("<", "\\u003c"))
    out = demo/"Relecture_STM32.html"
    if args.rebuild:
        out.write_bytes(html.encode("utf8"))
    require(out.read_text(encoding="utf8") == html, "Stale viewer. Review data before --rebuild.")
    print("OK: measurements and offline viewer agree.")


if __name__ == "__main__":
    main()
