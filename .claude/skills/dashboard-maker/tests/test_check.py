import json

import pytest

import check
import drafts
from htmldoc import Document, read, splice, with_attrs
from test_browser import page
from test_project import PLAN


@pytest.fixture
def source():
    plan = json.loads(read(PLAN))
    return drafts.draft_page(plan, plan["drafts"][0])


def add_style(source, css):
    return source.replace("</head>", "<style>" + css + "</style></head>")


def attributes(source, **attrs):
    node = Document(source).parts["uptime"]
    return splice(source, [(node.start, node.body, with_attrs(source[node.start:node.body], attrs))])


@pytest.mark.parametrize("rule,bad,good", [
    ("emoji", "<p>🚨 주의</p>", "<p>주의</p>"),
    ("external", '<img src="https://example.invalid/chart.png">', '<img src="data:image/png;base64,AA==">'),
    ("external", '<style>p { background-image:url(/asset.svg) }</style>', '<style>svg {fill: url(#local) }</style>'),
    ("external", '<script>fetch("https://example.invalid")</script>', '<script type="application/json">{"example":"fetch"}</script>'),
    ("gradient", '<p style="background:linear-gradient(red,blue)">가동률</p>', '<p style="background:#eee">가동률</p>'),
    ("gradient", '<p style="background:linear-gradient(red,blue);background-clip:text">가동률</p>', '<p style="color:#222">가동률</p>'),
    ("shadow", '<p style="box-shadow:0 0 14px #f06">글</p>', '<p style="box-shadow:0 4px 12px #333">글</p>'),
    ("shadow", '<p style="text-shadow:0 0 10px #fff">글</p>', '<p style="border:1px solid #ddd">글</p>'),
    ("uppercase", '<p style="letter-spacing:.1em">MACHINE STATUS</p>', '<p style="letter-spacing:.1em">Machine status</p>'),
    ("grid", '<p style="padding:12px 13px">현황</p>', '<p style="padding:12px 16px">현황</p>'),
    ("accent", '<style>button{color:#ff0066} a{color:#00ff33}</style>', '<style>button{color:var(--dm-accent)} a{color:var(--dm-accent)}</style>'),
    ("animation", '<p style="animation:pulse 1s infinite">가동</p>', '<p style="animation:appear 150ms ease-out">가동</p>'),
])
def test_static_bad_and_good(source, rule, bad, good):
    checked = lambda insert: {item["rule"] for item in check.static(source.replace("</main>", insert + "</main>"))}
    assert rule in checked(bad)
    assert rule not in checked(good)


@pytest.mark.parametrize("rule,alter", [
    ("keep-all", lambda s: s.replace("keep-all", "normal")),
    ("unit", lambda s: attributes(s, **{"data-values": '{"value": 94, "unit": ""}'})),
    ("asof", lambda s: s.replace("12월 16일 09:00", "이번 주")),
    ("fake", lambda s: s.replace("가짜 데이터", "자료 예시")),
    ("duplicate", lambda s: attributes(s, **{"data-part-id": "title"})),
    ("contract", lambda s: attributes(s, **{"data-variant": "unknown"})),
])
def test_contract_bad_and_good(source, rule, alter):
    assert rule in {item["rule"] for item in check.static(alter(source))}
    assert rule not in {item["rule"] for item in check.static(source)}


@pytest.mark.parametrize("rule,css,html", [
    ("overflow", ".bad {width:1600px}", "<p class='bad'>가로 초과</p>"),
    ("clip", ".bad {height:8px;overflow:hidden}", "<p class='bad'>잘려서 안 보이는 한 줄</p>"),
    ("overlap", ".pair {position:relative} .bad {position:absolute;left:0;top:0}", "<div class='pair'><p class='bad'>같은 자리</p><p>같은 자리</p></div>"),
    ("contrast", ".bad {color:#aaa;background:#bbb}", "<p class='bad'>낮은 대비</p>"),
    ("touch", ".bad {width:12px;height:12px;padding:0}", "<button class='bad' aria-label='작은 버튼'></button>"),
])
def test_render_bad_and_good(source, rule, css, html):
    source_bad = add_style(source, css).replace("</main>", html + "</main>")
    bad, skipped = check.render_checks(source_bad)
    if skipped:
        pytest.skip(skipped)
    good, skipped = check.render_checks(source)
    assert not skipped
    assert rule in {item["rule"] for item in bad}
    assert rule not in {item["rule"] for item in good}


def test_direct_override_downgrades_local_finding(source):
    source = attributes(source, style="padding:13px", **{"data-user-choice": "true"})
    [item] = [i for i in check.static(source) if i["rule"] == "grid"]
    assert item["level"] == "확인해 보세요"
    assert "직접 고른 부품" in item["message"]



@pytest.mark.parametrize("field,content,rule", [
    ("unit", "&nbsp;<!-- % -->", "unit"),
    ("unit", "<span hidden>%</span>", "unit"),
    ("asof", "", "asof"),
    ("asof", '가짜 데이터 · <span style="display:none">12월 16일 09:00</span>', "asof"),
    ("asof", '12월 16일 09:00 <template>가짜 데이터</template>', "fake"),
])
def test_data_labels_need_visible_text(source, field, content, rule):
    doc = Document(source)
    part = doc.parts["uptime"]
    label = doc.own_fields(part)[field]
    after = splice(source, [(label.body, label.close, content)])
    if field == "unit":
        meta = doc.own_fields(part)["asof"]
        source, after = (s.replace(source[meta.body:meta.close], "가짜 데이터 · 기준 12월 16일 09:00", 1)
                         for s in (source, after))
    assert rule in {f["rule"] for f in check.static(after) if f["part"] == part.name}
    assert rule not in {f["rule"] for f in check.static(source) if f["part"] == part.name}


def test_unitless_value_explicit_in_data(source):
    source = attributes(source, **{"data-values": '{"value":94,"unit":"단위 없음"}'})
    doc = Document(source)
    part = doc.parts["uptime"]
    fields = doc.own_fields(part)
    source = splice(source, [(fields["unit"].body, fields["unit"].close, ""),
                             (fields["asof"].body, fields["asof"].close, "가짜 데이터 · 12월 16일 09:00")])
    assert not check.static(source)


@pytest.mark.parametrize("prop", ["background", "color", "border-left", "fill", "stroke"])
@pytest.mark.parametrize("stylesheet", [False, True])
def test_secondary_accent_on_children(source, prop, stylesheet):
    markup = '<svg><path id="accent-probe" d="M0 0" {style}/></svg>' if prop in ("fill", "stroke") else '<p id="accent-probe" {style}>값</p>'
    target = Document(source).parts["uptime"]
    def checked(value):
        css = f"{prop}:{value}"
        child = markup.format(style="" if stylesheet else f'style="{css}"')
        draft = splice(source, [(target.close, target.close, child)])
        if stylesheet:
            draft = add_style(draft, f"#accent-probe {{{css}}}")
        return [item for item in check.static(draft) if item["rule"] == "accent"]
    for second_accent in ("#e40084", "rgb(228 0 132)", "hsl(325 100% 45%)", "rebeccapurple"):
        assert checked(second_accent)
    for allowed in ("#444", "var(--dm-accent)", "var(--dm-good,#00a354)"):
        assert not checked(allowed)


def test_status_and_chart_colors_are_allowed(source):
    markup = ('<p data-status="warning" style="color:#e68200">주의</p>'
              '<p class="status-error" style="border:1px solid #dd2544">오류</p>'
              '<svg class="dm-chart"><path class="dm-series-2" style="fill:#e40084"/></svg>')
    assert not {i["rule"] for i in check.static(source.replace("</main>", markup + "</main>"))}


def test_child_word_break_override_is_reported(source):
    part = Document(source).parts["uptime"]
    def rules(value):
        child = f'<span style="word-break:{value}">가동 상태</span>'
        return {i["rule"] for i in check.static(splice(source, [(part.close, part.close, child)]))}
    assert "keep-all" in rules("break-all")
    assert "keep-all" not in rules("keep-all")


def test_duplicate_message_mentions_problem_and_id_once(source):
    [duplicate] = check.static(attributes(source, **{"data-part-id": "title"}))
    assert duplicate["message"].count("부품 번호가 겹쳐요") == 1
    assert duplicate["message"].count("title") == 1
    assert not check.static(source)


@pytest.mark.parametrize("width", [390, 1360])
def test_comfort_alert_keeps_value_and_spaced_unit_together(page, width):
    import parts
    page.set_viewport_size({"width": width, "height": 900})
    style = read(parts.ASSETS / "parts.css")
    alert = parts.render("alert-list", "comfort", part_id="alert", name="알림", slot="중앙",
                         style="", fields={}, values={"unit": "단위 남음",
                         "series": [{"label": "여러 단어가 있는 알림 항목", "value": 5},
                                    {"label": "짧은 항목", "value": 7}]})
    page.set_content(f'<style>{style}</style><main style="width:230px">{alert}</main>')
    assert page.locator("li strong").all_text_contents() == ["5 단위 남음", "7 단위 남음"]
    assert page.locator("li strong").evaluate_all("""nodes => nodes.map(node => {
      const range = document.createRange();
      range.selectNodeContents(node);
      return range.getClientRects().length;
    })""") == [1, 1]


def test_rendered_metadata_hidden_by_stylesheet(source):
    part = Document(source).parts["uptime"]
    draft = add_style(source, '[data-part-id=uptime] [data-field=asof] {display:none}')
    assert not check.static(draft)
    bad, skipped = check.render_checks(draft)
    if skipped:
        pytest.skip(skipped)
    assert {i["rule"] for i in bad if i["part"] == part.name} >= {"asof", "fake"}
    good, skipped = check.render_checks(source)
    assert not skipped
    assert not good
