"""Fetch NCAA tournament outcomes for locally archived SWISH seasons."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

from ncaa_selection_app import ESPN_SCOREBOARD_URL, is_enabled
from archive_rankings import latest_completed_season_start_year


PROJECT_ROOT = Path(__file__).resolve().parent
ARCHIVE_ROOT = PROJECT_ROOT / "data" / "archive"
CANCELLED_TOURNAMENT_SEASONS = {2019}
TOURNAMENT_RESULTS_SOURCE = "ESPN and NCAA postseason scoreboards"
ROUND_STAGES = {
    0: "First Four",
    1: "Round of 64",
    2: "Round of 32",
    3: "Sweet 16",
    4: "Elite Eight",
    5: "Final Four",
    6: "Runner-up",
    7: "Champion",
}
TOURNAMENT_GAME_COLUMNS = [
    "date",
    "event_id",
    "event_name",
    "round",
    "round_stage",
    "team",
    "opponent",
    "won",
    "source",
]
NCAA_SCOREBOARD_SUPPLEMENTS = {
    2016: [
        {
            "date": "2017-03-14",
            "event_id": "ncaa-2017-mount-st-marys-new-orleans",
            "event_name": "Mount St. Mary's at New Orleans",
            "round": "First Four",
            "round_stage": 0,
            "teams": [
                ("Mount St. Mary's", "New Orleans", True),
                ("New Orleans", "Mount St. Mary's", False),
            ],
        },
        {
            "date": "2017-03-14",
            "event_id": "ncaa-2017-kansas-state-wake-forest",
            "event_name": "Kansas State at Wake Forest",
            "round": "First Four",
            "round_stage": 0,
            "teams": [
                ("Kansas State", "Wake Forest", True),
                ("Wake Forest", "Kansas State", False),
            ],
        },
    ],
    2020: [
        {
            "date": "2021-03-20",
            "event_id": "ncaa-2021-vcu-oregon-forfeit",
            "event_name": "VCU at Oregon (forfeit)",
            "round": "Round of 64 (forfeit)",
            "round_stage": 1,
            "teams": [
                ("VCU", "Oregon", False),
                ("Oregon", "VCU", True),
            ],
        },
    ],
}


def round_stage(headline: str) -> int:
    normalized = headline.lower()
    if "first four" in normalized:
        return 0
    if "national championship" in normalized:
        return 6
    if "final four" in normalized:
        return 5
    if "elite eight" in normalized or "elite 8" in normalized or "regional final" in normalized:
        return 4
    if "fourth round" in normalized or "4th round" in normalized:
        return 4
    if "sweet 16" in normalized or "regional semifinal" in normalized:
        return 3
    if "third round" in normalized or "3rd round" in normalized:
        return 3
    if "second round" in normalized or "2nd round" in normalized:
        return 2
    if "first round" in normalized or "1st round" in normalized or "round of 64" in normalized:
        return 1
    raise ValueError(f"Unrecognized NCAA tournament round: {headline}")


def fetch_tournament_games(season_start_year: int) -> pd.DataFrame:
    start_date = datetime(season_start_year + 1, 3, 1)
    end_date = datetime(season_start_year + 1, 4, 15)
    date_strings = [
        (start_date + timedelta(days=offset)).strftime("%Y%m%d")
        for offset in range((end_date - start_date).days + 1)
    ]

    def fetch_scoreboard(date_string: str):
        try:
            response = requests.get(
                ESPN_SCOREBOARD_URL,
                params={"dates": date_string, "groups": "50", "limit": "500"},
                timeout=15,
            )
            response.raise_for_status()
            return date_string, response.json()
        except requests.RequestException as exc:
            raise RuntimeError(
                f"ESPN request failed for {date_string}: {exc}"
            ) from exc

    game_rows = []
    with ThreadPoolExecutor(max_workers=6) as executor:
        for date_string, scoreboard in executor.map(fetch_scoreboard, date_strings):
            for event in scoreboard.get("events", []):
                if str(event.get("season", {}).get("type", "")) != "3":
                    continue
                if int(event.get("season", {}).get("year", 0)) != season_start_year + 1:
                    continue
                competitions = event.get("competitions", [])
                if not competitions:
                    continue
                competition = competitions[0]
                if not competition.get("status", {}).get("type", {}).get("completed", False):
                    continue
                headlines = [
                    note.get("headline", "")
                    for note in competition.get("notes", [])
                ]
                championship_headline = next(
                    (
                        headline
                        for headline in headlines
                        if "men's basketball championship" in headline.lower()
                    ),
                    None,
                )
                if championship_headline is None:
                    continue
                stage = round_stage(championship_headline)
                competitors = competition.get("competitors", [])
                if len(competitors) != 2:
                    continue
                parsed_competitors = []
                for competitor in competitors:
                    team_info = competitor.get("team", {})
                    team_name = team_info.get("location") or team_info.get("displayName")
                    parsed_competitors.append({
                        "team": team_name,
                        "won": bool(competitor.get("winner", False)),
                    })
                for team, opponent in (
                    (parsed_competitors[0], parsed_competitors[1]),
                    (parsed_competitors[1], parsed_competitors[0]),
                ):
                    game_rows.append({
                        "date": event.get("date", date_string)[:10],
                        "event_id": event.get("id", ""),
                        "event_name": event.get("name", ""),
                        "round": championship_headline,
                        "round_stage": stage,
                        "team": team["team"],
                        "opponent": opponent["team"],
                        "won": team["won"],
                        "source": "ESPN scoreboard",
                    })

    return pd.DataFrame(game_rows, columns=TOURNAMENT_GAME_COLUMNS)


def supplement_known_scoreboard_omissions(
    tournament_games: pd.DataFrame,
    season_start_year: int,
) -> pd.DataFrame:
    additions = []
    for game in NCAA_SCOREBOARD_SUPPLEMENTS.get(season_start_year, []):
        matching_rows = tournament_games[
            (tournament_games["date"] == game["date"])
            & tournament_games["team"].isin(
                [team for team, _, _ in game["teams"]]
            )
            & tournament_games["opponent"].isin(
                [opponent for _, opponent, _ in game["teams"]]
            )
        ]
        if len(matching_rows) == 2:
            continue
        if not matching_rows.empty:
            raise RuntimeError(
                f"Only one side of {game['event_name']} is present in ESPN data."
            )
        for team, opponent, won in game["teams"]:
            additions.append({
                "date": game["date"],
                "event_id": game["event_id"],
                "event_name": game["event_name"],
                "round": game["round"],
                "round_stage": game["round_stage"],
                "team": team,
                "opponent": opponent,
                "won": won,
                "source": "NCAA scoreboard",
            })
    if not additions:
        return tournament_games
    return pd.concat(
        [tournament_games, pd.DataFrame(additions, columns=TOURNAMENT_GAME_COLUMNS)],
        ignore_index=True,
    )


def build_tournament_results(
    ranked_teams: pd.DataFrame,
    tournament_games: pd.DataFrame,
    season_start_year: int,
) -> pd.DataFrame:
    if tournament_games.empty:
        if season_start_year not in CANCELLED_TOURNAMENT_SEASONS:
            raise RuntimeError(
                f"No NCAA tournament games were found for "
                f"{season_start_year}-{season_start_year + 1}."
            )
        return pd.DataFrame({
            "season_start_year": season_start_year,
            "team": ranked_teams["Team"],
            "tournament_held": False,
            "made_ncaa_tournament": None,
            "tournament_wins": None,
            "round_reached": "Tournament cancelled",
            "round_stage": -1,
            "national_champion": None,
        })

    outcomes = {}
    for row in tournament_games.itertuples():
        outcome = outcomes.setdefault(
            row.team,
            {"wins": 0, "round_stage": -1, "national_champion": False},
        )
        outcome["wins"] += int(row.won)
        reached_stage = 7 if row.round_stage == 6 and row.won else row.round_stage
        outcome["round_stage"] = max(outcome["round_stage"], reached_stage)
        outcome["national_champion"] = (
            outcome["national_champion"] or reached_stage == 7
        )

    result_rows = []
    for team in ranked_teams["Team"]:
        outcome = outcomes.get(team)
        if outcome is None:
            result_rows.append({
                "season_start_year": season_start_year,
                "team": team,
                "tournament_held": True,
                "made_ncaa_tournament": False,
                "tournament_wins": 0,
                "round_reached": "Did not qualify",
                "round_stage": -1,
                "national_champion": False,
            })
            continue
        stage = outcome["round_stage"]
        result_rows.append({
            "season_start_year": season_start_year,
            "team": team,
            "tournament_held": True,
            "made_ncaa_tournament": True,
            "tournament_wins": outcome["wins"],
            "round_reached": ROUND_STAGES[stage],
            "round_stage": stage,
            "national_champion": outcome["national_champion"],
        })
    return pd.DataFrame(result_rows)


def archive_season(season_start_year: int, force: bool = False) -> None:
    season_label = f"{season_start_year}-{str(season_start_year + 1)[-2:]}"
    season_dir = ARCHIVE_ROOT / season_label
    results_path = season_dir / "tournament_results.csv"
    games_path = season_dir / "tournament_games.csv"
    metadata_path = season_dir / "metadata.json"
    metadata = {}
    if metadata_path.is_file():
        with metadata_path.open(encoding="utf-8") as metadata_file:
            metadata = json.load(metadata_file)
    ranking_filename = metadata.get("ranking_file", "top100.csv")
    ranking_path = season_dir / ranking_filename
    if not ranking_path.is_file():
        raise FileNotFoundError(
            f"Missing archived ranking snapshot {ranking_filename} for {season_label}."
        )
    if (
        not force
        and results_path.is_file()
        and metadata.get("tournament_results_source") == TOURNAMENT_RESULTS_SOURCE
    ):
        print(f"{season_label}: tournament outcomes already archived; skipping")
        return

    ranked_teams = pd.read_csv(ranking_path)
    if not force and games_path.is_file():
        tournament_games = pd.read_csv(games_path)
    else:
        tournament_games = supplement_known_scoreboard_omissions(
            fetch_tournament_games(season_start_year),
            season_start_year,
        )
    results = build_tournament_results(
        ranked_teams,
        tournament_games,
        season_start_year,
    )
    results.to_csv(results_path, index=False)
    tournament_games.to_csv(games_path, index=False)

    participant_count = int(results["made_ncaa_tournament"].map(is_enabled).sum())
    tournament_participant_count = (
        int(tournament_games["team"].nunique())
        if not tournament_games.empty
        else 0
    )
    metadata.update({
        "tournament_results_source": TOURNAMENT_RESULTS_SOURCE,
        "tournament_results_status": (
            "NCAA tournament outcomes fetched from ESPN with missing preliminaries supplemented from NCAA; 2020 tournament was cancelled."
            if season_start_year == 2019
            else "NCAA tournament outcomes fetched from ESPN, with known missing preliminary games supplemented from NCAA."
        ),
        "supplemental_ncaa_game_count": int(
            tournament_games["source"].eq("NCAA scoreboard").sum() // 2
        ),
        "ncaa_tournament_game_count": (
            int(tournament_games["event_id"].nunique())
            if not tournament_games.empty
            else 0
        ),
        "ncaa_tournament_participant_count": tournament_participant_count,
        "ranked_team_count": len(ranked_teams),
        "ranked_ncaa_participant_count": participant_count,
        "ranked_ncaa_participant_coverage": (
            round(participant_count / tournament_participant_count, 3)
            if tournament_participant_count
            else None
        ),
        "national_champion_in_ranked_pool": bool(
            results["national_champion"].map(is_enabled).any()
        ),
    })
    metadata.pop("top100_ncaa_participant_count", None)
    metadata.pop("top100_ncaa_participant_coverage", None)
    metadata.pop("national_champion_in_top100", None)
    with metadata_path.open("w", encoding="utf-8") as metadata_file:
        json.dump(metadata, metadata_file, indent=2)
        metadata_file.write("\n")

    print(
        f"{season_label}: saved {participant_count} ranked NCAA participants "
        f"of {tournament_participant_count} tracked teams from "
        f"{metadata['ncaa_tournament_game_count']} tournament games"
    )


def main() -> None:
    latest_completed = latest_completed_season_start_year(datetime.now())
    parser = argparse.ArgumentParser(
        description="Fetch NCAA tournament outcomes for archived SWISH seasons."
    )
    parser.add_argument(
        "--start-season",
        type=int,
        default=latest_completed - 15,
        help="First season start year (default: first of the last 16 completed seasons).",
    )
    parser.add_argument(
        "--season-count",
        type=int,
        default=16,
        help="Number of consecutive seasons to fetch (default: 16).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Refresh tournament outcomes that are already archived.",
    )
    args = parser.parse_args()
    if args.season_count < 1:
        parser.error("--season-count must be at least 1.")
    if args.start_season + args.season_count - 1 > latest_completed:
        parser.error(f"Choose completed seasons through {latest_completed}.")

    for season_start_year in range(
        args.start_season,
        args.start_season + args.season_count,
    ):
        archive_season(season_start_year, force=args.force)


if __name__ == "__main__":
    main()
