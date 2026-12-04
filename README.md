# SWISH

SWISH (Schedule-Weighted Independent Selection & Seeding Hierarchy) is a local
Dash app for exploring a college basketball selection model, projected tournament
field, and season simulations.

![SWISH selection board](assets/swish-dashboard.png)

## Requirements

- Python 3.9 or newer
- Internet access to fetch game results and upcoming schedules from ESPN

## Run locally

From a terminal, move into the project directory and create a virtual environment:

```sh
python3 -m venv .venv
```

Activate it:

```sh
# macOS / Linux
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

Install dependencies and start the app:

```sh
python -m pip install -r requirements.txt
python ncaa_selection_app.py
```

Open [http://127.0.0.1:8050](http://127.0.0.1:8050) in a browser. Stop the
server with `Ctrl+C`.

## Data and projections

- Choose a basketball season and use **Fetch selected season** to load completed
  ESPN results. Fetching requires an internet connection.
- Fetched `teams.csv` and `games.csv` files are saved in the project directory
  and ignored by Git. They are local data and are not required to launch the app.
- The CSV templates (`teams_template.csv` and `games_template.csv`) are examples
  of the expected data format; the app does not load them as its live data files.
- If both local data files are not present, the app starts with sample data.
- The **Actual / Projected** board toggle simulates the remaining scheduled games
  for the selected season. Projection mode requires an internet connection and
  uses current Colley ratings and venue; it does not project game scores or
  unknown conference tournament brackets.
- The **Selection Board** tab compares projected field counts by conference
  with each team's Selection Score and Colley rank. Conferences with one
  projected team are grouped into an **All others** bar. Click a bar to
  highlight the corresponding teams in the bubble plot; other teams remain
  visible but their tooltips are suppressed while a selection is active. The
  dashed line marks the lowest selected at-large score. Auto-bids qualify
  separately and may fall below it.
- The **Insights** tab breaks down a team's completed-game résumé by opponent
  tier, location, or conference status, and shows a weekly Colley-rating trend
  recalculated from results through each snapshot. The trend is descriptive,
  not a validated end-of-season prediction. These views explain current model
  output and do not change selection scoring.
- The projected field is 68 teams through 2025–26 and 76 teams from 2026–27
  onward.

To start fresh with data, remove the local `teams.csv` and `games.csv` files and
fetch the desired season from the app.

## Local historical archive

Run the following to archive the top 200 SWISH-ranked teams for the 16 most
recently completed seasons (2010–11 through 2025–26 as of this update):

```sh
python archive_rankings.py
python archive_tournament_results.py
```

Season data is written under `data/archive/<season>/` and is ignored by Git.
Each season folder contains the full team and game inputs used to calculate the
ranking, a `top200.csv` snapshot, metadata, and NCAA postseason games and
outcomes. The second command fetches tournament results from ESPN and
supplements known missing preliminary/forfeit records from the NCAA scoreboard.
It marks the cancelled 2019–20 tournament as unobserved rather than as teams
missing the field. The **Title Archetype** tab uses these files to compare
pre-tournament profiles, show advancement rates by SWISH rank band, and rank
current-season teams by similarity to the historical Final Four+ profile. Its
0–100 fit score is based on the equally weighted average absolute
standard-deviation gap from Final Four+ medians across SWISH rank, Selection
Score, Colley rank, Colley SOS, and win percentage; feature scales come from
archived top-200 team-seasons. It measures profile similarity, not title
probability or causation. In plain language, the archetype describes a strong
pre-tournament résumé: high SWISH and Colley rankings, a strong Selection Score,
schedule strength, and win rate. These historical medians are overlapping
signals, not required cutoffs or a causal recipe. The archive does not include
roster or playing-style attributes, so the analysis does not claim that factors
such as size, shooting, defense, or depth define a contender.

Completed ranking seasons are skipped on reruns; use `--force` to refresh them.
Use `--start-season` and `--season-count` to select a different completed
range. Tournament outcomes can also be refreshed with the season options and
`--force`.
