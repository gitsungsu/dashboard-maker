"""Regression cases using only the synthetic inputs shipped with the skill."""
import json
from pathlib import Path

import pytest

import drafts
import inventory
import parts
import spec
from htmldoc import Document, read

ROOT = Path(__file__).resolve().parents[1] / "assets" / "semiconductor"
CASES = {
    "equipment": ("target", "single", "events", "alerts", "time"),
    "yield": ("single", "single", "matrix", "categories", "categories"),
    "metrology": ("single", "single", "time", "time", "points"),
}


def load(case, name):
    return json.loads(read(ROOT / case / (name + ".json")))


@pytest.mark.parametrize("case", CASES)
def test_drafts(case):
    plan = drafts.validate(load(case, "plan"))
    expected = dict(zip(("main", "second", "feature", "comparison", "extra"), CASES[case]))
    for n, design in enumerate(plan["drafts"], 1):
        path = ROOT / case / f"{n}.html"
        source = read(path)
        doc = Document(source)
        items = inventory.inventory(doc)
        assert {k: v["type"] for k, v in items.items()} == expected
        assert all(v["sample"] and v["suggestions"] for v in items.values())
        rebuilt = spec.rebuild(spec.collect(path, source))
        assert spec.signature(rebuilt) == spec.signature(source)
        for other in (Document(rebuilt), Document(drafts.draft_page(plan, design))):
            for key in expected:
                assert parts.data(doc, doc.parts[key]) == parts.data(other, other.parts[key])
        for key, item in plan["data"].items():
            assert parts.data(doc, doc.parts[key])[1] == drafts.values_for(key, item)
        if case == "metrology":
            for key in ("feature", "comparison", "extra"):
                assert (items[key]["missing"], items[key]["count"]) == (1, 8)


def inputs(case):
    raw = load(case, "input")
    assert raw["synthetic"]
    return raw, {k: v["sample"] for k, v in load(case, "plan")["data"].items()}


def test_shift_minutes_and_zero_run():
    raw, data = inputs("equipment")
    events = raw["events"]
    assert events == data["feature"]["events"]
    assert events[0]["start"] == 0 and events[-1]["end"] == raw["shift_minutes"]
    assert all(a["end"] == b["start"] for a, b in zip(events, events[1:]))
    run = [sum(max(0, min(e["end"], t+60) - max(e["start"], t))
               for e in events if e["label"] == "RUN") for t in range(0, raw["shift_minutes"], 60)]
    assert run == [row["value"] for row in data["extra"]["series"]]
    assert run[4] == 0 and 100 * sum(run) / raw["shift_minutes"] == data["main"]["value"] == 81.25
    assert raw["shift_minutes"] - sum(run) == data["second"]["value"] == 90
    assert raw["alarms"] == {r["label"]: r["value"] for r in data["comparison"]["series"]}
    assert load("equipment", "plan")["data"]["main"]["target"] == raw["target_pct"]


def test_lot_denominators_and_bins():
    raw, data = inputs("yield")
    wafers = raw["tested_passed"]
    tested, passed = map(sum, zip(*wafers.values()))
    assert 100 * passed / tested == data["main"]["value"] == 96.15
    rates = {w: 100 * p / n for w, (n, p) in wafers.items()}
    assert rates == {r["label"]: r["value"] for r in data["comparison"]["series"]}
    assert sum(rates.values()) / len(rates) == 95.75
    assert raw["fail_bins"] == {r["label"]: r["value"] for r in data["extra"]["series"]}
    assert sum(raw["fail_bins"].values()) == tested - passed == data["second"]["value"] == 77
    n, p = wafers["W03"]
    assert raw["w03_fail_counts"] == data["feature"]["matrix"]
    assert sum(map(sum, raw["w03_fail_counts"])) == n - p == 40


def test_spec_excursions_exclude_missing():
    raw, data = inputs("metrology")
    lo, hi = raw["spec_nm"]
    limits = load("metrology", "plan")["data"]["feature"]["limits"]
    assert (lo, hi) == (limits["lower"], limits["upper"])
    valid = [x for x in raw["cd_nm"] if x is not None]
    assert len(valid) == data["second"]["value"] == 7
    assert sum(not lo <= x <= hi for x in valid) == data["main"]["value"] == 1
    series = [dict(label=t, value=v) for t, v in zip(raw["time"], raw["cd_nm"])]
    assert data["feature"]["series"] == data["comparison"]["series"] == series
    assert data["extra"]["points"] == [dict(x=x, y=y) for x, y in zip(raw["temperature_c"], raw["cd_nm"])]


@pytest.mark.parametrize("unit", ["nm", "µm", "μm", "um", "Å"])
def test_visible_film_thickness(unit):
    rows = [["06:00", "0 " + unit], ["07:00", "—"], ["08:00", "50.1 " + unit]]
    item = inventory.visible(dict(rows=rows), parts.catalog())
    assert (item["type"], item["unit"], item["missing"]) == ("time", unit, 1)
    assert item["suggestions"][0]["kind"] == "trend"


@pytest.mark.parametrize("header,a,b", [
    ("CD", "51 nm", "0.051 µm"), ("CD (µm)", "51 nm", "52 nm"), ("CD", "51 nm", "52")
])
def test_ambiguous_units_keep_table(header, a, b):
    item = inventory.visible(dict(headers=["시각", header], rows=[["06:00", a], ["07:00", b]]),
                             parts.catalog())
    assert [s["kind"] for s in item["suggestions"]] == ["table"]


def test_no_invented_target_or_trend():
    catalog = parts.catalog()
    assert inventory.profile("single", {"value": 81.25}, "", catalog)["type"] == "single"
    empty = inventory.profile("series", {"series": [{"label": "12:00", "value": None}]}, "", catalog)
    assert empty["missing"] == 1 and not empty["suggestions"]
