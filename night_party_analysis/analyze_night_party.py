# -*- coding: utf-8 -*-
"""Analyze late-night party sessions from the local LoL stats SQLite DB.

The script is intentionally standalone: it reads config/settings.json only to
find the database path, then uses SQLite directly. It does not mutate project
tables.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean, median
from typing import Any, Iterable
from zoneinfo import ZoneInfo


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "settings.json"
DEFAULT_DB_PATH = REPO_ROOT / "database" / "lol_stats.db"
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "output"


@dataclass(frozen=True)
class Member:
    user_id: int
    display_name: str


@dataclass(frozen=True)
class PartyGame:
    battle_id: int
    game_id: int
    team_id: int
    start_ms: int
    end_ms: int
    duration_sec: int
    win: int
    queue_id: int | None
    game_mode: str | None
    map_id: int | None
    members: tuple[Member, ...]
    ambiguous_sides_in_battle: int = 1

    @property
    def member_ids(self) -> tuple[int, ...]:
        return tuple(m.user_id for m in self.members)

    @property
    def member_label(self) -> str:
        return "+".join(m.display_name for m in self.members)


@dataclass(frozen=True)
class NightSession:
    session_id: int
    night_date: date
    games: tuple[PartyGame, ...]
    timezone: str


def load_db_path(config_path: Path = DEFAULT_CONFIG_PATH) -> Path:
    if not config_path.is_file():
        return DEFAULT_DB_PATH
    with config_path.open("r", encoding="utf-8") as f:
        settings = json.load(f)
    raw = Path(settings.get("database_path") or DEFAULT_DB_PATH)
    if raw.is_absolute():
        return raw
    return (REPO_ROOT / raw).resolve()


def connect_readonly(db_path: Path) -> sqlite3.Connection:
    uri = f"file:{db_path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=60.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    conn.execute("PRAGMA busy_timeout = 60000")
    return conn


def load_party_games(
    db_path: Path,
    *,
    include_ephemeral: bool,
    min_party_size: int,
    ambiguous_policy: str,
    from_ms: int | None,
    to_ms: int | None,
) -> tuple[list[PartyGame], dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if not include_ephemeral:
        clauses.append("COALESCE(b.ephemeral, 0) = 0")
    if from_ms is not None:
        clauses.append("b.game_creation >= ?")
        params.append(int(from_ms))
    if to_ms is not None:
        clauses.append("b.game_creation <= ?")
        params.append(int(to_ms))
    where_sql = "WHERE " + " AND ".join(clauses) if clauses else ""

    sql = f"""
    SELECT b.id AS battle_id,
           b.game_id,
           b.game_creation,
           b.game_duration,
           b.queue_id,
           b.game_mode,
           b.map_id,
           d.team_id,
           d.win,
           u.id AS user_id,
           u.display_name
    FROM battle_detail d
    JOIN battle b ON b.id = d.battle_id
    JOIN user u ON u.puuid = d.puuid
    {where_sql}
    ORDER BY b.game_creation ASC, b.id ASC, d.team_id ASC, u.id ASC
    """

    grouped: dict[tuple[int, int], list[sqlite3.Row]] = defaultdict(list)
    with connect_readonly(db_path) as conn:
        for row in conn.execute(sql, params).fetchall():
            grouped[(int(row["battle_id"]), int(row["team_id"]))].append(row)

    party_sides: list[PartyGame] = []
    for (battle_id, team_id), rows in grouped.items():
        members_by_id: dict[int, str] = {}
        for row in rows:
            members_by_id[int(row["user_id"])] = str(row["display_name"] or row["user_id"])
        if len(members_by_id) < min_party_size:
            continue

        first = rows[0]
        start_ms = int(first["game_creation"] or 0)
        duration_sec = max(0, int(first["game_duration"] or 0))
        members = tuple(
            Member(user_id=uid, display_name=members_by_id[uid])
            for uid in sorted(members_by_id)
        )
        party_sides.append(
            PartyGame(
                battle_id=battle_id,
                game_id=int(first["game_id"]),
                team_id=team_id,
                start_ms=start_ms,
                end_ms=start_ms + duration_sec * 1000,
                duration_sec=duration_sec,
                win=int(first["win"]),
                queue_id=int(first["queue_id"]) if first["queue_id"] is not None else None,
                game_mode=str(first["game_mode"]) if first["game_mode"] is not None else None,
                map_id=int(first["map_id"]) if first["map_id"] is not None else None,
                members=members,
            )
        )

    sides_by_battle: dict[int, list[PartyGame]] = defaultdict(list)
    for side in party_sides:
        sides_by_battle[side.battle_id].append(side)

    games: list[PartyGame] = []
    ambiguous_battles = 0
    skipped_ambiguous = 0
    resolved_ambiguous = 0

    for _battle_id, sides in sides_by_battle.items():
        if len(sides) == 1 or ambiguous_policy == "keep":
            games.extend(
                PartyGame(**{**side.__dict__, "ambiguous_sides_in_battle": len(sides)})
                for side in sides
            )
            if len(sides) > 1:
                ambiguous_battles += 1
            continue

        ambiguous_battles += 1
        if ambiguous_policy == "skip":
            skipped_ambiguous += 1
            continue

        ranked = sorted(
            sides,
            key=lambda x: (len(x.members), x.team_id),
            reverse=True,
        )
        if len(ranked) >= 2 and len(ranked[0].members) == len(ranked[1].members):
            skipped_ambiguous += 1
            continue
        side = ranked[0]
        games.append(PartyGame(**{**side.__dict__, "ambiguous_sides_in_battle": len(sides)}))
        resolved_ambiguous += 1

    games.sort(key=lambda g: (g.start_ms, g.battle_id, g.team_id))
    meta = {
        "db_path": str(db_path),
        "party_sides": len(party_sides),
        "party_games_after_ambiguity_policy": len(games),
        "distinct_party_battles": len(sides_by_battle),
        "ambiguous_battles": ambiguous_battles,
        "ambiguous_policy": ambiguous_policy,
        "ambiguous_battles_skipped": skipped_ambiguous,
        "ambiguous_battles_resolved": resolved_ambiguous,
        "min_party_size": min_party_size,
        "include_ephemeral": include_ephemeral,
    }
    return games, meta


def local_dt(ms: int, tz: ZoneInfo) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz)


def night_date_for(
    dt: datetime,
    *,
    night_start_hour: int,
    morning_end_hour: int,
) -> date | None:
    hour = dt.hour
    if night_start_hour == morning_end_hour:
        return dt.date()
    if night_start_hour < morning_end_hour:
        if night_start_hour <= hour < morning_end_hour:
            return dt.date()
        return None
    if hour >= night_start_hour:
        return dt.date()
    if hour < morning_end_hour:
        return dt.date() - timedelta(days=1)
    return None


def build_sessions(
    games: Iterable[PartyGame],
    *,
    timezone_name: str,
    night_start_hour: int,
    morning_end_hour: int,
    max_gap_minutes: int,
    split_by_members: bool,
) -> tuple[list[NightSession], int]:
    tz = ZoneInfo(timezone_name)
    night_games: list[tuple[PartyGame, date]] = []
    skipped_day_games = 0
    for game in games:
        nd = night_date_for(
            local_dt(game.start_ms, tz),
            night_start_hour=night_start_hour,
            morning_end_hour=morning_end_hour,
        )
        if nd is None:
            skipped_day_games += 1
            continue
        night_games.append((game, nd))

    sessions: list[NightSession] = []
    current: list[PartyGame] = []
    current_night: date | None = None
    last_end_ms: int | None = None
    session_id = 1

    for game, nd in night_games:
        gap_min = (
            math.inf
            if last_end_ms is None
            else (game.start_ms - last_end_ms) / 60000.0
        )
        split = (
            not current
            or current_night != nd
            or gap_min > max_gap_minutes
            or (
                split_by_members
                and current
                and current[-1].member_ids != game.member_ids
            )
        )
        if split:
            if current and current_night is not None:
                sessions.append(
                    NightSession(
                        session_id=session_id,
                        night_date=current_night,
                        games=tuple(current),
                        timezone=timezone_name,
                    )
                )
                session_id += 1
            current = [game]
            current_night = nd
        else:
            current.append(game)
        last_end_ms = max(game.end_ms, game.start_ms)

    if current and current_night is not None:
        sessions.append(
            NightSession(
                session_id=session_id,
                night_date=current_night,
                games=tuple(current),
                timezone=timezone_name,
            )
        )
    return sessions, skipped_day_games


def night_axis_minutes(ms: int, tz: ZoneInfo) -> float:
    dt = local_dt(ms, tz)
    value = dt.hour * 60 + dt.minute + dt.second / 60
    if dt.hour < 12:
        value += 24 * 60
    return value


def format_axis_minutes(value: float) -> str:
    minutes = int(round(value))
    hour = (minutes // 60) % 24
    minute = minutes % 60
    return f"{hour:02d}:{minute:02d}"


def result_sequence(games: Iterable[PartyGame]) -> str:
    return "".join("W" if g.win else "L" for g in games)


def signed_ending_streak(seq: str) -> int:
    if not seq:
        return 0
    last = seq[-1]
    run = 0
    for ch in reversed(seq):
        if ch == last:
            run += 1
        else:
            break
    return run if last == "W" else -run


def longest_run(seq: str, target: str) -> int:
    best = 0
    cur = 0
    for ch in seq:
        if ch == target:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    return best


def final_bucket(seq: str) -> str:
    streak = signed_ending_streak(seq)
    if not seq:
        return "empty"
    if len(seq) == 1 and seq == "W":
        return "single_win"
    if len(seq) == 1 and seq == "L":
        return "single_loss"
    if streak == 1 and "L" in seq[:-1]:
        return "win_one_then_sleep"
    if streak > 1:
        return "ended_on_win_streak"
    if streak == -1:
        return "ended_on_single_loss"
    return "ended_on_loss_streak"


def session_to_row(session: NightSession) -> dict[str, Any]:
    tz = ZoneInfo(session.timezone)
    games = list(session.games)
    seq = result_sequence(games)
    wins = sum(g.win for g in games)
    losses = len(games) - wins
    start_ms = min(g.start_ms for g in games)
    end_ms = max(max(g.end_ms, g.start_ms) for g in games)
    start_dt = local_dt(start_ms, tz)
    end_dt = local_dt(end_ms, tz)
    member_sets = sorted({g.member_label for g in games})
    ambiguous_games = sum(1 for g in games if g.ambiguous_sides_in_battle > 1)

    return {
        "session_id": session.session_id,
        "night_date": session.night_date.isoformat(),
        "start_local": start_dt.isoformat(timespec="minutes"),
        "end_local": end_dt.isoformat(timespec="minutes"),
        "end_clock": format_axis_minutes(night_axis_minutes(end_ms, tz)),
        "end_axis_minutes": round(night_axis_minutes(end_ms, tz), 2),
        "games": len(games),
        "wins": wins,
        "losses": losses,
        "win_rate_pct": round(wins / len(games) * 100, 2) if games else 0.0,
        "result_sequence": seq,
        "ending_streak": signed_ending_streak(seq),
        "longest_loss_streak": longest_run(seq, "L"),
        "longest_win_streak": longest_run(seq, "W"),
        "final_bucket": final_bucket(seq),
        "ended_after_win": int(seq.endswith("W")),
        "ended_after_loss": int(seq.endswith("L")),
        "member_sets": "; ".join(member_sets),
        "game_ids": ",".join(str(g.game_id) for g in games),
        "ambiguous_games": ambiguous_games,
    }


def pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 2 or len(xs) != len(ys):
        return None
    mx = mean(xs)
    my = mean(ys)
    dx = [x - mx for x in xs]
    dy = [y - my for y in ys]
    denom_x = math.sqrt(sum(x * x for x in dx))
    denom_y = math.sqrt(sum(y * y for y in dy))
    if denom_x == 0 or denom_y == 0:
        return None
    return sum(x * y for x, y in zip(dx, dy)) / (denom_x * denom_y)


def average_or_none(values: list[float]) -> float | None:
    return mean(values) if values else None


def median_or_none(values: list[float]) -> float | None:
    return median(values) if values else None


def end_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    values = [float(r["end_axis_minutes"]) for r in rows]
    if not values:
        return {
            "sessions": 0,
            "avg_end": None,
            "median_end": None,
            "earliest_end": None,
            "latest_end": None,
        }
    return {
        "sessions": len(rows),
        "avg_end": format_axis_minutes(mean(values)),
        "median_end": format_axis_minutes(median(values)),
        "earliest_end": format_axis_minutes(min(values)),
        "latest_end": format_axis_minutes(max(values)),
        "avg_end_axis_minutes": round(mean(values), 2),
        "median_end_axis_minutes": round(median(values), 2),
    }


def summarize(rows: list[dict[str, Any]], meta: dict[str, Any]) -> dict[str, Any]:
    by_bucket: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_bucket[str(row["final_bucket"])].append(row)

    end_values = [float(r["end_axis_minutes"]) for r in rows]
    win_rates = [float(r["win_rate_pct"]) for r in rows]
    losses = [float(r["losses"]) for r in rows]
    games = [float(r["games"]) for r in rows]

    loss_streak_rows = [r for r in rows if int(r["ending_streak"]) <= -2]
    not_loss_streak_rows = [r for r in rows if int(r["ending_streak"]) > -2]
    loss_streak_avg = average_or_none([float(r["end_axis_minutes"]) for r in loss_streak_rows])
    other_avg = average_or_none([float(r["end_axis_minutes"]) for r in not_loss_streak_rows])
    loss_streak_median = median_or_none([float(r["end_axis_minutes"]) for r in loss_streak_rows])
    other_median = median_or_none([float(r["end_axis_minutes"]) for r in not_loss_streak_rows])

    end_hour_counter: Counter[str] = Counter()
    for value in end_values:
        hour = int(value // 60)
        label = f"{hour % 24:02d}:00-{hour % 24:02d}:59"
        end_hour_counter[label] += 1

    bucket_stats = {
        bucket: end_stats(bucket_rows)
        for bucket, bucket_rows in sorted(by_bucket.items())
    }

    summary = {
        "meta": meta,
        "overall": {
            **end_stats(rows),
            "total_games_in_sessions": sum(int(r["games"]) for r in rows),
            "avg_games_per_session": round(mean(games), 2) if games else 0.0,
        },
        "relationships": {
            "end_time_vs_win_rate_pearson": (
                round(pearson(end_values, win_rates), 4)
                if pearson(end_values, win_rates) is not None
                else None
            ),
            "end_time_vs_loss_count_pearson": (
                round(pearson(end_values, losses), 4)
                if pearson(end_values, losses) is not None
                else None
            ),
            "end_time_vs_games_pearson": (
                round(pearson(end_values, games), 4)
                if pearson(end_values, games) is not None
                else None
            ),
            "final_loss_streak_ge2": {
                "sessions": len(loss_streak_rows),
                "avg_end": format_axis_minutes(loss_streak_avg) if loss_streak_avg is not None else None,
                "median_end": format_axis_minutes(loss_streak_median) if loss_streak_median is not None else None,
            },
            "not_final_loss_streak_ge2": {
                "sessions": len(not_loss_streak_rows),
                "avg_end": format_axis_minutes(other_avg) if other_avg is not None else None,
                "median_end": format_axis_minutes(other_median) if other_median is not None else None,
            },
            "loss_streak_avg_delta_minutes": (
                round(loss_streak_avg - other_avg, 2)
                if loss_streak_avg is not None and other_avg is not None
                else None
            ),
            "loss_streak_median_delta_minutes": (
                round(loss_streak_median - other_median, 2)
                if loss_streak_median is not None and other_median is not None
                else None
            ),
            "win_one_then_sleep": {
                **end_stats(by_bucket.get("win_one_then_sleep", [])),
                "share_of_sessions_pct": round(
                    len(by_bucket.get("win_one_then_sleep", [])) / len(rows) * 100,
                    2,
                )
                if rows
                else 0.0,
            },
            "ended_after_win": end_stats([r for r in rows if int(r["ended_after_win"])]),
            "ended_after_loss": end_stats([r for r in rows if int(r["ended_after_loss"])]),
        },
        "final_bucket_stats": bucket_stats,
        "end_hour_distribution": [
            {"hour_bucket": k, "sessions": v}
            for k, v in sorted(end_hour_counter.items())
        ],
    }
    return summary


def write_outputs(
    output_dir: Path,
    rows: list[dict[str, Any]],
    summary: dict[str, Any],
) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "night_party_sessions.csv"
    json_path = output_dir / "night_party_summary.json"

    fieldnames = list(rows[0].keys()) if rows else [
        "session_id",
        "night_date",
        "start_local",
        "end_local",
        "end_clock",
        "games",
        "wins",
        "losses",
        "win_rate_pct",
        "result_sequence",
        "ending_streak",
        "final_bucket",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    with json_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    return csv_path, json_path


def print_report(rows: list[dict[str, Any]], summary: dict[str, Any], top: int) -> None:
    overall = summary["overall"]
    rel = summary["relationships"]
    print("Night party session analysis")
    print(f"- Sessions: {overall['sessions']}")
    print(f"- Games in sessions: {overall['total_games_in_sessions']}")
    print(f"- Average end: {overall['avg_end']}; median end: {overall['median_end']}")
    print(f"- Earliest/latest end: {overall['earliest_end']} / {overall['latest_end']}")
    print(
        "- Final loss streak >=2: "
        f"{rel['final_loss_streak_ge2']['sessions']} sessions, "
        f"median {rel['final_loss_streak_ge2']['median_end']} "
        f"(delta vs others {rel['loss_streak_median_delta_minutes']} min)"
    )
    print(
        "- Win-one-then-sleep: "
        f"{rel['win_one_then_sleep']['sessions']} sessions "
        f"({rel['win_one_then_sleep']['share_of_sessions_pct']}%), "
        f"median {rel['win_one_then_sleep']['median_end']}"
    )
    print(
        "- End-time correlations: "
        f"win_rate={rel['end_time_vs_win_rate_pearson']}, "
        f"loss_count={rel['end_time_vs_loss_count_pearson']}, "
        f"games={rel['end_time_vs_games_pearson']}"
    )
    if top > 0 and rows:
        print("")
        print(f"Latest {min(top, len(rows))} sessions")
        for row in rows[-top:]:
            print(
                f"- {row['night_date']} end {row['end_clock']} "
                f"games={row['games']} seq={row['result_sequence']} "
                f"bucket={row['final_bucket']}"
            )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze how late-night party session end time relates to wins/losses."
    )
    parser.add_argument("--db", type=Path, default=None, help="SQLite DB path. Defaults to config/settings.json.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--timezone", default="Asia/Shanghai")
    parser.add_argument("--night-start-hour", type=int, default=20)
    parser.add_argument("--morning-end-hour", type=int, default=6)
    parser.add_argument("--max-gap-minutes", type=int, default=90)
    parser.add_argument("--min-party-size", type=int, default=2)
    parser.add_argument(
        "--ambiguous-policy",
        choices=("largest", "skip", "keep"),
        default="largest",
        help="How to handle battles where both teams contain a party side.",
    )
    parser.add_argument("--include-ephemeral", action="store_true")
    parser.add_argument("--split-by-members", action="store_true")
    parser.add_argument("--from-ms", type=int, default=None)
    parser.add_argument("--to-ms", type=int, default=None)
    parser.add_argument("--top-sessions", type=int, default=8)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not 0 <= args.night_start_hour <= 23:
        raise SystemExit("--night-start-hour must be 0..23")
    if not 0 <= args.morning_end_hour <= 23:
        raise SystemExit("--morning-end-hour must be 0..23")
    if args.max_gap_minutes < 1:
        raise SystemExit("--max-gap-minutes must be positive")
    if args.min_party_size < 2:
        raise SystemExit("--min-party-size must be at least 2")

    db_path = (args.db or load_db_path()).resolve()
    games, meta = load_party_games(
        db_path,
        include_ephemeral=bool(args.include_ephemeral),
        min_party_size=int(args.min_party_size),
        ambiguous_policy=str(args.ambiguous_policy),
        from_ms=args.from_ms,
        to_ms=args.to_ms,
    )
    sessions, skipped_day_games = build_sessions(
        games,
        timezone_name=str(args.timezone),
        night_start_hour=int(args.night_start_hour),
        morning_end_hour=int(args.morning_end_hour),
        max_gap_minutes=int(args.max_gap_minutes),
        split_by_members=bool(args.split_by_members),
    )
    rows = [session_to_row(s) for s in sessions]
    meta.update(
        {
            "timezone": str(args.timezone),
            "night_start_hour": int(args.night_start_hour),
            "morning_end_hour": int(args.morning_end_hour),
            "max_gap_minutes": int(args.max_gap_minutes),
            "split_by_members": bool(args.split_by_members),
            "night_games": sum(int(r["games"]) for r in rows),
            "day_games_skipped_by_night_window": skipped_day_games,
        }
    )
    summary = summarize(rows, meta)
    csv_path, json_path = write_outputs(args.output_dir, rows, summary)
    summary["meta"]["csv_output"] = str(csv_path)
    summary["meta"]["json_output"] = str(json_path)
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print_report(rows, summary, int(args.top_sessions))
    print("")
    print(f"Wrote CSV: {csv_path}")
    print(f"Wrote JSON: {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
