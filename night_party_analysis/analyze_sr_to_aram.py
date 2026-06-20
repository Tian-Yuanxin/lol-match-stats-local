# -*- coding: utf-8 -*-
"""Analyze whether Summoner's Rift results relate to ARAM start timing.

The unit of analysis is the completed night party session. A "switch" means the
first ARAM-like party game in a night after at least one SR-like party game.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, median
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from analyze_night_party import (
    DEFAULT_OUTPUT_DIR,
    build_sessions,
    format_axis_minutes,
    load_db_path,
    load_party_games,
    local_dt,
    night_axis_minutes,
    night_date_for,
    signed_ending_streak,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
MODE_CONFIG_PATH = REPO_ROOT / "config" / "game_mode_buckets.json"


def load_mode_config() -> dict[str, Any]:
    if not MODE_CONFIG_PATH.is_file():
        return {
            "default_bucket": "other",
            "map_id_to_bucket": {"11": "sr_like", "12": "aram_like", "30": "arena_like"},
            "queue_id_to_bucket": {},
            "game_mode_to_bucket": {},
        }
    with MODE_CONFIG_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def mode_bucket(game: Any, config: dict[str, Any]) -> str:
    for attr, table_name in [
        ("map_id", "map_id_to_bucket"),
        ("queue_id", "queue_id_to_bucket"),
    ]:
        value = getattr(game, attr, None)
        if value is None:
            continue
        hit = (config.get(table_name) or {}).get(str(int(value)))
        if hit:
            return str(hit)
    game_mode = str(getattr(game, "game_mode", "") or "").strip().upper()
    if game_mode:
        hit = (config.get("game_mode_to_bucket") or {}).get(game_mode)
        if hit:
            return str(hit)
    return str(config.get("default_bucket") or "other")


def pct(n: float, d: float) -> float:
    return round(n / d * 100, 2) if d else 0.0


def avg(values: Iterable[float]) -> float | None:
    values = list(values)
    return mean(values) if values else None


def med(values: Iterable[float]) -> float | None:
    values = list(values)
    return median(values) if values else None


def fmt_axis(value: float | None) -> str | None:
    return format_axis_minutes(value) if value is not None else None


def sequence_for(games: Iterable[Any]) -> str:
    return "".join("W" if g.win else "L" for g in games)


def state_label(seq: str) -> str:
    streak = signed_ending_streak(seq)
    if streak >= 3:
        return "W3+"
    if streak == 2:
        return "W2"
    if streak == 1:
        return "W1"
    if streak == -1:
        return "L1"
    if streak == -2:
        return "L2"
    return "L3+"


def winrate_bucket(wins: int, games: int) -> str:
    rate = wins / games if games else 0
    if rate <= 0.25:
        return "0-25%"
    if rate < 0.5:
        return "26-49%"
    if rate == 0.5:
        return "50%"
    if rate < 0.75:
        return "51-74%"
    return "75-100%"


def time_bucket(axis_minutes: float) -> str:
    if axis_minutes < 22 * 60:
        return "<22:00"
    if axis_minutes < 23 * 60:
        return "22:00-22:59"
    if axis_minutes < 24 * 60:
        return "23:00-23:59"
    if axis_minutes < 25 * 60:
        return "00:00-00:59"
    if axis_minutes < 26 * 60:
        return "01:00-01:59"
    return ">=02:00"


def group_switch_rows(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row[key])].append(row)
    out: list[dict[str, Any]] = []
    for name, items in grouped.items():
        values = [float(x["first_aram_start_axis_minutes"]) for x in items]
        sr_games = [int(x["sr_games_before_aram"]) for x in items]
        out.append(
            {
                key: name,
                "sessions": len(items),
                "avg_first_aram_start": fmt_axis(avg(values)),
                "median_first_aram_start": fmt_axis(med(values)),
                "avg_sr_games_before_aram": round(mean(sr_games), 2) if sr_games else 0,
            }
        )
    out.sort(key=lambda x: (-x["sessions"], str(x[key])))
    return out


def group_decision_rows(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row[key])].append(row)
    overall = pct(sum(int(x["switch_to_aram_next"]) for x in rows), len(rows))
    out: list[dict[str, Any]] = []
    for name, items in grouped.items():
        switches = sum(int(x["switch_to_aram_next"]) for x in items)
        stops = sum(int(x["stop_after_sr"]) for x in items)
        rate = pct(switches, len(items))
        out.append(
            {
                key: name,
                "samples": len(items),
                "switch_to_aram_next": switches,
                "switch_rate_pct": rate,
                "stop_after_sr": stops,
                "stop_after_sr_pct": pct(stops, len(items)),
                "lift_vs_overall_switch_rate": round(rate - overall, 2),
            }
        )
    out.sort(key=lambda x: (-x["samples"], str(x[key])))
    return out


def group_decision_rows_two_keys(
    rows: list[dict[str, Any]],
    key_a: str,
    key_b: str,
    *,
    min_samples: int = 1,
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[(str(row[key_a]), str(row[key_b]))].append(row)
    overall = pct(sum(int(x["switch_to_aram_next"]) for x in rows), len(rows))
    out: list[dict[str, Any]] = []
    for (a, b), items in grouped.items():
        if len(items) < min_samples:
            continue
        switches = sum(int(x["switch_to_aram_next"]) for x in items)
        stops = sum(int(x["stop_after_sr"]) for x in items)
        rate = pct(switches, len(items))
        out.append(
            {
                key_a: a,
                key_b: b,
                "samples": len(items),
                "switch_to_aram_next": switches,
                "switch_rate_pct": rate,
                "stop_after_sr": stops,
                "stop_after_sr_pct": pct(stops, len(items)),
                "lift_vs_overall_switch_rate": round(rate - overall, 2),
            }
        )
    out.sort(key=lambda x: (str(x[key_b]), -x["samples"], str(x[key_a])))
    return out


def session_switch_row(session: Any, config: dict[str, Any], tz: ZoneInfo) -> dict[str, Any] | None:
    games = list(session.games)
    buckets = [mode_bucket(g, config) for g in games]
    first_aram_idx = next((i for i, b in enumerate(buckets) if b == "aram_like"), None)
    if first_aram_idx is None:
        return None

    sr_before = [g for g, b in zip(games[:first_aram_idx], buckets[:first_aram_idx]) if b == "sr_like"]
    if not sr_before:
        return None

    first_aram = games[first_aram_idx]
    first_aram_axis = night_axis_minutes(first_aram.start_ms, tz)
    sr_seq = sequence_for(sr_before)
    sr_wins = sum(g.win for g in sr_before)
    sr_losses = len(sr_before) - sr_wins
    last_sr = sr_before[-1]
    last_sr_end_axis = night_axis_minutes(max(last_sr.end_ms, last_sr.start_ms), tz)
    gap_minutes = round((first_aram.start_ms - max(last_sr.end_ms, last_sr.start_ms)) / 60000, 2)
    start_axis = night_axis_minutes(min(g.start_ms for g in games), tz)

    return {
        "session_id": session.session_id,
        "night_date": session.night_date.isoformat(),
        "session_start_clock": fmt_axis(start_axis),
        "first_aram_start_clock": fmt_axis(first_aram_axis),
        "first_aram_start_axis_minutes": round(first_aram_axis, 2),
        "gap_from_last_sr_to_aram_minutes": gap_minutes,
        "sr_games_before_aram": len(sr_before),
        "sr_wins_before_aram": sr_wins,
        "sr_losses_before_aram": sr_losses,
        "sr_win_rate_before_aram_pct": pct(sr_wins, len(sr_before)),
        "sr_winrate_bucket": winrate_bucket(sr_wins, len(sr_before)),
        "sr_sequence_before_aram": sr_seq,
        "sr_ending_state_before_aram": state_label(sr_seq),
        "last_sr_result_before_aram": "W" if last_sr.win else "L",
        "last_sr_end_clock": fmt_axis(last_sr_end_axis),
        "first_aram_game_id": first_aram.game_id,
        "all_mode_sequence": ",".join(buckets),
    }


def sr_decision_rows_for_session(session: Any, config: dict[str, Any], tz: ZoneInfo) -> list[dict[str, Any]]:
    games = list(session.games)
    buckets = [mode_bucket(g, config) for g in games]
    rows: list[dict[str, Any]] = []
    sr_seq = ""
    seen_aram = False

    for idx, (game, bucket) in enumerate(zip(games, buckets)):
        if bucket == "aram_like":
            seen_aram = True
            continue
        if bucket != "sr_like" or seen_aram:
            continue

        sr_seq += "W" if game.win else "L"
        next_bucket = buckets[idx + 1] if idx + 1 < len(buckets) else "session_end"
        end_axis = night_axis_minutes(max(game.end_ms, game.start_ms), tz)
        rows.append(
            {
                "session_id": session.session_id,
                "night_date": session.night_date.isoformat(),
                "game_id": game.game_id,
                "sr_index_before_aram": len(sr_seq),
                "sr_end_clock": fmt_axis(end_axis),
                "sr_end_time_bucket": time_bucket(end_axis),
                "sr_result": "W" if game.win else "L",
                "sr_state": state_label(sr_seq),
                "sr_sequence_so_far": sr_seq,
                "next_mode": next_bucket,
                "switch_to_aram_next": int(next_bucket == "aram_like"),
                "continue_sr_next": int(next_bucket == "sr_like"),
                "stop_after_sr": int(next_bucket == "session_end"),
            }
        )
    return rows


def analyze(
    *,
    db_path: Path,
    timezone_name: str,
    night_start_hour: int,
    morning_end_hour: int,
    max_gap_minutes: int,
    include_open_current_night: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    games, meta = load_party_games(
        db_path,
        include_ephemeral=False,
        min_party_size=2,
        ambiguous_policy="largest",
        from_ms=None,
        to_ms=None,
    )
    sessions, skipped_day_games = build_sessions(
        games,
        timezone_name=timezone_name,
        night_start_hour=night_start_hour,
        morning_end_hour=morning_end_hour,
        max_gap_minutes=max_gap_minutes,
        split_by_members=False,
    )

    tz = ZoneInfo(timezone_name)
    now = datetime.now(tz)
    current_night = night_date_for(
        now,
        night_start_hour=night_start_hour,
        morning_end_hour=morning_end_hour,
    )
    open_session_ids: set[int] = set()
    if current_night is not None and not include_open_current_night:
        open_session_ids = {s.session_id for s in sessions if s.night_date == current_night}
    completed_sessions = [s for s in sessions if s.session_id not in open_session_ids]

    config = load_mode_config()
    switch_rows = [
        row
        for s in completed_sessions
        for row in [session_switch_row(s, config, tz)]
        if row is not None
    ]
    decision_rows = [
        row
        for s in completed_sessions
        for row in sr_decision_rows_for_session(s, config, tz)
    ]

    sessions_with_sr = 0
    sessions_with_aram = 0
    sessions_sr_then_aram = 0
    session_shapes: Counter[str] = Counter()
    for session in completed_sessions:
        buckets = [mode_bucket(g, config) for g in session.games]
        has_sr = "sr_like" in buckets
        has_aram = "aram_like" in buckets
        sessions_with_sr += int(has_sr)
        sessions_with_aram += int(has_aram)
        first_sr = next((i for i, b in enumerate(buckets) if b == "sr_like"), math.inf)
        first_aram = next((i for i, b in enumerate(buckets) if b == "aram_like"), math.inf)
        if first_sr < first_aram < math.inf:
            sessions_sr_then_aram += 1
            session_shapes["sr_then_aram"] += 1
        elif has_sr and not has_aram:
            session_shapes["sr_only"] += 1
        elif has_aram and not has_sr:
            session_shapes["aram_only"] += 1
        elif has_aram and has_sr:
            session_shapes["aram_before_sr_or_mixed"] += 1
        else:
            session_shapes["other"] += 1

    switch_values = [float(r["first_aram_start_axis_minutes"]) for r in switch_rows]
    summary = {
        "meta": {
            **meta,
            "timezone": timezone_name,
            "night_start_hour": night_start_hour,
            "morning_end_hour": morning_end_hour,
            "max_gap_minutes": max_gap_minutes,
            "day_games_skipped_by_night_window": skipped_day_games,
            "raw_sessions": len(sessions),
            "completed_sessions_analyzed": len(completed_sessions),
            "open_current_night_excluded": sorted(open_session_ids),
        },
        "session_shape": {
            "sessions_with_sr": sessions_with_sr,
            "sessions_with_aram": sessions_with_aram,
            "sessions_sr_then_aram": sessions_sr_then_aram,
            "shape_counts": dict(session_shapes),
        },
        "first_aram_after_sr": {
            "sessions": len(switch_rows),
            "avg_start": fmt_axis(avg(switch_values)),
            "median_start": fmt_axis(med(switch_values)),
            "by_last_sr_result": group_switch_rows(switch_rows, "last_sr_result_before_aram"),
            "by_sr_ending_state": group_switch_rows(switch_rows, "sr_ending_state_before_aram"),
            "by_sr_winrate_bucket": group_switch_rows(switch_rows, "sr_winrate_bucket"),
            "by_sr_games_before_aram": group_switch_rows(switch_rows, "sr_games_before_aram"),
        },
        "after_sr_decisions_before_first_aram": {
            "samples": len(decision_rows),
            "overall_switch_to_aram_next_pct": pct(
                sum(int(x["switch_to_aram_next"]) for x in decision_rows),
                len(decision_rows),
            ),
            "by_result": group_decision_rows(decision_rows, "sr_result"),
            "by_state": group_decision_rows(decision_rows, "sr_state"),
            "by_time_bucket": group_decision_rows(decision_rows, "sr_end_time_bucket"),
            "by_sr_index": group_decision_rows(decision_rows, "sr_index_before_aram"),
            "by_result_time_bucket": group_decision_rows_two_keys(
                decision_rows, "sr_result", "sr_end_time_bucket", min_samples=8
            ),
            "by_state_time_bucket": group_decision_rows_two_keys(
                decision_rows, "sr_state", "sr_end_time_bucket", min_samples=8
            ),
        },
    }
    return summary, switch_rows, decision_rows


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def print_report(summary: dict[str, Any]) -> None:
    shape = summary["session_shape"]
    first = summary["first_aram_after_sr"]
    decisions = summary["after_sr_decisions_before_first_aram"]
    print("SR to ARAM transition analysis")
    print(
        f"- Completed nights: {summary['meta']['completed_sessions_analyzed']} | "
        f"SR nights: {shape['sessions_with_sr']} | ARAM nights: {shape['sessions_with_aram']}"
    )
    print(
        f"- SR-then-ARAM nights: {shape['sessions_sr_then_aram']} | "
        f"first ARAM median start: {first['median_start']}"
    )
    print("- Session shapes:", shape["shape_counts"])

    print("\nFirst ARAM start by last SR result")
    for row in first["by_last_sr_result"]:
        print(
            f"- last SR {row['last_sr_result_before_aram']}: sessions={row['sessions']}, "
            f"median_start={row['median_first_aram_start']}, "
            f"avg_sr_games={row['avg_sr_games_before_aram']}"
        )

    print("\nFirst ARAM start by SR ending state")
    for row in first["by_sr_ending_state"]:
        print(
            f"- {row['sr_ending_state_before_aram']}: sessions={row['sessions']}, "
            f"median_start={row['median_first_aram_start']}, "
            f"avg_sr_games={row['avg_sr_games_before_aram']}"
        )

    print("\nAfter-SR next-game switch rate")
    print(
        f"- samples={decisions['samples']}, overall switch next={decisions['overall_switch_to_aram_next_pct']}%"
    )
    for row in decisions["by_result"]:
        print(
            f"- result {row['sr_result']}: samples={row['samples']}, "
            f"switch={row['switch_rate_pct']}%, stop={row['stop_after_sr_pct']}%"
        )
    print("\nAfter-SR switch rate by time")
    for row in decisions["by_time_bucket"]:
        print(
            f"- {row['sr_end_time_bucket']}: samples={row['samples']}, "
            f"switch={row['switch_rate_pct']}%, stop={row['stop_after_sr_pct']}%"
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Analyze SR results before ARAM starts.")
    parser.add_argument("--db", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--timezone", default="Asia/Shanghai")
    parser.add_argument("--night-start-hour", type=int, default=20)
    parser.add_argument("--morning-end-hour", type=int, default=6)
    parser.add_argument("--max-gap-minutes", type=int, default=90)
    parser.add_argument("--include-open-current-night", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    db_path = (args.db or load_db_path()).resolve()
    summary, switch_rows, decision_rows = analyze(
        db_path=db_path,
        timezone_name=args.timezone,
        night_start_hour=int(args.night_start_hour),
        morning_end_hour=int(args.morning_end_hour),
        max_gap_minutes=int(args.max_gap_minutes),
        include_open_current_night=bool(args.include_open_current_night),
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary_path = args.output_dir / "sr_to_aram_summary.json"
    switches_path = args.output_dir / "sr_to_aram_switch_sessions.csv"
    decisions_path = args.output_dir / "sr_to_aram_after_sr_decisions.csv"
    with summary_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    write_csv(switches_path, switch_rows)
    write_csv(decisions_path, decision_rows)
    print_report(summary)
    print("")
    print(f"Wrote JSON: {summary_path}")
    print(f"Wrote switch CSV: {switches_path}")
    print(f"Wrote decisions CSV: {decisions_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
