"""Tests of scripts/fig.py.  `pytest` from the repository's top folder."""
import importlib.util
import shutil
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("fig", Path(__file__).resolve().parent.parent / "scripts" / "fig.py")
fig = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fig)

DIAGRAM = """<diagram dimensions="(120,80)" margins="(0,0,0,0)">
  <coordinates bbox="(0,0,120,80)">
    <line at="d" endpoints="((10,40),(110,40))" thickness="2" dash="10 10"/>
  </coordinates>
  <annotations>
    <annotation ref="figure" text="A dashed line.">
      <annotation ref="d" text="The dashed line."/>
    </annotation>
  </annotations>
</diagram>
"""


def test_runs_and_match():
    np = pytest.importorskip("numpy")
    line = np.array([0, 1, 1, 0, 0, 1, 0, 0, 0, 0, 1, 1, 1, 1], dtype=bool)
    assert fig.runs(line) == [(1.5, 2), (5.0, 1), (11.5, 4)]
    a = np.zeros((20, 20), dtype=bool)
    b = np.zeros((20, 20), dtype=bool)
    a[10, 2:18] = True
    b[12, 2:18] = True                 # two pixels off
    assert fig.match(a, b, 3) == {"scan_ink_matched": 1.0, "redraw_ink_matched": 1.0}
    assert fig.match(a, b, 1)["scan_ink_matched"] == 0.0


def test_frame_lines():
    np = pytest.importorskip("numpy")
    frame = np.zeros((40, 40), dtype=bool)
    frame[:, 39] = True                # the edge of the cut
    frame[20, 5:30] = True
    assert fig.frame_lines(frame)[:, 39].all() and not fig.frame_lines(frame)[20, 10]


def test_wrapped_diagram_is_what_pretext_reads():
    w = fig.wrapped('<?xml version="1.0"?>\n' + DIAGRAM, "x-diagram")
    assert w.startswith('<prefigure xmlns="https://prefigure.org" label="x-diagram">\n<diagram')


def _walk(annotations):
    return fig.walk_annotations(fig.parse_diagram(
        '<diagram><coordinates><line at="l"/><line at="m"/><point at="P"/><label at="lab-P"/></coordinates>'
        f"<annotations>{annotations}</annotations></diagram>"))


def _a(ref, text="", inside=""):
    return f'<annotation ref="{ref}"' + (f' text="{text}"' if text else "") + f">{inside}</annotation>"


def test_annotations_are_walked_as_the_reader_meets_them():
    w = _walk(_a("figure", "Two lines.", _a("l", "Line l.", _a("P", "P, on l.", _a("lab-P"))) + _a("m", "Line m.", _a("P", "P, on m."))))
    assert not w["errors"] and not w["warnings"]
    assert w["lines"] == ["- [figure] Two lines.", "  - [l] Line l.", "    - [P + lab-P] P, on l.",
                          "  - [m] Line m.", "    - [P] P, on m."]
    assert (w["stops"], w["farthest"]) == (5, 3)


def test_a_repeated_annotation_with_a_label_is_an_error():
    """diagcess keeps such an annotation by its name alone, so its first place vanishes."""
    p = _a("P", "P.", _a("lab-P"))
    w = _walk(_a("figure", "Two lines.", _a("l", "Line l.", p) + _a("m", "Line m.", p)))
    assert len(w["errors"]) == 1 and "2 times" in w["errors"][0]


def test_silent_groups_label_stops_and_long_levels():
    assert "no text" in _walk(_a("figure", "F.", _a("g", "", _a("l", "Line l."))))["errors"][0]
    assert "twice" in _walk(_a("figure", "F.", _a("l", "L.") + _a("l", "L.")))["errors"][0]
    assert "stop of its own" in _walk(_a("figure", "F.", _a("lab-P", "Label P.")))["warnings"][0]
    assert "one level" in _walk(_a("figure", "F.", "".join(_a(f"x{i}", "X.") for i in range(11))))["warnings"][0]
    assert "words" in _walk(_a("figure", "word " * 61))["warnings"][0]


def test_the_short_form_of_the_top_annotation():
    w = fig.walk_annotations(fig.parse_diagram(
        '<diagram><annotations text="A line."><annotation ref="l" text="Line l."/></annotations></diagram>'))
    assert w["stops"] == 2 and not w["errors"]


def test_drawing_of_ignores_annotations_and_names_only():
    named = DIAGRAM.replace("The dashed line.", "Something else.").replace('at="d" ', 'at="e" ')
    assert fig.drawing_of(named) == fig.drawing_of(DIAGRAM)
    assert fig.drawing_of(DIAGRAM.replace("110,40", "111,40")) != fig.drawing_of(DIAGRAM)


def test_render_svg_draws_dashes(tmp_path):
    """MuPDF drew every dashed line solid, and reviewers flagged it as the diagram's fault."""
    pytest.importorskip("numpy")
    pytest.importorskip("PIL")
    if fig.svg_renderer() == "mupdf":
        pytest.skip("no rsvg-convert or resvg-py here")
    svg = tmp_path / "d.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="50">'
                   '<line x1="0" y1="25" x2="200" y2="25" stroke="black" stroke-width="3" '
                   'stroke-dasharray="20 20"/></svg>')
    row = fig.render_svg(str(svg), 200, 50)[25] < fig.INK
    assert row[5:15].all() and not row[25:35].any()


def _png(tmp_path):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (120, 80), "white")
    ImageDraw.Draw(img).line((10, 40, 110, 40), fill=(180, 180, 180), width=2)   # a pale grey line
    img.save(tmp_path / "fig.png")
    return tmp_path / "fig.png"


def test_init_on_an_image(tmp_path):
    pytest.importorskip("numpy")
    pytest.importorskip("PIL")
    fig.main(["init", str(_png(tmp_path)), str(tmp_path / "work")])
    s = fig.load(str(tmp_path / "work" / ".fig.json"))
    assert fig.size_units(s) == (120, 80)
    ink = fig.scan_ink(s, fig.render_source(s, fig.SHOW))
    assert ink[:, 100].any()                       # grey 180 counts as ink
    assert (tmp_path / "work" / "fig").stat().st_mode & 0o111


def test_init_on_a_pdf(tmp_path):
    pytest.importorskip("numpy")
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    page = doc.new_page(width=120 * 72 / 300, height=80 * 72 / 300)
    page.insert_image(page.rect, filename=str(_png(tmp_path)))
    doc.save(tmp_path / "crop.pdf")
    fig.main(["init", str(tmp_path / "crop.pdf"), str(tmp_path / "work")])
    s = fig.load(str(tmp_path / "work" / ".fig.json"))
    assert fig.size_units(s) == (120, 80)


def test_build_lays_the_diagram_over_the_figure(tmp_path):
    pytest.importorskip("numpy")
    pytest.importorskip("PIL")
    if not shutil.which("prefig") or fig.svg_renderer() == "mupdf":
        pytest.skip("needs PreFigure and librsvg")
    fig.main(["init", str(_png(tmp_path)), str(tmp_path / "work")])
    (tmp_path / "work" / "diagram.xml").write_text(DIAGRAM)
    s = fig.load(str(tmp_path / "work" / ".fig.json"))
    res = fig.build(s)
    assert res["ok"], res["errors"]
    m = fig.compare(s, res["svg"])
    assert m["redraw_ink_matched"] > 0.9           # the dashes lie on the line
    assert (tmp_path / "work" / "compare.png").exists()


def test_build_refuses_wrong_dimensions(tmp_path):
    pytest.importorskip("PIL")
    fig.main(["init", str(_png(tmp_path)), str(tmp_path / "work")])
    (tmp_path / "work" / "diagram.xml").write_text(DIAGRAM.replace("(120,80)", "(100,80)", 1))
    res = fig.build(fig.load(str(tmp_path / "work" / ".fig.json")))
    assert not res["ok"] and "dimensions" in res["errors"][0]
