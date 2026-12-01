"""Integration: analysis -> plan -> render -> QC -> approval gate -> final export, on synthetic media."""
import pytest

from analysis.analyze import analyze_file
from core.config import rel
from editing.planner import plan
from editing.timeline import normalize, validate
from orchestration import pipeline
from orchestration.project import Project
from quality_control import qc
from rendering.render import render


def test_analysis(media):
    a = analyze_file(media["action"])
    assert a["metadata"]["width"] == 640 and a["metadata"]["has_audio"]
    assert len(a["scenes"]) == 2 and abs(a["scenes"][1]["start"] - 3.0) < 0.5  # cut at 3s detected
    assert a["windows"] and all(0 <= w["motion"] <= 1 for w in a["windows"])
    assert (media["root"] / a["scenes"][0]["thumb"]).exists()
    v = analyze_file(media["vertical"])
    assert v["metadata"]["orientation"] == "vertical" and not v["metadata"]["has_audio"]


def test_timeline_normalize_math(media):
    a = analyze_file(media["action"])
    tl = {"style": "viral", "aspect": "9:16", "fps": 30, "captions": {"enabled": False, "preset": "bold"},
          "clips": [{"source": a["file"], "src_in": 0.5, "length": 1.0, "speed": 0.5,
                     "transition": {"type": "fade", "duration": 0.3}},
                    {"source": a["file"], "src_in": 3.2, "length": 1.5, "transition": {"type": "bogus"}}]}
    n = normalize(tl)
    c0, c1 = n["clips"]
    assert c0["render_duration"] == 1.3 and abs(c0["src_out"] - (0.5 + 1.3 * 0.5)) < 1e-3
    assert c1["start"] == 1.0 and c1["transition"]["type"] == "cut"  # last clip / invalid -> cut
    assert n["duration"] == 2.5 and validate(n) == []


@pytest.mark.parametrize("style", ["cinematic", "viral", "podcast"])
def test_plan_and_render(media, style, tmp_path):
    analyses = [analyze_file(media["action"]), analyze_file(media["vertical"])]
    tl = plan(analyses, style, 5, music=rel(media["music"]), title="Test")
    assert abs(tl["duration"] - 5) < 0.6 and tl["clips"]
    out = render(tl, tmp_path / f"{style}.mp4", "draft")
    report = qc.check(out, tl, "draft")
    assert report["passed"], report
    assert report["loudness_lufs"] is None or abs(report["loudness_lufs"] + 14) < 2.5


def test_approval_gate(media):
    p = Project.create("gate", [rel(media["action"])], "travel", 4, "1:1", "none")
    pipeline.generate(p)
    assert p.reload().data["status"] == "awaiting_approval"
    with pytest.raises(pipeline.ApprovalRequired):
        pipeline.export_final(p)
    pipeline.revise(p, "faster, cooler, no zoom")  # rule-based (AI disabled in tests)
    assert p.reload().data["current_version"] == 2 and p.data["approved_version"] is None
    pipeline.approve(p)
    pipeline.export_final(p)
    d = p.reload().data
    assert d["status"] == "exported" and (media["root"] / d["final"]["path"]).exists()
    assert d["final"]["qc"]["resolution"] == "1080x1080"
