"""Unified CLI for the 12-Week Machine Learning Study Tutorial YouTube Pipeline."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

from src.config import OUTPUT_DIR, QUEUE_DIR, ensure_directories, load_config, slugify
from src.course_manager import (
    LONG_PLAYLIST_TITLE,
    SHORT_PLAYLIST_TITLE,
    course_progress_summary,
    generate_course_script,
    get_lesson,
    get_next_lesson,
    load_course,
    load_state,
    mark_lesson_built,
    mark_lesson_published,
)
from src.video_renderer import build_video

console = Console()


def _save_script(script: dict, stage: str = "drafts") -> Path:
    ensure_directories()
    path = QUEUE_DIR / stage / f"{slugify(script.get('id') or script.get('title', 'lesson'))}.json"
    path.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def _move_script(item_path: Path, stage: str) -> Path:
    ensure_directories()
    dest = QUEUE_DIR / stage / item_path.name
    item_path.replace(dest)
    return dest


def _resolve_lesson(lesson_arg: int | None, module_arg: int | None, fmt: str, remote_titles: list[str] | None = None):
    if lesson_arg is not None:
        return get_lesson(lesson_arg)
    return get_next_lesson(video_format=fmt, module_number=module_arg, remote_titles=remote_titles)


def cmd_status(args: argparse.Namespace) -> None:
    load_config()
    summary = course_progress_summary(module_filter=args.module)
    table = Table(title=f"{summary['course_title']} — Progress")
    table.add_column("Mod", style="cyan", width=4)
    table.add_column("Week", style="magenta", width=8)
    table.add_column("Module Title")
    table.add_column("Lessons", justify="right", width=7)
    table.add_column("Long Done", style="green", justify="right", width=9)
    table.add_column("Short Done", style="yellow", justify="right", width=10)
    for r in summary["modules"]:
        table.add_row(
            str(r["module_number"]),
            r["week"],
            r["title"],
            str(r["total"]),
            f"{r['long_done']}/{r['total']}",
            f"{r['short_done']}/{r['total']}",
        )
    console.print(table)
    console.print(
        f"[bold]Totals:[/bold] {summary['total_lessons']} lessons | "
        f"Long published: [green]{summary['long_published']}[/green] | "
        f"Short published: [yellow]{summary['short_published']}[/yellow]"
    )
    if summary["next_long"]:
        nl = summary["next_long"]
        console.print(f"  Next Long:  #{nl['lesson_number']:02d} — {nl['topic']} (Module {nl['module_number']}, {nl['week']})")
    if summary["next_short"]:
        ns = summary["next_short"]
        console.print(f"  Next Short: #{ns['lesson_number']:02d} — {ns['topic']} (Module {ns['module_number']}, {ns['week']})")


def cmd_list(args: argparse.Namespace) -> None:
    load_config()
    course = load_course()
    state = load_state()
    table = Table(title="ML Course Lessons")
    table.add_column("#", style="cyan", width=4)
    table.add_column("Mod", width=4)
    table.add_column("Week", width=7)
    table.add_column("Type", width=7)
    table.add_column("Topic")
    table.add_column("Long", width=6)
    table.add_column("Short", width=6)
    for l in course["lessons"]:
        if args.module is not None and int(l["module_number"]) != int(args.module):
            continue
        k = str(l["lesson_number"])
        ls = state["long"].get(k, {}).get("status", "-")
        ss = state["short"].get(k, {}).get("status", "-")
        label = l["topic"] + (f" ({l['ml_techniques']})" if l.get("ml_techniques") else "")
        table.add_row(k, str(l["module_number"]), l["week"], l["kind"], label, ls, ss)
    console.print(table)


def cmd_build(args: argparse.Namespace) -> None:
    cfg = load_config()
    lesson = _resolve_lesson(args.lesson, args.module, args.format)
    if not lesson:
        console.print("[green]All lessons in the selected scope are already completed![/green]")
        return

    script = generate_course_script(lesson, cfg, video_format=args.format, backend=args.backend)
    script_path = _save_script(script, stage="drafts")
    console.print(f"[cyan]Building ML {args.format.upper()}[/cyan]: {script['title']} (backend={script['backend']})")
    meta = build_video(script, cfg, use_stock=args.use_stock)
    if script_path.exists() and script_path.parent.name == "drafts":
        _move_script(script_path, "ready")
    mark_lesson_built(lesson["lesson_number"], args.format, str(OUTPUT_DIR / meta["id"]))

    console.print("[bold green]Tutorial build complete![/bold green]")
    console.print(f"  Lesson:     #{lesson['lesson_number']:02d} (Module {lesson['module_number']}, {lesson['week']})")
    console.print(f"  Video:      {meta['video_path']}")
    console.print(f"  Thumbnail:  {meta['thumbnail_path']}")
    console.print(f"  Captions:   {meta['captions_srt_path']}")
    console.print(f"  Duration:   {meta['duration_sec']}s ({meta['resolution']})")
    console.print(f"  TTS / Vis:  {', '.join(meta['tts_engines'])} / {', '.join(meta['visual_modes'])}")


def cmd_run(args: argparse.Namespace) -> None:
    from src.youtube_manager import fetch_recent_titles, get_or_create_playlist, upload_video

    cfg = load_config()
    recent_titles: list[str] = []
    try:
        recent_titles = fetch_recent_titles(max_results=50)
    except Exception as exc:
        console.print(f"[dim]Note: could not check recent YouTube titles ({exc})[/dim]")

    lesson = _resolve_lesson(args.lesson, args.module, args.format, remote_titles=recent_titles)
    if not lesson:
        console.print("[green]All lessons in the 12-week ML course are already published for this format![/green]")
        return

    script = generate_course_script(lesson, cfg, video_format=args.format, backend=args.backend)
    script_path = _save_script(script, stage="drafts")
    console.print(f"[cyan]Building ML {args.format.upper()}[/cyan]: {script['title']} (backend={script['backend']})")
    meta = build_video(script, cfg, use_stock=args.use_stock)
    if script_path.exists() and script_path.parent.name == "drafts":
        script_path = _move_script(script_path, "ready")

    playlist_id = args.playlist_id
    if not playlist_id and not args.no_playlist:
        state = load_state()
        playlist_id = state.get("playlists", {}).get(args.format)
        if not playlist_id:
            pl_title = LONG_PLAYLIST_TITLE if args.format == "long" else SHORT_PLAYLIST_TITLE
            pl_desc = (
                "Complete 12-week Machine Learning study tutorial series by DigitalAIAcademy — "
                "AI/ML foundations, Python, Math & Stats, Preprocessing, Regression, Classification, "
                "Unsupervised Learning, Optimization, Deep Learning, Transformers, Advanced Apps, and 8 Practical Projects."
            )
            try:
                playlist_id = get_or_create_playlist(pl_title, pl_desc, privacy_status="public")
            except Exception as exc:
                console.print(f"[yellow]Note: playlist setup skipped ({exc})[/yellow]")

    console.print(f"[bold green]Build complete![/bold green] Uploading as [yellow]{args.privacy}[/yellow]...")
    meta_path = OUTPUT_DIR / meta["id"] / "metadata.json"
    res = upload_video(
        metadata_path=meta_path,
        privacy_status=args.privacy,
        publish_at_utc=args.publish_at,
        playlist_id=playlist_id,
    )
    if script_path.exists() and script_path.parent.name == "ready":
        _move_script(script_path, "published")
    mark_lesson_published(
        lesson_number=lesson["lesson_number"],
        video_format=args.format,
        video_id=res["video_id"],
        url=res["url"],
        title=script["title"],
        playlist_id=playlist_id,
    )
    console.print(f"[bold green]Published Lesson #{lesson['lesson_number']:02d}:[/bold green] {res['url']} (privacy={res['privacy']})")


def cmd_batch(args: argparse.Namespace) -> None:
    cfg = load_config()
    built_nums: set[int] = set()
    for i in range(args.count):
        if args.upload:
            ns = argparse.Namespace(
                lesson=None,
                module=args.module,
                format=args.format,
                backend=args.backend,
                privacy=args.privacy,
                publish_at=None,
                playlist_id=None,
                no_playlist=args.no_playlist,
                use_stock=args.use_stock,
            )
            cmd_run(ns)
        else:
            course = load_course()
            target = next(
                (
                    l for l in course["lessons"]
                    if (args.module is None or int(l["module_number"]) == int(args.module))
                    and int(l["lesson_number"]) not in built_nums
                ),
                None,
            )
            if not target:
                console.print("[green]No more lessons left in selected scope.[/green]")
                break
            built_nums.add(int(target["lesson_number"]))
            console.rule(f"[cyan]Batch {i + 1}/{args.count} — Lesson #{target['lesson_number']:02d}[/cyan]")
            script = generate_course_script(target, cfg, video_format=args.format, backend=args.backend)
            sp = _save_script(script, stage="drafts")
            meta = build_video(script, cfg, use_stock=args.use_stock)
            if sp.exists() and sp.parent.name == "drafts":
                _move_script(sp, "ready")
            mark_lesson_built(target["lesson_number"], args.format, str(OUTPUT_DIR / meta["id"]))
            console.print(f"[green]Built:[/green] {meta['video_path']} ({meta['duration_sec']}s)")


def cmd_upload(args: argparse.Namespace) -> None:
    load_config()
    from src.youtube_manager import upload_video

    res = upload_video(
        metadata_path=Path(args.metadata),
        privacy_status=args.privacy,
        publish_at_utc=args.publish_at,
        playlist_id=args.playlist_id,
    )
    console.print(f"[bold green]Uploaded:[/bold green] {res['url']} (privacy={res['privacy']})")


def cmd_analytics(args: argparse.Namespace) -> None:
    load_config()
    from src.youtube_manager import fetch_analytics

    data = fetch_analytics(days=args.days)
    console.print(f"[cyan]Analytics[/cyan] ({data['period_start']} → {data['period_end']})")
    console.print(json.dumps(data["metrics"], indent=2))


def cmd_comments(args: argparse.Namespace) -> None:
    load_config()
    from src.youtube_manager import fetch_recent_comments

    comments = fetch_recent_comments(max_results=args.max)
    out = QUEUE_DIR / "comments.json"
    out.write_text(json.dumps(comments, indent=2, ensure_ascii=False), encoding="utf-8")
    console.print(f"[green]Fetched {len(comments)} comments[/green] → {out}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="12-Week ML Study Tutorial YouTube Automation CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_st = sub.add_parser("status", help="Show progress across all 12 modules (130 lessons)")
    p_st.add_argument("--module", type=int, default=None)
    p_st.set_defaults(func=cmd_status)

    p_ls = sub.add_parser("list", help="List all lessons (optionally filtered by module)")
    p_ls.add_argument("--module", type=int, default=None)
    p_ls.set_defaults(func=cmd_list)

    p_bd = sub.add_parser("build", help="Build a tutorial video locally (no upload)")
    p_bd.add_argument("--lesson", type=int, default=None, help="Specific lesson number (1-130)")
    p_bd.add_argument("--module", type=int, default=None, help="Next lesson in module (1-12)")
    p_bd.add_argument("--format", choices=["long", "short"], default="long")
    p_bd.add_argument("--backend", choices=["auto", "gemini", "ollama", "template"], default="auto")
    p_bd.add_argument("--use-stock", action="store_true", help="Use Pexels stock video instead of study slides")
    p_bd.set_defaults(func=cmd_build)

    p_run = sub.add_parser("run", help="Build and upload the next ML tutorial lesson to YouTube")
    p_run.add_argument("--lesson", type=int, default=None, help="Specific lesson number (1-130)")
    p_run.add_argument("--module", type=int, default=None, help="Next lesson in module (1-12)")
    p_run.add_argument("--format", choices=["long", "short"], default="long")
    p_run.add_argument("--backend", choices=["auto", "gemini", "ollama", "template"], default="auto")
    p_run.add_argument("--privacy", choices=["private", "unlisted", "public"], default="public")
    p_run.add_argument("--publish-at", default=None, help="ISO UTC schedule e.g. 2027-01-01T14:00:00Z")
    p_run.add_argument("--playlist-id", default=None)
    p_run.add_argument("--no-playlist", action="store_true")
    p_run.add_argument("--use-stock", action="store_true")
    p_run.set_defaults(func=cmd_run)

    p_bt = sub.add_parser("batch", help="Batch-build (and optionally upload) multiple ML lessons")
    p_bt.add_argument("--count", type=int, default=3)
    p_bt.add_argument("--module", type=int, default=None)
    p_bt.add_argument("--format", choices=["long", "short"], default="long")
    p_bt.add_argument("--backend", choices=["auto", "gemini", "ollama", "template"], default="auto")
    p_bt.add_argument("--upload", action="store_true")
    p_bt.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    p_bt.add_argument("--no-playlist", action="store_true")
    p_bt.add_argument("--use-stock", action="store_true")
    p_bt.set_defaults(func=cmd_batch)

    p_up = sub.add_parser("upload", help="Upload a built video via YouTube Data API v3")
    p_up.add_argument("--metadata", required=True)
    p_up.add_argument("--privacy", choices=["private", "unlisted", "public"], default=None)
    p_up.add_argument("--publish-at", default=None)
    p_up.add_argument("--playlist-id", default=None)
    p_up.set_defaults(func=cmd_upload)

    p_an = sub.add_parser("analytics", help="Fetch YouTube channel analytics summary")
    p_an.add_argument("--days", type=int, default=28)
    p_an.set_defaults(func=cmd_analytics)

    p_cm = sub.add_parser("comments", help="Fetch recent channel comments")
    p_cm.add_argument("--max", type=int, default=20)
    p_cm.set_defaults(func=cmd_comments)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
