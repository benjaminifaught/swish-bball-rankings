"""Build a local, ignored archive of SWISH season rankings."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from ncaa_selection_app import (
    basketball_season_date_bounds,
    fetch_espn_basketball_season,
    latest_started_basketball_season_year,
    run_selection_model,
)


PROJECT_ROOT = Path(__file__).resolve().parent
ARCHIVE_ROOT = PROJECT_ROOT / "data" / "archive"
DEFAULT_TEAM_COUNT = 200
DEFAULT_SEASON_COUNT = 16


def latest_completed_season_start_year(today: datetime) -> int:
    latest_started_year = latest_started_basketball_season_year(today)
    latest_started_season_end = datetime(latest_started_year + 1, 4, 15)
    return (
        latest_started_year
        if today >= latest_started_season_end
        else latest_started_year - 1
    )


def archive_season(
    season_start_year: int,
    force: bool = False,
) -> None:
    season_label = f"{season_start_year}-{str(season_start_year + 1)[-2:]}"
    season_dir = ARCHIVE_ROOT / season_label
    season_dir.mkdir(parents=True, exist_ok=True)
    ranking_filename = f"top{DEFAULT_TEAM_COUNT}.csv"
    metadata_path = season_dir / "metadata.json"
    expected_files = (
        "teams.csv",
        "games.csv",
        ranking_filename,
        "tournament_results.csv",
        "metadata.json",
    )
    if not force and all((season_dir / filename).is_file() for filename in expected_files):
        with metadata_path.open(encoding="utf-8") as metadata_file:
            metadata = json.load(metadata_file)
        if (
            metadata.get("ranking_file") == ranking_filename
            and int(metadata.get("ranked_team_count", 0)) == DEFAULT_TEAM_COUNT
        ):
            print(f"{season_label}: already archived; skipping")
            return

    teams_path = season_dir / "teams.csv"
    games_path = season_dir / "games.csv"
    if not force and teams_path.is_file() and games_path.is_file():
        teams_df = pd.read_csv(teams_path).drop(
            columns=["season_start_year"],
            errors="ignore",
        )
        games_df = pd.read_csv(games_path).drop(
            columns=["season_start_year"],
            errors="ignore",
        )
    else:
        teams_df, games_df = fetch_espn_basketball_season(
            season_start_year,
            output_dir=str(season_dir),
            include_current_roster=False,
        )
    if games_df.empty:
        raise RuntimeError(f"No completed ESPN games were found for {season_label}.")

    board = run_selection_model(teams_df, games_df, season_start_year)
    ranked_teams = board.nsmallest(DEFAULT_TEAM_COUNT, "Overall_Rank").copy()
    teams_df.insert(0, "season_start_year", season_start_year)
    games_df.insert(0, "season_start_year", season_start_year)
    ranked_teams.insert(0, "season_start_year", season_start_year)
    teams_df.to_csv(season_dir / "teams.csv", index=False)
    games_df.to_csv(season_dir / "games.csv", index=False)
    ranked_teams.to_csv(season_dir / ranking_filename, index=False)

    tournament_results = pd.DataFrame({
        "season_start_year": [season_start_year] * len(ranked_teams),
        "team": ranked_teams["Team"],
        "made_ncaa_tournament": [""] * len(ranked_teams),
        "tournament_wins": [""] * len(ranked_teams),
        "round_reached": [""] * len(ranked_teams),
        "national_champion": [""] * len(ranked_teams),
    })
    tournament_results.to_csv(season_dir / "tournament_results.csv", index=False)

    start_date, end_date = basketball_season_date_bounds(season_start_year)
    metadata = {
        "season": season_label,
        "season_start_year": season_start_year,
        "source": "ESPN public scoreboard API",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "season_date_range": [
            start_date.strftime("%Y-%m-%d"),
            end_date.strftime("%Y-%m-%d"),
        ],
        "team_count": len(teams_df),
        "team_game_rows": len(games_df),
        "ranking_file": ranking_filename,
        "ranked_team_count": len(ranked_teams),
        "ranking_basis": (
            f"Top {DEFAULT_TEAM_COUNT} by SWISH Overall_Rank using completed regular-season and "
            "conference-tournament games; NCAA postseason games are excluded."
        ),
        "tournament_results_status": (
            "Labels in tournament_results.csv are blank and require verification."
        ),
    }
    with metadata_path.open("w", encoding="utf-8") as metadata_file:
        json.dump(metadata, metadata_file, indent=2)
        metadata_file.write("\n")

    print(
        f"{season_label}: archived {len(ranked_teams)} ranked teams from "
        f"{len(games_df) // 2} completed games"
    )


def main() -> None:
    today = datetime.now()
    latest_completed = latest_completed_season_start_year(today)
    parser = argparse.ArgumentParser(
        description="Archive SWISH rankings for completed seasons."
    )
    parser.add_argument(
        "--start-season",
        type=int,
        help="First season start year; defaults to the first of the last 16 completed seasons.",
    )
    parser.add_argument(
        "--season-count",
        type=int,
        default=DEFAULT_SEASON_COUNT,
        help=f"Number of consecutive seasons to archive (default: {DEFAULT_SEASON_COUNT}).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-fetch and replace any seasons that are already archived.",
    )
    args = parser.parse_args()
    if args.season_count < 1:
        parser.error("--season-count must be at least 1.")

    start_season = (
        args.start_season
        if args.start_season is not None
        else latest_completed - args.season_count + 1
    )
    end_season = start_season + args.season_count - 1
    if start_season < 2010 or end_season > latest_completed:
        parser.error(
            f"Choose completed seasons from 2010 through {latest_completed}."
        )

    ARCHIVE_ROOT.mkdir(parents=True, exist_ok=True)
    for season_start_year in range(start_season, end_season + 1):
        archive_season(season_start_year, force=args.force)


if __name__ == "__main__":
    main()
