"""docs/live-data-design.md의 근거를 재현한다. 구현이 아니며 저장소 파일을 바꾸지 않는다.

python -B docs/live-data-poc.py
"""
import copy
import json
import math
import re
import sys
import tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / ".claude/skills/dashboard-maker"
sys.path.insert(0, str(SKILL / "scripts"))

import check  # noqa: E402
import editor  # noqa: E402
import inventory  # noqa: E402
import parts  # noqa: E402
from htmldoc import Document, edit, read  # noqa: E402

SEMI = SKILL / "assets/semiconductor"


# ---------- 계산 규칙(레시피) 시험판 ----------
OPS = {"=": lambda a, b: a == b, "!=": lambda a, b: a != b}


def measure(rows, m):
    rows = [r for r in rows if all(OPS[op](r[c], v) for c, op, v in m.get("where", []))]
    if m["op"] == "ratio":
        num, den = measure(rows, m["num"]), measure(rows, m["den"])
        return None if num is None or not den else round(num / den * m.get("scale", 1), 10)
    values = [r[m["col"]] for r in rows if r[m["col"]] is not None]
    if m["op"] == "valid":
        return len(values)
    if m["op"] == "outside":
        return sum(not m["lower"] <= v <= m["upper"] for v in values)
    if not values:
        return None
    return math.fsum(values) if m["op"] == "sum" else values[-1]


def compute(tables, item):
    rows = [r for r in tables[item["table"]]
            if all(OPS[op](r[c], v) for c, op, v in item.get("where", []))]
    shape = item["shape"]
    if shape == "single":
        return {"value": measure(rows, item["measure"])}
    if shape == "points":
        return {"points": [{"x": r[item["x"]], "y": r[item["y"]]} for r in rows]}
    if shape == "events":
        return {"events": [{k: r[k] for k in ("start", "end", "label")} for r in rows]}
    keys = list(dict.fromkeys(r[item["by"]] for r in rows))
    if shape == "matrix":
        across = list(dict.fromkeys(r[item["across"]] for r in rows))
        return {"matrix": [[measure([r for r in rows if (r[item["by"]], r[item["across"]]) == (k, c)],
                                    item["measure"]) for c in across] for k in keys]}
    return {"series": [{"label": k, "value": measure([r for r in rows if r[item["by"]] == k],
                                                     item["measure"])} for k in keys]}


def semiconductor():
    cd, eq, yl = (json.loads(read(SEMI / t / "input.json")) for t in ("metrology", "equipment", "yield"))
    low, high = cd["spec_nm"]

    def total(col, **extra):
        return {"op": "sum", "col": col, **extra}

    by_time = {"table": "cd", "shape": "series", "by": "time", "measure": {"op": "last", "col": "cd"}}
    lot_yield = {"op": "ratio", "scale": 100, "num": total("passed"), "den": total("tested")}
    return {
        "metrology": ({"cd": [dict(time=t, cd=v, temp=c) for t, v, c in
                              zip(cd["time"], cd["cd_nm"], cd["temperature_c"])]}, {
            "main": {"table": "cd", "shape": "single",
                     "measure": {"op": "outside", "col": "cd", "lower": low, "upper": high}},
            "second": {"table": "cd", "shape": "single", "measure": {"op": "valid", "col": "cd"}},
            "feature": by_time, "comparison": by_time,
            "extra": {"table": "cd", "shape": "points", "x": "temp", "y": "cd"}}),
        "equipment": ({"state": [dict(e, minutes=e["end"] - e["start"]) for e in eq["events"]],
                       "alarm": [dict(type=k, n=v) for k, v in eq["alarms"].items()]}, {
            "main": {"table": "state", "shape": "single", "measure": {
                "op": "ratio", "scale": 100, "num": total("minutes", where=[["label", "=", "RUN"]]),
                "den": total("minutes")}},
            "second": {"table": "state", "shape": "single", "where": [["label", "!=", "RUN"]],
                       "measure": total("minutes")},
            "feature": {"table": "state", "shape": "events"},
            "comparison": {"table": "alarm", "shape": "series", "by": "type", "measure": total("n")},
            "extra": None}),  # 구간을 시간대별로 나눠야 해서 이 규칙으로는 만들 수 없다.
        "yield": ({"wafer": [dict(w=k, tested=v[0], passed=v[1]) for k, v in yl["tested_passed"].items()],
                   "bin": [dict(bin=k, n=v) for k, v in yl["fail_bins"].items()],
                   "zone": [dict(r=i, c=j, n=n) for i, row in enumerate(yl["w03_fail_counts"])
                            for j, n in enumerate(row)]}, {
            "main": {"table": "wafer", "shape": "single", "measure": lot_yield},
            "second": {"table": "bin", "shape": "single", "measure": total("n")},
            "feature": {"table": "zone", "shape": "matrix", "by": "r", "across": "c", "measure": total("n")},
            "comparison": {"table": "wafer", "shape": "series", "by": "w", "measure": lot_yield},
            "extra": {"table": "bin", "shape": "series", "by": "bin", "measure": total("n")}})}


def data(source, part_id):
    doc = Document(source)
    return parts.data(doc, doc.parts[part_id])


def change(source, part_id, mutate):
    values = copy.deepcopy(data(source, part_id)[1])
    mutate(values)
    return edit(source, "set_data", part_id, values=values)[0]


def set_noon(values):
    next(r for r in values["series"] if r["label"] == "12:00")["value"] = 50.5


def noon(source):
    return {"이탈 건수": data(source, "main")[0]["value"],
            "추세": data(source, "feature")[1]["series"][6]["value"],
            "표": data(source, "comparison")[1]["series"][6]["value"],
            "산점도": data(source, "extra")[1]["points"][6]["y"],
            "검사 지적": len(check.static(source))}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    metrology = read(SEMI / "metrology/1.html")
    print("[검토 1] 추세의 12:00만 51.2 → 50.5:", noon(change(metrology, "feature", set_noon)))

    month = {"unit": "건", "series": [{"label": f"12월 {d}일", "value": d} for d in range(1, 31)]}
    print("[검토 2] 30일 추세의 가로축:", re.findall(r"<span>(.*?)</span>", parts.DRAW["line"](month)),
          "/ 추천 근거의 최고 시점:",
          inventory.profile("series", month, "일별", parts.catalog())["stats"]["max_label"])

    sample = read(SKILL / "assets/sample/draft.html")
    fields = data(change(sample, "p2", lambda v: v.update(value=80)), "p2")[0]
    print("[검토 3] 가동률 94 → 80 뒤 카드:", fields["value"], "/", fields["delta"])

    idea = {"name": "n", "why": "w", "first": "feature", "type": "time",
            "evidence": [{"id": "feature", "op": "max", "requires": ["orderedTime"]}]}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "시안.ideas.json"
        path.write_text(json.dumps([idea] * 3), encoding="utf-8")
        print("[검토 4] HANDOFF 11절 형식의 evidence를 읽은 결과:", editor.read_ideas(path)[0].get("evidence"))

    cases = semiconductor()
    same = []
    for topic, (tables, items) in cases.items():
        plan = json.loads(read(SEMI / topic / "plan.json"))["data"]
        for key, item in items.items():
            expected = {k: v for k, v in plan[key]["sample"].items() if k != "x_unit"}
            same.append(item is not None and compute(tables, item) == expected)
    print(f"[설계] 원본 표에서 다시 계산해 기존 값과 일치: {sum(same)}/{len(same)}")

    tables, items = cases["metrology"]
    next(r for r in tables["cd"] if r["time"] == "12:00")["cd"] = 50.5
    source = metrology
    for key, item in items.items():
        source = change(source, key, lambda v, item=item: v.update(compute(tables, item)))
    print("[설계] 원본 표의 같은 칸을 고치면:", noon(source))


if __name__ == "__main__":
    main()
