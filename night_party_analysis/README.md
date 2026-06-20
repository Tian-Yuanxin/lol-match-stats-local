# Night party analysis

Standalone scripts for checking whether late-night party-session end time is
related to wins and losses in the local SQLite stats database.

Run from the repository root:

```powershell
python night_party_analysis\analyze_night_party.py
```

For a broader exploratory report:

```powershell
python night_party_analysis\explore_patterns.py
```

For Summoner's Rift to ARAM transition behavior:

```powershell
python night_party_analysis\analyze_sr_to_aram.py
```

Default assumptions:

- Database path comes from `config/settings.json`, falling back to
  `database/lol_stats.db`.
- A party game means at least two bound users on the same team.
- Night games start from `20:00` through `05:59` Asia/Shanghai time.
- Consecutive games are grouped into one session when the gap is no more than
  `90` minutes.
- If both teams in one battle contain a party side, the script keeps the larger
  party side and skips exact ties.

Useful variants:

```powershell
python night_party_analysis\analyze_night_party.py --night-start-hour 18
python night_party_analysis\analyze_night_party.py --max-gap-minutes 120
python night_party_analysis\analyze_night_party.py --split-by-members
python night_party_analysis\analyze_night_party.py --output-dir D:\tmp\night_party
```

Outputs:

- `night_party_sessions.csv`: one row per night session, including end time,
  result sequence, final streak, and final bucket.
- `night_party_summary.json`: aggregate comparisons, including final loss
  streak timing and "win one then sleep" sessions.
- `night_party_patterns.json`: exploratory patterns by weekday, start hour,
  party size, final bucket, and after-game stop behavior.
- `night_party_stop_decisions.csv`: one row per game in completed night
  sessions, showing whether the group stopped after that result/state.
- `sr_to_aram_summary.json`: whether SR results relate to the first ARAM start
  time and to next-game switching after an SR game.
- `sr_to_aram_switch_sessions.csv`: one row per SR-then-ARAM night.
- `sr_to_aram_after_sr_decisions.csv`: one row per SR game before the first
  ARAM, with the next-mode decision.
