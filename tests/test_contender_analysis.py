import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from archive_rankings import archive_season
from archive_tournament_results import (
    build_tournament_results,
    round_stage,
    supplement_known_scoreboard_omissions,
)
from ncaa_selection_app import (
    archived_ranking_path,
    build_bubble_figure,
    build_bubble_highlight_summary,
    build_contender_match_rows,
    build_contender_profile_interpretation,
    build_contender_profile_rows,
    build_contender_rate_figure,
    build_conference_projection_figure,
    conference_selection_from_click,
)


class TournamentOutcomeTests(unittest.TestCase):
    def test_round_headlines_map_to_advancement_stages(self):
        examples = {
            "Men's Basketball Championship - East Region - First Four": 0,
            "Men's Basketball Championship - East Region - 1st Round": 1,
            "Men's Basketball Championship - East Region - 2nd Round": 2,
            "Men's Basketball Championship - Southeast Region - 3rd Round at Washington": 3,
            "Men's Basketball Championship - Southeast Region - 4th Round at Washington": 4,
            "Men's Basketball Championship - East Region - Sweet 16": 3,
            "Men's Basketball Championship - East Region - Elite 8": 4,
            "Men's Basketball Championship - Final Four": 5,
            "Men's Basketball Championship - National Championship": 6,
        }
        for headline, expected_stage in examples.items():
            with self.subTest(headline=headline):
                self.assertEqual(round_stage(headline), expected_stage)

    def test_finalists_and_nonparticipants_receive_distinct_outcomes(self):
        top100 = pd.DataFrame({"Team": ["Champion", "Runner-up", "Other"]})
        tournament_games = pd.DataFrame([
            {"team": "Champion", "won": True, "round_stage": 5},
            {"team": "Runner-up", "won": False, "round_stage": 5},
            {"team": "Champion", "won": True, "round_stage": 6},
            {"team": "Runner-up", "won": False, "round_stage": 6},
        ])

        results = build_tournament_results(top100, tournament_games, 2025).set_index("team")

        self.assertEqual(results.loc["Champion", "round_reached"], "Champion")
        self.assertEqual(results.loc["Champion", "tournament_wins"], 2)
        self.assertEqual(results.loc["Runner-up", "round_reached"], "Runner-up")
        self.assertFalse(results.loc["Runner-up", "national_champion"])
        self.assertFalse(results.loc["Other", "made_ncaa_tournament"])

    def test_cancelled_tournament_is_unobserved(self):
        top100 = pd.DataFrame({"Team": ["Team A"]})
        no_games = pd.DataFrame(columns=["team", "won", "round_stage"])

        results = build_tournament_results(top100, no_games, 2019)

        self.assertFalse(results.loc[0, "tournament_held"])
        self.assertTrue(pd.isna(results.loc[0, "made_ncaa_tournament"]))

    def test_known_missing_and_forfeit_games_are_supplemented(self):
        empty_games = pd.DataFrame(columns=[
            "date",
            "event_id",
            "event_name",
            "round",
            "round_stage",
            "team",
            "opponent",
            "won",
            "source",
        ])

        first_four = supplement_known_scoreboard_omissions(empty_games, 2016)
        first_four_outcomes = build_tournament_results(
            pd.DataFrame({"Team": ["Kansas State", "Wake Forest"]}),
            first_four,
            2016,
        ).set_index("team")
        self.assertEqual(first_four_outcomes.loc["Kansas State", "tournament_wins"], 1)
        self.assertEqual(first_four_outcomes.loc["Wake Forest", "round_reached"], "First Four")

        forfeit = supplement_known_scoreboard_omissions(empty_games, 2020)
        forfeit_outcomes = build_tournament_results(
            pd.DataFrame({"Team": ["VCU", "Oregon"]}),
            forfeit,
            2020,
        ).set_index("team")
        self.assertEqual(forfeit_outcomes.loc["VCU", "round_stage"], 1)
        self.assertEqual(forfeit_outcomes.loc["Oregon", "tournament_wins"], 1)


class ContenderProfileTests(unittest.TestCase):
    def setUp(self):
        self.history = pd.DataFrame([
            {
                "season_start_year": 2025,
                "Overall_Rank": 1,
                "Selection_Score": 90.0,
                "Colley_Rank": 1,
                "Colley_SOS": 0.7,
                "Record": "30-5",
                "Win_Pct": 30 / 35,
                "tournament_held": True,
                "made_ncaa_tournament": True,
                "round_stage": 7,
            },
            {
                "season_start_year": 2025,
                "Overall_Rank": 11,
                "Selection_Score": 70.0,
                "Colley_Rank": 10,
                "Colley_SOS": 0.68,
                "Record": "28-7",
                "Win_Pct": 28 / 35,
                "tournament_held": True,
                "made_ncaa_tournament": True,
                "round_stage": 5,
            },
            {
                "season_start_year": 2025,
                "Overall_Rank": 26,
                "Selection_Score": 50.0,
                "Colley_Rank": 25,
                "Colley_SOS": 0.65,
                "Record": "24-11",
                "Win_Pct": 24 / 35,
                "tournament_held": True,
                "made_ncaa_tournament": True,
                "round_stage": 3,
            },
            {
                "season_start_year": 2025,
                "Overall_Rank": 51,
                "Selection_Score": 30.0,
                "Colley_Rank": 50,
                "Colley_SOS": 0.6,
                "Record": "20-15",
                "Win_Pct": 20 / 35,
                "tournament_held": True,
                "made_ncaa_tournament": False,
                "round_stage": -1,
            },
        ])

    def test_profiles_include_expected_advancement_cohorts(self):
        profiles = build_contender_profile_rows(self.history)

        self.assertEqual(
            [row["Team_Seasons"] for row in profiles],
            [4, 3, 2, 2, 1],
        )
        self.assertEqual(profiles[-1]["Median_SWISH_Rank"], 1.0)

    def test_interpretation_explains_profile_medians_and_cohort_sizes(self):
        profiles = build_contender_profile_rows(self.history)

        interpretation = build_contender_profile_interpretation(profiles)

        self.assertIn("2 team-seasons", interpretation["final_four"])
        self.assertIn("median SWISH rank #6", interpretation["final_four"])
        self.assertIn("Selection Score 80.00", interpretation["final_four"])
        self.assertIn("win rate 82.9%", interpretation["final_four"])
        self.assertIn("1 team-seasons", interpretation["champions"])
        self.assertIn("4 team-seasons", interpretation["top_200"])

        empty_interpretation = build_contender_profile_interpretation([])
        self.assertIn("No observed team-seasons", empty_interpretation["final_four"])

    def test_rank_band_chart_includes_rank_101_to_200_in_denominator(self):
        history = pd.concat([
            self.history,
            pd.DataFrame([{
                "season_start_year": 2025,
                "Overall_Rank": 101,
                "Selection_Score": 10.0,
                "Colley_Rank": 100,
                "Colley_SOS": 0.55,
                "Record": "19-16",
                "Win_Pct": 19 / 35,
                "tournament_held": True,
                "made_ncaa_tournament": True,
                "round_stage": 4,
            }]),
        ], ignore_index=True)
        figure = build_contender_rate_figure(history, "final-four")
        counts = figure.data[0].customdata

        self.assertEqual(int(counts[:, 0].sum()), 2)
        self.assertEqual(int(counts[:, 1].sum()), 5)
        self.assertEqual(int(counts[-1, 1]), 1)
        self.assertEqual(
            list(figure.data[0].x),
            ["1-10", "11-25", "26-50", "51-100", "101-200"],
        )


class ArchiveRankingTests(unittest.TestCase):
    def test_archive_loader_prefers_metadata_selected_ranking_snapshot(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            season_dir = Path(temp_dir) / "2025-26"
            season_dir.mkdir()
            (season_dir / "top100.csv").touch()
            (season_dir / "top200.csv").touch()
            (season_dir / "metadata.json").write_text(
                json.dumps({"ranking_file": "top200.csv"}),
                encoding="utf-8",
            )

            self.assertEqual(
                archived_ranking_path(season_dir),
                season_dir / "top200.csv",
            )

    def test_top200_archive_reuses_saved_inputs_without_refetching(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            archive_root = Path(temp_dir)
            season_dir = archive_root / "2010-11"
            season_dir.mkdir()
            pd.DataFrame({
                "season_start_year": [2010],
                "team": ["Team A"],
            }).to_csv(season_dir / "teams.csv", index=False)
            pd.DataFrame({
                "season_start_year": [2010, 2010],
                "date": ["20101101", "20101101"],
                "team": ["Team A", "Team B"],
                "opponent": ["Team B", "Team A"],
            }).to_csv(season_dir / "games.csv", index=False)
            board = pd.DataFrame({
                "Team": [f"Team {rank}" for rank in range(1, 206)],
                "Overall_Rank": list(range(1, 206)),
            })

            with patch("archive_rankings.ARCHIVE_ROOT", archive_root), \
                    patch("archive_rankings.run_selection_model", return_value=board), \
                    patch("archive_rankings.fetch_espn_basketball_season") as fetch, \
                    patch(
                        "archive_rankings.basketball_season_date_bounds",
                        return_value=(
                            pd.Timestamp("2010-11-01"),
                            pd.Timestamp("2011-04-15"),
                        ),
                    ):
                archive_season(2010)

            fetch.assert_not_called()
            archived = pd.read_csv(season_dir / "top200.csv")
            outcomes = pd.read_csv(season_dir / "tournament_results.csv")
            metadata = json.loads((season_dir / "metadata.json").read_text())
            self.assertEqual(len(archived), 200)
            self.assertEqual(len(outcomes), 200)
            self.assertEqual(metadata["ranking_file"], "top200.csv")
            self.assertEqual(metadata["ranked_team_count"], 200)


class ContenderMatchTests(unittest.TestCase):
    def test_current_teams_are_ranked_by_distance_from_final_four_profile(self):
        history = pd.DataFrame([
            {
                "Overall_Rank": 1,
                "Selection_Score": 90.0,
                "Colley_Rank": 1,
                "Colley_SOS": 0.7,
                "Win_Pct": 0.9,
                "tournament_held": True,
                "round_stage": 5,
            },
            {
                "Overall_Rank": 2,
                "Selection_Score": 80.0,
                "Colley_Rank": 2,
                "Colley_SOS": 0.6,
                "Win_Pct": 0.8,
                "tournament_held": True,
                "round_stage": 5,
            },
            {
                "Overall_Rank": 3,
                "Selection_Score": 70.0,
                "Colley_Rank": 3,
                "Colley_SOS": 0.5,
                "Win_Pct": 0.7,
                "tournament_held": True,
                "round_stage": 6,
            },
            {
                "Overall_Rank": 50,
                "Selection_Score": 20.0,
                "Colley_Rank": 50,
                "Colley_SOS": 0.4,
                "Win_Pct": 0.5,
                "tournament_held": True,
                "round_stage": 1,
            },
        ])
        current_board = pd.DataFrame([
            {
                "Overall_Rank": 2,
                "Team": "Archetype Match",
                "Conference": "A",
                "Selection_Score": 80.0,
                "Colley_Rank": 2,
                "Colley_SOS": 0.6,
                "Record": "8-2",
            },
            {
                "Overall_Rank": 50,
                "Team": "Distant Profile",
                "Conference": "B",
                "Selection_Score": 20.0,
                "Colley_Rank": 50,
                "Colley_SOS": 0.4,
                "Record": "5-5",
            },
        ])

        matches = build_contender_match_rows(history, current_board)

        self.assertEqual(matches[0]["Team"], "Archetype Match")
        self.assertEqual(matches[0]["Archetype_Fit"], 100.0)
        self.assertGreater(
            matches[0]["Archetype_Fit"],
            matches[1]["Archetype_Fit"],
        )
        self.assertEqual(matches[0]["Win_Pct"], "80.0%")


class SelectionBoardChartTests(unittest.TestCase):
    def test_conference_projection_chart_uses_projected_counts(self):
        summary = pd.DataFrame([
            {"Conference": "Alpha", "Projected_Teams": 2},
            {"Conference": "Beta", "Projected_Teams": 0},
            {"Conference": "Gamma", "Projected_Teams": 1},
            {"Conference": "Delta", "Projected_Teams": 1},
        ])

        figure = build_conference_projection_figure(summary)

        self.assertEqual(list(figure.data[0].y), ["Alpha", "All others"])
        self.assertEqual(list(figure.data[0].x), [2, 1])
        self.assertEqual(
            list(figure.data[0].customdata[:, 0]),
            [
                "One conference",
                "2 single-bid conferences, each with 1 projected team",
            ],
        )

    def test_all_others_highlights_teams_from_every_single_bid_conference(self):
        summary = pd.DataFrame([
            {"Conference": "Alpha", "Projected_Teams": 2},
            {"Conference": "Beta", "Projected_Teams": 1},
            {"Conference": "Gamma", "Projected_Teams": 1},
            {"Conference": "Epsilon", "Projected_Teams": 0},
        ])
        board = pd.DataFrame([
            {
                "Team": "Alpha Team",
                "Conference": "Alpha",
                "Overall_Rank": 1,
                "Colley_Rank": 4,
                "Selection_Score": 10.0,
                "Status": "At-Large",
                "Passes_Conf_Gate": True,
                "Passes_Road_Gate": True,
                "Projected_Seed": 5,
            },
            {
                "Team": "Beta Team",
                "Conference": "Beta",
                "Overall_Rank": 25,
                "Colley_Rank": 25,
                "Selection_Score": 0.0,
                "Status": "Out",
                "Passes_Conf_Gate": True,
                "Passes_Road_Gate": True,
                "Projected_Seed": float("nan"),
            },
            {
                "Team": "Gamma Team",
                "Conference": "Gamma",
                "Overall_Rank": 30,
                "Colley_Rank": 30,
                "Selection_Score": -1.0,
                "Status": "Out",
                "Passes_Conf_Gate": True,
                "Passes_Road_Gate": True,
                "Projected_Seed": float("nan"),
            },
            {
                "Team": "Epsilon Team",
                "Conference": "Epsilon",
                "Overall_Rank": 40,
                "Colley_Rank": 40,
                "Selection_Score": -2.0,
                "Status": "Out",
                "Passes_Conf_Gate": True,
                "Passes_Road_Gate": True,
                "Projected_Seed": float("nan"),
            },
        ])

        selected_conferences = conference_selection_from_click(
            {"points": [{"y": "All others"}]},
            summary,
        )
        figure = build_bubble_figure(board, selected_conferences)
        out_traces = [trace for trace in figure.data if trace.name == "Out"]
        at_large_trace = next(
            trace for trace in figure.data if trace.name == "At-Large"
        )

        self.assertEqual(selected_conferences, ["Beta", "Gamma"])
        self.assertEqual(at_large_trace.marker.opacity, 0.12)
        self.assertEqual(len(out_traces), 2)
        selected_out_trace = next(trace for trace in out_traces if trace.hoverinfo is None)
        muted_out_trace = next(trace for trace in out_traces if trace.hoverinfo == "skip")
        self.assertEqual(list(selected_out_trace.customdata[:, 0]), ["Beta Team", "Gamma Team"])
        self.assertEqual(list(muted_out_trace.customdata[:, 0]), ["Epsilon Team"])
        self.assertEqual(
            build_bubble_highlight_summary(board, selected_conferences),
            "Highlighting 2 teams from All others (2 conferences); "
            "0 projected teams in the field.",
        )

    def test_bubble_plot_highlights_conference_and_keeps_cutoff(self):
        board = pd.DataFrame([
            {
                "Team": "Alpha Team",
                "Conference": "Alpha",
                "Overall_Rank": 1,
                "Colley_Rank": 4,
                "Selection_Score": 10.0,
                "Status": "At-Large",
                "Passes_Conf_Gate": True,
                "Passes_Road_Gate": True,
                "Projected_Seed": 5,
            },
            {
                "Team": "Beta Team",
                "Conference": "Beta",
                "Overall_Rank": 25,
                "Colley_Rank": 25,
                "Selection_Score": 0.0,
                "Status": "Out",
                "Passes_Conf_Gate": True,
                "Passes_Road_Gate": True,
                "Projected_Seed": float("nan"),
            },
        ])

        figure = build_bubble_figure(board, ["Alpha"])
        traces = {trace.name: trace for trace in figure.data}

        self.assertEqual(traces["At-Large"].marker.opacity, 1.0)
        self.assertEqual(traces["Out"].marker.opacity, 0.12)
        self.assertEqual(traces["Out"].hoverinfo, "skip")
        unfiltered_figure = build_bubble_figure(board)
        self.assertTrue(
            all(trace.hoverinfo is None for trace in unfiltered_figure.data)
        )
        self.assertEqual(figure.layout.shapes[0].y0, 10.0)
        self.assertEqual(
            build_bubble_highlight_summary(board, ["Alpha"]),
            "Highlighting 1 team from Alpha; 1 projected team in the field.",
        )


if __name__ == "__main__":
    unittest.main()
