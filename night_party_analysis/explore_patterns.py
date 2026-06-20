# -*- coding: utf-8 -*-
"""Mine exploratory patterns from night party sessions.

This builds on analyze_night_party.py and focuses on behavior questions:
- What session shapes tend to end later?
- After a win/loss/streak, how often do we stop instead of queueing again?
- Are weekday, start hour, or party size visibly related to end time?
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
    final_bucket,
    format_axis_minutes,
    load_db_path,
    load_party_games,
    local_dt,
    night_axis_minutes,
    night_date_for,
    result_sequence,
    session_to_row,
    signed_ending_streak,
)


WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def pct(numerator: float, denominator: float) -> float:
    return round(numerator / denominator * 100, 2) if denominator else 0.0


def avg(values: Iterable[float]) -> float | None:
    values = list(values)
    return mean(values) if values else None


def med(values: Iterable[float]) -> float | None:
    values = list(values)
    return median(values) if values else None


def fmt_time(value: float | None) -> str | None:
    return format_axis_minutes(value) if value is not None else None


def clock_hour_bucket(axis_minutes: float) -> str:
    hour = int(axis_minutes // 60)
    return f"{hour % 24:02d}:00-{hour % 24:02d}:59"


def coarse_time_bucket(axis_minutes: float) -> str:
    if axis_minutes < 23 * 60:
        return "<23:00"
    if axis_minutes < 24 * 60:
        return "23:00-23:59"
    if axis_minutes < 25 * 60:
        return "00:00-00:59"
    if axis_minutes < 26 * 60:
        return "01:00-01:59"
    if axis_minutes < 27 * 60:
        return "02:00-02:59"
    return ">=03:00"


def current_state(seq: str) -> str:
    streak = signed_ending_streak(seq)
    if streak == 1:
        if len(seq) >= 2 and seq[-2] == "L":
            return "W1_after_loss"
        return "W1_other"
    if streak >= 2:
        return "W2+"
    if streak == -1:
        return "L1"
    if streak == -2:
        return "L2"
    return "L3+"


def group_summary(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row[key])].append(row)

    out: list[dict[str, Any]] = []
    for name, items in grouped.items():
        sessions = len(items)
        games = sum(int(x["games"]) for x in items)
        wins = sum(int(x["wins"]) for x in items)
        end_values = [float(x["end_axis_minutes"]) for x in items]
        out.append(
            {
                key: name,
                "sessions": sessions,
                "games": games,
                "win_rate_pct": pct(wins, games),
                "avg_games_per_session": round(games / sessions, 2) if sessions else 0.0,
                "avg_end": fmt_time(avg(end_values)),
                "median_end": fmt_time(med(end_values)),
                "avg_end_axis_minutes": round(avg(end_values), 2)
                if avg(end_values) is not None
                else None,
                "median_end_axis_minutes": round(med(end_values), 2)
                if med(end_values) is not None
                else None,
                "final_bucket_counts": dict(Counter(str(x["final_bucket"]) for x in items)),
            }
        )
    out.sort(key=lambda x: (-x["sessions"], str(x[key])))
    return out


def summarize_stop_decisions(decisions: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for decision in decisions:
        grouped[str(decision[key])].append(decision)

    overall_stop_rate = pct(sum(int(d["is_stop"]) for d in decisions), len(decisions))
    out: list[dict[str, Any]] = []
    for name, items in grouped.items():
        total = len(items)
        stops = sum(int(x["is_stop"]) for x in items)
        stop_rate = pct(stops, total)
        out.append(
            {
                key: name,
                "samples": total,
                "stops": stops,
                "stop_rate_pct": stop_rate,
                "lift_vs_overall_stop_rate": round(stop_rate - overall_stop_rate, 2),
            }
        )
    out.sort(key=lambda x: (-x["samples"], str(x[key])))
    return out


def summarize_stop_decisions_two_keys(
    decisions: list[dict[str, Any]],
    key_a: str,
    key_b: str,
    *,
    min_samples: int = 1,
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for decision in decisions:
        grouped[(str(decision[key_a]), str(decision[key_b]))].append(decision)

    overall_stop_rate = pct(sum(int(d["is_stop"]) for d in decisions), len(decisions))
    out: list[dict[str, Any]] = []
    for (a, b), items in grouped.items():
        total = len(items)
        if total < min_samples:
            continue
        stops = sum(int(x["is_stop"]) for x in items)
        stop_rate = pct(stops, total)
        out.append(
            {
                key_a: a,
                key_b: b,
                "samples": total,
                "stops": stops,
                "stop_rate_pct": stop_rate,
                "lift_vs_overall_stop_rate": round(stop_rate - overall_stop_rate, 2),
            }
        )
    out.sort(key=lambda x: (str(x[key_b]), -x["samples"], str(x[key_a])))
    return out


def session_feature_rows(sessions: list[Any], timezone_name: str) -> list[dict[str, Any]]:
    tz = ZoneInfo(timezone_name)
    rows: list[dict[str, Any]] = []
    for session in sessions:
        row = session_to_row(session)
        games = list(session.games)
        start_ms = min(g.start_ms for g in games)
        start_axis = night_axis_minutes(start_ms, tz)
        party_sizes = [len(g.members) for g in games]
        row.update(
            {
                "weekday": WEEKDAY_CN[session.night_date.weekday()],
                "start_clock": format_axis_minutes(start_axis),
                "start_hour_bucket": clock_hour_bucket(start_axis),
                "max_party_size": max(party_sizes),
                "avg_party_size": round(mean(party_sizes), 2),
                "game_count_bucket": (
                    "1-3"
                    if int(row["games"]) <= 3
                    else "4-6"
                    if int(row["games"]) <= 6
                    else "7-10"
                    if int(row["games"]) <= 10
                    else "11+"
                ),
            }
        )
        rows.append(row)
    return rows


def stop_decision_rows(sessions: list[Any], timezone_name: str) -> list[dict[str, Any]]:
    tz = ZoneInfo(timezone_name)
    out: list[dict[str, Any]] = []
    for session in sessions:
        seq = ""
        games = list(session.games)
        for index, game in enumerate(games, start=1):
            seq += "W" if game.win else "L"
            game_end_ms = max(game.end_ms, game.start_ms)
            axis = night_axis_minutes(game_end_ms, tz)
            is_stop = index == len(games)
            next_gap_minutes = None
            if not is_stop:
                next_gap_minutes = round((games[index].start_ms - game_end_ms) / 60000.0, 2)
            out.append(
                {
                    "session_id": session.session_id,
                    "night_date": session.night_date.isoformat(),
                    "game_index": index,
                    "games_in_session": len(games),
                    "game_id": game.game_id,
                    "game_end_clock": format_axis_minutes(axis),
                    "time_bucket": coarse_time_bucket(axis),
                    "result": "W" if game.win else "L",
                    "state": current_state(seq),
                    "sequence_so_far": seq,
                    "is_stop": int(is_stop),
                    "next_gap_minutes": next_gap_minutes,
                    "party_size": len(game.members),
                    "members": game.member_label,
                }
            )
    return out


def combo_rows(sessions: list[Any]) -> list[dict[str, Any]]:
    stats: dict[tuple[int, ...], dict[str, Any]] = {}
    for session in sessions:
        for game in session.games:
            key = game.member_ids
            row = stats.setdefault(
                key,
                {
                    "members": game.member_label,
                    "party_size": len(key),
                    "games": 0,
                    "wins": 0,
                    "session_ids": set(),
                    "end_values": [],
                },
            )
            row["games"] += 1
            row["wins"] += int(game.win)
            row["session_ids"].add(session.session_id)
    out: list[dict[str, Any]] = []
    for row in stats.values():
        games = int(row["games"])
        if games < 12:
            continue
        out.append(
            {
                "members": row["members"],
                "party_size": row["party_size"],
                "games": games,
                "sessions": len(row["session_ids"]),
                "wins": int(row["wins"]),
                "win_rate_pct": pct(int(row["wins"]), games),
            }
        )
    out.sort(key=lambda x: (-x["games"], -x["win_rate_pct"], x["members"]))
    return out


def mine_patterns(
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
    completed_sessions = sessions
    if not include_open_current_night and current_night is not None:
        open_session_ids = {s.session_id for s in sessions if s.night_date == current_night}
        completed_sessions = [s for s in sessions if s.session_id not in open_session_ids]

    session_rows = session_feature_rows(completed_sessions, timezone_name)
    decisions = stop_decision_rows(completed_sessions, timezone_name)
    combos = combo_rows(completed_sessions)

    total_games = sum(int(r["games"]) for r in session_rows)
    total_wins = sum(int(r["wins"]) for r in session_rows)
    end_values = [float(r["end_axis_minutes"]) for r in session_rows]
    overall_stop_rate = pct(sum(int(d["is_stop"]) for d in decisions), len(decisions))

    summary: dict[str, Any] = {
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
            "include_open_current_night": include_open_current_night,
        },
        "overall_completed_nights": {
            "sessions": len(completed_sessions),
            "games": total_games,
            "win_rate_pct": pct(total_wins, total_games),
            "avg_end": fmt_time(avg(end_values)),
            "median_end": fmt_time(med(end_values)),
            "avg_games_per_session": round(total_games / len(completed_sessions), 2)
            if completed_sessions
            else 0.0,
            "overall_after_game_stop_rate_pct": overall_stop_rate,
        },
        "session_groups": {
            "by_weekday": group_summary(session_rows, "weekday"),
            "by_start_hour": group_summary(session_rows, "start_hour_bucket"),
            "by_game_count_bucket": group_summary(session_rows, "game_count_bucket"),
            "by_max_party_size": group_summary(session_rows, "max_party_size"),
            "by_final_bucket": group_summary(session_rows, "final_bucket"),
        },
        "stop_behavior": {
            "by_result": summarize_stop_decisions(decisions, "result"),
            "by_state": summarize_stop_decisions(decisions, "state"),
            "by_time_bucket": summarize_stop_decisions(decisions, "time_bucket"),
            "by_party_size": summarize_stop_decisions(decisions, "party_size"),
            "by_result_time_bucket": summarize_stop_decisions_two_keys(
                decisions, "result", "time_bucket", min_samples=12
            ),
            "by_state_time_bucket": summarize_stop_decisions_two_keys(
                decisions, "state", "time_bucket", min_samples=12
            ),
        },
        "common_combos_min_12_games": combos[:30],
    }
    return summary, session_rows, decisions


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
    overall = summary["overall_completed_nights"]
    print("Exploratory night-party patterns")
    print(
        f"- Completed nights: {overall['sessions']} | games: {overall['games']} | "
        f"win rate: {overall['win_rate_pct']}%"
    )
    print(
        f"- Typical end: avg {overall['avg_end']}, median {overall['median_end']} | "
        f"avg games/night {overall['avg_games_per_session']}"
    )
    print(f"- Baseline after-game stop rate: {overall['overall_after_game_stop_rate_pct']}%")

    print("\nStop behavior by state")
    for row in summary["stop_behavior"]["by_state"]:
        print(
            f"- {row['state']}: samples={row['samples']}, stops={row['stops']}, "
            f"stop={row['stop_rate_pct']}% "
            f"(lift {row['lift_vs_overall_stop_rate']:+.2f}pp)"
        )

    print("\nLatest-ending session groups")
    for key, label in [
        ("by_weekday", "weekday"),
        ("by_start_hour", "start_hour_bucket"),
        ("by_game_count_bucket", "game_count_bucket"),
        ("by_max_party_size", "max_party_size"),
    ]:
        rows = summary["session_groups"][key]
        rows = [r for r in rows if r["sessions"] >= 5]
        rows.sort(
            key=lambda r: (
                float(r.get("median_end_axis_minutes") or 0),
                r["sessions"],
            ),
            reverse=True,
        )
        print(f"- {label}:")
        for row in rows[:4]:
            group_name = row.get(label)
            print(
                f"  {group_name}: sessions={row['sessions']}, median_end={row['median_end']}, "
                f"win_rate={row['win_rate_pct']}%, avg_games={row['avg_games_per_session']}"
            )

    combos = summary["common_combos_min_12_games"][:8]
    if combos:
        print("\nCommon combos")
        for row in combos:
            print(
                f"- {row['members']}: games={row['games']}, sessions={row['sessions']}, "
                f"win_rate={row['win_rate_pct']}%"
            )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Explore extra patterns in night party sessions.")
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
    summary, session_rows, decision_rows = mine_patterns(
        db_path=db_path,
        timezone_name=args.timezone,
        night_start_hour=int(args.night_start_hour),
        morning_end_hour=int(args.morning_end_hour),
        max_gap_minutes=int(args.max_gap_minutes),
        include_open_current_night=bool(args.include_open_current_night),
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary_path = args.output_dir / "night_party_patterns.json"
    sessions_path = args.output_dir / "night_party_pattern_sessions.csv"
    decisions_path = args.output_dir / "night_party_stop_decisions.csv"
    with summary_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    write_csv(sessions_path, session_rows)
    write_csv(decisions_path, decision_rows)

    print_report(summary)
    print("")
    print(f"Wrote JSON: {summary_path}")
    print(f"Wrote sessions CSV: {sessions_path}")
    print(f"Wrote stop decisions CSV: {decisions_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
