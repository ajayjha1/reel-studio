"""Unit tests for the pure logic: timeline math, beat slots, rules, JSON extraction."""
from editing import ai, rules
from editing.planner import _beat_slots, deep_merge


def test_beat_slots_land_on_beats():
    beats = [i * 0.5 for i in range(80)]
    m = {"beats": beats, "downbeats": beats[::4], "drop": 10.0, "duration": 40.0, "tempo": 120}
    st = {"clip": {"min": 0.9, "max": 2.5}, "order": "chronological", "beats_per_cut": 2}
    start, slots = _beat_slots(m, st, 12.0, __import__("random").Random(1))
    assert abs(sum(slots) - 12.0) < 1e-6
    t = 0.0
    for s in slots[:-1]:
        t += s
        assert min(abs(t + start - b) for b in beats) < 1e-6, f"cut at {t} is not on a beat"


def test_rules_parse():
    ov, args, done = rules.parse("Make it faster and warmer, 20 seconds, no captions, title: Hello World", "viral")
    assert ov["clip"]["max"] < 1.6 and ov["grade"]["tone"] == "warm" and ov["captions"]["enabled"] is False
    assert args["duration"] == 20 and args["title"] == "Hello World"
    assert rules.parse("xyzzy", "viral")[2] == []


def test_extract_json_handles_prose_fences_and_escapes():
    text = 'Sure!\n```json\n{"note": "a \\"quoted\\" } brace", "clips": [{"x": 1}]}\n```'
    d = ai.extract_json(text)
    assert d["clips"][0]["x"] == 1 and "brace" in d["note"]


def test_deep_merge():
    assert deep_merge({"a": {"b": 1, "c": 2}}, {"a": {"b": 3}}) == {"a": {"b": 3, "c": 2}}


def _fake_analysis():
    segs = []
    t = 0.0
    for i in range(30):  # 30 sentences of ~3s, sentence 12 is a strong hook
        text = "Nobody tells you the secret?" if i == 12 else "and then we went to the office"
        words = [{"start": t + k * 0.4, "end": t + k * 0.4 + 0.3, "text": w} for k, w in enumerate(text.split())]
        segs.append({"start": t, "end": words[-1]["end"], "text": text, "words": words})
        t = words[-1]["end"] + 0.5
    return {"file": "x.mp4", "energy": [0.5] * 2000, "energy_hop": 0.1, "transcript": {"segments": segs},
            "metadata": {"duration": t}}


def test_find_moments_non_overlapping_and_ranked():
    from editing.planner import find_moments
    ms = find_moments([_fake_analysis()], 15, 3)
    assert len(ms) == 3
    for a in ms:
        for b in ms:
            assert a is b or a["end"] <= b["start"] or b["end"] <= a["start"]
    assert ms[0]["score"] >= ms[1]["score"] >= ms[2]["score"]
    assert "secret" in ms[0]["text"]  # hook words win


def test_speaker_splits_snap_to_word_gaps():
    from editing.planner import _speaker_splits
    track = [[t / 4, 0.3 if t < 16 else 0.7, 0.4, 3] for t in range(40)]  # speaker switches at 4.0s
    words = [{"start": i * 0.5, "end": i * 0.5 + 0.35, "text": "w"} for i in range(20)]
    parts = _speaker_splits({"focus_track": track}, 0.0, 9.9, words)
    assert len(parts) == 2
    cut = parts[0][1]
    assert abs(cut - 4.0) < 0.6 and all(not (w["start"] < cut < w["end"]) for w in words)  # not mid-word
