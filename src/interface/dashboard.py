"""ReelStudio dashboard (Streamlit). Run via `reelstudio start` (or `streamlit run src/interface/dashboard.py`)."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # src/ on path when run directly

import streamlit as st

from analysis.analyze import analysis_path, analyze_file, load
from core.config import ROOT, rel, resolve, styles
from editing import ai
from editing.timeline import summary
from ingestion.discover import find_music, find_videos, import_files
from core.config import path
from orchestration import jobs, pipeline
from orchestration.project import Project
from orchestration.watcher import read_status

st.set_page_config(page_title="ReelStudio", page_icon="🎬", layout="wide")
ACTIVE = {"analyzing", "planning", "rendering", "exporting"}


def _save_uploads(files, dest: Path) -> list[Path]:
    saved = []
    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            p = Path(tmp) / Path(f.name).name
            p.write_bytes(f.getbuffer())
            saved += import_files([p], dest)  # never overwrites existing media
    return saved


def _open_folder(p: Path) -> None:
    from orchestration.cli import open_file
    open_file(p)


# ------------------------------------------------------------------ sidebar
st.sidebar.title("🎬 ReelStudio")
page = st.sidebar.radio("Go to", ["New Reel", "Projects", "Media Studio", "System"],
                        index=["New Reel", "Projects", "Media Studio", "System"].index(
                            st.session_state.get("page", "New Reel")))
st.session_state["page"] = page
backend = ai.backend()
st.sidebar.caption(f"AI editor: **{'Claude (' + backend + ')' if backend else 'rules only'}**")
w = read_status()
if w.get("running"):
    cur = w.get("current")
    st.sidebar.caption("Folder watcher: on" + (f" — analyzing {Path(cur['file']).name} "
                                               f"({cur['progress']:.0%})" if cur else " — idle"))
else:
    st.sidebar.caption("Folder watcher: off (start with `reelstudio start`)")
st.sidebar.caption("Nothing is ever published. Final files are saved to Media/Output/final only after you approve.")


# ------------------------------------------------------------------ New Reel
def page_new() -> None:
    st.header("Create a new Reel")
    vids = find_videos()
    up = st.file_uploader("Import footage", type=[e.strip(".") for e in
                                                   [".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm"]],
                          accept_multiple_files=True, key="new_upload")
    if up and st.button(f"Import {len(up)} file(s) into Media/RawFootage"):
        saved = _save_uploads(up, path("raw_footage"))
        st.success("Imported: " + ", ".join(p.name for p in saved))
        st.rerun()
    if not vids:
        st.info("No footage yet. Import videos above or drop them into **Media/RawFootage**.")
        return
    labels = {rel(v): f"{v.name} {'✅' if analysis_path(v).exists() else '⏳ not analyzed'}" for v in vids}
    sources = st.multiselect("Footage", list(labels), default=list(labels)[:1], format_func=labels.get)
    sty = styles()
    c1, c2, c3 = st.columns(3)
    style_name = c1.selectbox("Editing style", list(sty), format_func=lambda k: sty[k]["label"])
    duration = c2.slider("Target duration (s)", 5, 90, int(sty[style_name]["default_duration"]))
    aspect = c3.selectbox("Aspect ratio", ["9:16", "4:5", "1:1", "16:9"])
    music_opts = ["auto", "none"] + [rel(m) for m in find_music()]
    c4, c5 = st.columns(2)
    music = c4.selectbox("Music", music_opts, format_func=lambda m: {"auto": "Auto (first track in Media/Audio)",
                                                                     "none": "No music"}.get(m, Path(m).name))
    title = c5.text_input("On-screen hook title (optional)")
    brief = st.text_area("Creative brief for Claude (optional)",
                         placeholder="e.g. focus on the sunset shots, end on the jump, energetic but not chaotic")
    use_ai = st.checkbox("Let Claude refine the edit", value=bool(backend), disabled=not backend)
    name = st.text_input("Project name", value=f"{sty[style_name]['label']} reel")
    if st.button("🎬 Generate edit", type="primary", disabled=not sources or jobs.busy()):
        p = Project.create(name, sources, style_name, float(duration), aspect, music, brief, title or None, use_ai)
        jobs.submit(p.id, pipeline.generate, p)
        st.session_state.update(project=p.id, page="Projects")
        st.rerun()
    if jobs.busy():
        st.caption("A render is running — new jobs start when it finishes.")

    st.divider()
    st.subheader("✂️ Find the top clips in a long recording")
    st.caption("Scans the transcript of the selected footage, picks the best self-contained moments "
               "(Claude ranks them and writes hook titles) and renders one draft per clip for review.")
    c1, c2, c3 = st.columns(3)
    n = c1.number_input("Number of clips", 1, 15, 5)
    clip_len = c2.slider("Clip length (s)", 15, 90, 45)
    clip_style = c3.selectbox("Style", ["podcast", "talking_head", "motivational"], key="tc_style")
    if st.button("✂️ Find top clips", disabled=not sources or jobs.busy()):
        def run():
            pipeline.top_clips(sources, clip_style, int(n), float(clip_len), aspect, "none", use_ai)
        jobs.submit("top_clips", run)
        st.success(f"Finding the top {n} clips… each appears on the Projects page as it is rendered.")


# ------------------------------------------------------------------ Projects
@st.fragment(run_every=1.5)
def project_panel(pid: str) -> None:
    p = Project.load(pid)
    d = p.data
    status = d["status"]
    st.subheader(d["name"])
    st.caption(f"{d['id']} · style **{d['style']}** · {d['aspect']} · status **{status}**")
    if status in ACTIVE:
        st.progress(min(1.0, d["progress"]["value"]), text=d["progress"]["message"])
    elif status == "error":
        st.error(d.get("error") or "Unknown error — see logs/reelstudio.log")
    if not d["current_version"]:
        return
    vers = [v["v"] for v in d["versions"]]
    v = st.selectbox("Version", vers[::-1], format_func=lambda x: f"v{x}" + (" (current)" if x == vers[-1] else "")
                     + (" ✅ approved" if x == d["approved_version"] else ""), key=f"ver_{pid}")
    ver = p.version(v)
    left, right = st.columns([2, 3])
    with left:
        draft = p.draft_path(v)
        if draft and draft.exists():
            st.video(str(draft))
        else:
            st.info("Draft not rendered yet.")
    with right:
        if ver.get("note"):
            st.info(ver["note"])
        if ver.get("instruction"):
            st.caption(f"Instruction: {ver['instruction']}")
        q = ver.get("qc")
        if q:
            (st.success if q["passed"] and not q["warnings"] else st.warning)(
                f"QC {'passed' if q['passed'] else 'FAILED'} · {q['duration']}s · {q['resolution']} · "
                f"{q['loudness_lufs']} LUFS · {q['size_mb']} MB" +
                ("\n\n" + "\n".join(f"- {x}" for x in q["issues"] + q["warnings"]) if q["issues"] or q["warnings"] else ""))
        busy = status in ACTIVE or jobs.running(pid)
        b1, b2, b3 = st.columns(3)
        if b1.button("✅ Approve", disabled=busy or not ver.get("draft"), key=f"ap_{pid}"):
            pipeline.approve(p, v)
            st.rerun(scope="fragment")
        if b2.button("✖ Reject", disabled=busy, key=f"rj_{pid}"):
            pipeline.reject(p, "rejected in dashboard")
            st.rerun(scope="fragment")
        can_export = d["approved_version"] is not None and not busy
        if b3.button("⬇ Export final", disabled=not can_export, type="primary", key=f"ex_{pid}",
                     help="Full-quality render of the approved version"):
            jobs.submit(pid, pipeline.export_final, p)
            st.rerun(scope="fragment")
        instr = st.text_area("Editing instructions", key=f"instr_{pid}",
                             placeholder="e.g. faster cuts in the first 5 seconds, warmer colors, remove captions")
        if st.button("🔁 Apply changes & re-render", disabled=busy or not instr.strip(), key=f"rv_{pid}"):
            jobs.submit(pid, pipeline.revise, p, instr.strip())
            st.rerun(scope="fragment")
    if d.get("final"):
        fp = resolve(d["final"]["path"])
        st.success(f"Final export: {d['final']['path']} (v{d['final']['version']}) — saved locally, not published.")
        if fp.exists():
            st.download_button("Download final MP4", fp.read_bytes(), file_name=fp.name, mime="video/mp4",
                               key=f"dl_{pid}")
        cov = d["final"].get("cover")
        if cov and resolve(cov).exists():
            c1, c2 = st.columns([1, 3])
            c1.image(str(resolve(cov)), caption="Instagram cover")
            c2.download_button("Download cover JPG", resolve(cov).read_bytes(), file_name=Path(cov).name,
                               mime="image/jpeg", key=f"dlc_{pid}")
    with st.expander("Timeline"):
        st.code(summary(p.timeline(v)))
        st.json(p.timeline(v), expanded=False)
    with st.expander("History"):
        for h in reversed(d["history"]):
            st.write(f"`{h['time']}` **{h['event']}** {h['detail']}")


def page_projects() -> None:
    st.header("Projects")
    projects = Project.all()
    if not projects:
        st.info("No projects yet — create one on the New Reel page.")
        return
    ids = [p.id for p in projects]
    names = {p.id: f"{p.data['name']} · {p.data['status']} · {p.id[:15]}" for p in projects}
    cur = st.session_state.get("project")
    pid = st.selectbox("Project", ids, index=ids.index(cur) if cur in ids else 0, format_func=names.get)
    st.session_state["project"] = pid
    project_panel(pid)


# ------------------------------------------------------------------ Media Studio
def _footage_section() -> None:
    folder = path("raw_footage")
    st.subheader("📥 Input · Footage")
    st.caption(f"Folder: `{rel(folder)}` — videos here are analyzed automatically by the watcher.")
    c1, c2 = st.columns([4, 1])
    up = c1.file_uploader("Add videos", type=["mp4", "mov", "m4v", "mkv", "avi", "webm"],
                          accept_multiple_files=True, key="ms_vid")
    if up and c1.button("Import videos"):
        st.success("Imported: " + ", ".join(p.name for p in _save_uploads(up, folder)))
    if c2.button("Open folder", key="of_vid"):
        _open_folder(folder)
    for v in find_videos():
        a = load(v)
        with st.expander(f"{'✅' if a else '⏳'} {v.name}" + (f" — {a['metadata']['duration']:.1f}s "
                                                             f"{a['metadata']['width']}x{a['metadata']['height']}, "
                                                             f"{a['summary']['content_type']}" if a else "")):
            if not a:
                key = f"analyze:{rel(v)}"
                if st.button("Analyze now", key=key, disabled=jobs.running(key)):
                    jobs.submit(key, analyze_file, v)
                    st.info("Analysis queued.")
                continue
            cols = st.columns(6)
            for i, sc in enumerate([s for s in a["scenes"] if s.get("thumb")][:12]):
                cols[i % 6].image(str(resolve(sc["thumb"])), caption=f"{sc['start']:.1f}-{sc['end']:.1f}s")
            st.write(a["summary"])
            if a.get("transcript") and a["transcript"]["segments"]:
                st.text("\n".join(f"[{s['start']:.1f}] {s['text']}" for s in a["transcript"]["segments"][:80]))
            if st.button("Re-analyze", key=f"re_{v}"):
                jobs.submit(f"analyze:{rel(v)}", analyze_file, v, True)


def _audio_section() -> None:
    folder = path("audio")
    st.subheader("🎵 Input · Audio / Music")
    st.caption(f"Folder: `{rel(folder)}` (also `{rel(path('assets') / 'music')}`). "
               "Beats, tempo and the drop are detected automatically for beat-synced cuts.")
    c1, c2 = st.columns([4, 1])
    up = c1.file_uploader("Add music", type=["mp3", "wav", "m4a", "aac", "flac", "ogg", "aiff"],
                          accept_multiple_files=True, key="ms_aud")
    if up and c1.button("Import music"):
        st.success("Imported: " + ", ".join(p.name for p in _save_uploads(up, folder)))
    if c2.button("Open folder", key="of_aud"):
        _open_folder(folder)
    for m in find_music():
        c1, c2 = st.columns([3, 2])
        c1.write(f"**{m.name}** · `{rel(m.parent)}`")
        c1.audio(str(m))
        if c2.button("Detect beats", key=f"beat_{m}"):
            from analysis.audio import music_analysis
            info = music_analysis(m)
            c2.write(f"{info['tempo']:.0f} BPM · {len(info['beats'])} beats · drop at {info['drop']:.1f}s")


def _output_section() -> None:
    st.subheader("📤 Output")
    for label, key, note in [("Drafts", "drafts", "preview renders awaiting your approval"),
                             ("Final", "final", "approved exports — ready for you to post manually")]:
        folder = path(key)
        files = sorted(folder.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
        c1, c2 = st.columns([4, 1])
        c1.markdown(f"**{label}** · `{rel(folder)}` — {note} ({len(files)} files)")
        if c2.button("Open folder", key=f"of_{key}"):
            _open_folder(folder)
        cols = st.columns(4)
        for i, f in enumerate(files[:8]):
            with cols[i % 4]:
                st.video(str(f))
                st.caption(f.name)


def page_media() -> None:
    st.header("Media Studio")
    st.caption(f"All media lives under `{rel(path('raw_footage').parent)}/` — input footage, input audio, "
               "assets and output.")
    tabs = st.tabs(["📥 Footage", "🎵 Audio", "📤 Output"])
    with tabs[0]:
        _footage_section()
    with tabs[1]:
        _audio_section()
    with tabs[2]:
        _output_section()


# ------------------------------------------------------------------ System
def page_system() -> None:
    from core import ffmpeg
    st.header("System")
    st.write({"root": str(ROOT), "ffmpeg": ffmpeg.binary("ffmpeg"), "ffprobe": ffmpeg.binary("ffprobe"),
              "ai_backend": backend or "none (rules only)", "python": sys.version.split()[0]})
    st.subheader("Folder watcher")
    st.json(read_status())
    log = path("logs") / "reelstudio.log"
    if log.exists():
        st.subheader("Recent log")
        st.code("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-60:]))


{"New Reel": page_new, "Projects": page_projects, "Media Studio": page_media, "System": page_system}[page]()
