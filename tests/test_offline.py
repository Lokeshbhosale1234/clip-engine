"""Offline tests: no network, no secrets. Run: python -m pytest -q tests"""
import subprocess

from ce import pick, render, source
from ce.config import OUT

VTT = """WEBVTT

00:00:00.000 --> 00:00:02.000
most traders lose money

00:00:02.000 --> 00:00:04.000
most traders lose money
because they <c>never</c> wait

00:00:04.000 --> 00:00:30.000
patience is the whole edge in this market
"""


def test_parse_vtt_dedupes_rolling_lines():
    cues = source.parse_vtt(VTT)
    assert [c["text"] for c in cues] == ["most traders lose money", "because they never wait",
                                         "patience is the whole edge in this market"]
    assert cues[1]["start"] == 2.0


def test_validate_moments():
    ms = [{"start": 0, "end": 30, "hook": "h", "title": "t"},
          {"start": 10, "end": 40},                       # overlaps first
          {"start": 50, "end": 55},                       # too short
          {"start": 100, "end": 200, "hook": "long"}]     # trimmed to max
    good = pick.validate(ms, 300, 20, 58)
    assert [(g["start"], g["end"]) for g in good] == [(0, 30), (100, 158)]


def test_ass_highlights_current_word():
    words = [{"start": 0.0, "end": 0.5, "word": "buy"}, {"start": 0.5, "end": 1.0, "word": "low"}]
    ass = render.build_ass(words, "the edge", 2.0)
    assert "THE EDGE" in ass and ass.count("Style: Cap") == 1
    assert "{\\c&H0000E5FF&}BUY" in ass and "{\\c&H0000E5FF&}LOW" in ass


def test_render_end_to_end():
    src = OUT / "test_src.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=440", "-t", "4", "-shortest",
                    "-c:v", "libx264", "-c:a", "aac", str(src)], check=True)
    words = render.words_from_cues(source.parse_vtt(VTT), 0, 4)
    out = render.render(src, words, "Patience wins", "test_clip")
    assert out.exists() and out.stat().st_size < render.MAX_BYTES
    dims = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                           "stream=width,height", "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.strip()
    assert dims == "1080,1920"
    assert 3.5 < render.probe_duration(out) < 4.5


def test_brand_spelling_fixed_in_captions():
    words = [{"start": 0, "end": .3, "word": "the"}, {"start": .3, "end": .6, "word": "Boxable"},
             {"start": .6, "end": .8, "word": "box"}, {"start": .8, "end": 1, "word": "able,"}]
    assert [w["word"] for w in render.fix_brand(words)] == ["the", "BOXABL", "BOXABL"]


def test_banned_moments_dropped():
    cues = [{"start": 0, "end": 10, "text": "this foldable home is amazing"},
            {"start": 30, "end": 40, "text": "should you buy boxabl stock"},
            {"start": 60, "end": 70, "text": "kanye walked in"}]
    banned = ["kanye", " ye ", "stock", " ipo"]
    assert not pick.mentions_banned(cues, {"start": 0, "end": 25}, banned)
    assert pick.mentions_banned(cues, {"start": 25, "end": 50}, banned)
    assert pick.mentions_banned(cues, {"start": 55, "end": 80}, banned)
    assert not pick.mentions_banned([{"start": 0, "end": 5, "text": "say goodbye to rent"}], {"start": 0, "end": 5}, banned)


def test_curiosity_beats_replace_each_other():
    beats = [{"at": 0.0, "text": "Elon lives in this?"}, {"at": 3.0, "text": "It costs less than a truck"}]
    ass = render.build_ass([], beats, 6.0)
    assert "0:00:00.00,0:00:03.00,Hook,,0,0,0,,ELON LIVES IN THIS?" in ass
    assert "0:00:03.00,0:00:06.00,Hook,,0,0,0,,IT COSTS LESS THAN A TRUCK" in ass


def test_beats_kept_and_clamped():
    good = pick.validate([{"start": 0, "end": 30, "beats": [{"at": 0, "text": "a"}, {"at": 40, "text": "late"},
                                                             {"at": 12, "text": "b"}]}], 100, 20, 58)
    assert [b["text"] for b in good[0]["beats"]] == ["a", "b"]


def test_tighten_drops_fillers_and_long_gaps():
    words = [{"start": 0.0, "end": 0.4, "word": "This"}, {"start": 0.45, "end": 0.8, "word": "house"},
             {"start": 0.9, "end": 1.1, "word": "um"}, {"start": 3.0, "end": 3.4, "word": "folds"}]
    segs = render.keep_segments(words, 4.0)
    assert len(segs) == 2 and segs[0][1] < 1.0 and segs[1][0] > 2.5
    new = render.remap_words(words, segs)
    assert [w["word"] for w in new] == ["This", "house", "folds"]
    assert new[2]["start"] < 1.5


def test_tighten_end_to_end():
    import subprocess
    src = OUT / "tight_src.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=440", "-t", "5", "-shortest",
                    "-c:v", "libx264", "-c:a", "aac", str(src)], check=True)
    words = [{"start": 0.1, "end": 1.0, "word": "one"}, {"start": 3.5, "end": 4.5, "word": "two"}]
    out, new = render.tighten(src, words, "t")
    assert render.probe_duration(out) < 3.2 and [w["word"] for w in new] == ["one", "two"]


def test_audience_line():
    from jobs import audience
    assert "60%" in audience.line("YT", {"US": 50, "IN": 40, "GB": 10}) and "OK" in audience.line("YT", {"US": 50, "IN": 40, "GB": 10})
    assert "below" in audience.line("YT", {"IN": 90, "US": 10})
    assert "no viewer data" in audience.line("YT", {})
