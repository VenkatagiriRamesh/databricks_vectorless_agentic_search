"""Idempotent: seeds ~30 synthetic, HuffPost-shaped sample articles so the
search tools, agent, and endpoint can be built and smoke-tested end-to-end
without live Kaggle credentials. This is NOT the real dataset — see
jobs/run_ingestion.py for the real Kaggle pull. Safe to re-run: it MERGEs
on the same article_id derived from `link`, so re-running never duplicates
rows."""
from __future__ import annotations

from vectorless_agentic_search.common.config import load_settings
from vectorless_agentic_search.common.merge import build_articles_merge
from vectorless_agentic_search.common.sql import run_sql

SAMPLE_ARTICLES = [
    {"headline": "Senate Passes Sweeping Climate Bill After Marathon Session",
     "short_description": "Lawmakers reached a deal after weeks of negotiation over clean energy tax credits.",
     "category": "POLITICS", "authors": "Jordan Lee", "link": "https://sample.local/politics-climate-bill",
     "published_date": "2024-01-12"},
    {"headline": "Local Startup Raises $40M To Build Cheaper Solar Panels",
     "short_description": "The Series B round will fund a new manufacturing line in Ohio.",
     "category": "BUSINESS", "authors": "Priya Nair", "link": "https://sample.local/business-solar-startup",
     "published_date": "2024-02-03"},
    {"headline": "What To Know About The New Wave Of AI Regulation",
     "short_description": "Several states introduced bills targeting facial recognition and hiring algorithms.",
     "category": "TECH", "authors": "Sam Okafor", "link": "https://sample.local/tech-ai-regulation",
     "published_date": "2024-01-25"},
    {"headline": "Underdog Team Clinches Championship In Overtime Thriller",
     "short_description": "A last-second goal sealed the win after a scoreless first half.",
     "category": "SPORTS", "authors": "Casey Fields", "link": "https://sample.local/sports-championship-ot",
     "published_date": "2024-03-10"},
    {"headline": "Five Budget-Friendly Recipes For Weeknight Dinners",
     "short_description": "These one-pan meals take under 30 minutes and use pantry staples.",
     "category": "FOOD & DRINK", "authors": "Maria Gomez", "link": "https://sample.local/food-weeknight-recipes",
     "published_date": "2024-02-14"},
    {"headline": "How Remote Work Reshaped The Housing Market",
     "short_description": "Smaller cities saw a surge in demand as workers left expensive metro areas.",
     "category": "BUSINESS", "authors": "Priya Nair", "link": "https://sample.local/business-remote-work-housing",
     "published_date": "2024-01-30"},
    {"headline": "New Study Links Sleep Quality To Long-Term Heart Health",
     "short_description": "Researchers tracked over 10,000 adults for a decade to reach the finding.",
     "category": "HEALTHY LIVING", "authors": "Dr. Elena Ruiz", "link": "https://sample.local/health-sleep-heart",
     "published_date": "2024-02-20"},
    {"headline": "Congress Debates Funding For Rural Broadband Expansion",
     "short_description": "The bill would extend high-speed internet to underserved counties.",
     "category": "POLITICS", "authors": "Jordan Lee", "link": "https://sample.local/politics-rural-broadband",
     "published_date": "2024-03-01"},
    {"headline": "Streaming Service Announces Price Hike Amid Subscriber Growth",
     "short_description": "The company says the increase will fund a larger original content slate.",
     "category": "ENTERTAINMENT", "authors": "Devon Marsh", "link": "https://sample.local/entertainment-price-hike",
     "published_date": "2024-01-18"},
    {"headline": "Scientists Discover New Exoplanet In Habitable Zone",
     "short_description": "The planet orbits a star roughly 120 light-years from Earth.",
     "category": "SCIENCE", "authors": "Dr. Elena Ruiz", "link": "https://sample.local/science-new-exoplanet",
     "published_date": "2024-02-08"},
    {"headline": "City Council Approves Funding For New Bike Lanes",
     "short_description": "The plan adds protected lanes to five major downtown corridors.",
     "category": "POLITICS", "authors": "Jordan Lee", "link": "https://sample.local/politics-bike-lanes",
     "published_date": "2024-03-15"},
    {"headline": "Tech Giant Unveils Faster Chip For AI Workloads",
     "short_description": "The new chip claims a 40% performance gain over the previous generation.",
     "category": "TECH", "authors": "Sam Okafor", "link": "https://sample.local/tech-new-ai-chip",
     "published_date": "2024-02-27"},
    {"headline": "Marathon Runner Sets Surprise Course Record At Age 41",
     "short_description": "She trained through injuries to finish nearly two minutes ahead of the field.",
     "category": "SPORTS", "authors": "Casey Fields", "link": "https://sample.local/sports-marathon-record",
     "published_date": "2024-01-22"},
    {"headline": "Ten Minimalist Recipes To Reduce Weeknight Stress",
     "short_description": "Fewer ingredients, faster cleanup, still packed with flavor.",
     "category": "FOOD & DRINK", "authors": "Maria Gomez", "link": "https://sample.local/food-minimalist-recipes",
     "published_date": "2024-03-05"},
    {"headline": "Federal Reserve Holds Interest Rates Steady Again",
     "short_description": "Officials cited mixed signals on inflation and employment.",
     "category": "BUSINESS", "authors": "Priya Nair", "link": "https://sample.local/business-fed-rates-steady",
     "published_date": "2024-02-01"},
    {"headline": "Documentary On Climate Migration Wins Top Festival Prize",
     "short_description": "The film follows three families displaced by rising sea levels.",
     "category": "ENTERTAINMENT", "authors": "Devon Marsh", "link": "https://sample.local/entertainment-doc-wins-prize",
     "published_date": "2024-01-29"},
    {"headline": "Simple Habits That Actually Improve Sleep Quality",
     "short_description": "Doctors say consistent wake times matter more than total hours.",
     "category": "HEALTHY LIVING", "authors": "Dr. Elena Ruiz", "link": "https://sample.local/health-sleep-habits",
     "published_date": "2024-03-08"},
    {"headline": "State Lawmakers Reach Deal On School Funding Formula",
     "short_description": "The new formula directs more money to low-income districts.",
     "category": "POLITICS", "authors": "Jordan Lee", "link": "https://sample.local/politics-school-funding",
     "published_date": "2024-02-11"},
    {"headline": "Underdog Startup's App Hits Number One On Download Charts",
     "short_description": "The budgeting app grew mostly through word of mouth on social media.",
     "category": "TECH", "authors": "Sam Okafor", "link": "https://sample.local/tech-app-number-one",
     "published_date": "2024-01-15"},
    {"headline": "Coach Credits Defense For Team's Unlikely Playoff Run",
     "short_description": "The squad allowed the fewest points per game in franchise history this season.",
     "category": "SPORTS", "authors": "Casey Fields", "link": "https://sample.local/sports-defense-playoff-run",
     "published_date": "2024-02-24"},
    {"headline": "Chefs Embrace Fermentation As A Flavor Shortcut",
     "short_description": "Home cooks are picking up the technique for deeper umami without extra work.",
     "category": "FOOD & DRINK", "authors": "Maria Gomez", "link": "https://sample.local/food-fermentation-trend",
     "published_date": "2024-01-20"},
    {"headline": "New Trade Agreement Aims To Lower Consumer Prices",
     "short_description": "Economists are split on how quickly shoppers would feel the effect.",
     "category": "BUSINESS", "authors": "Priya Nair", "link": "https://sample.local/business-trade-agreement",
     "published_date": "2024-03-12"},
    {"headline": "Researchers Map Deep-Sea Coral Reef For The First Time",
     "short_description": "The reef sits over 2,000 feet below the surface and hosts rare species.",
     "category": "SCIENCE", "authors": "Dr. Elena Ruiz", "link": "https://sample.local/science-deep-sea-reef",
     "published_date": "2024-02-17"},
    {"headline": "Award-Winning Series Renewed For Two More Seasons",
     "short_description": "The streamer says viewership doubled after the season finale.",
     "category": "ENTERTAINMENT", "authors": "Devon Marsh", "link": "https://sample.local/entertainment-series-renewed",
     "published_date": "2024-03-19"},
    {"headline": "City Reports Drop In Commute Times After Transit Upgrade",
     "short_description": "The upgraded light-rail line opened six months ago.",
     "category": "POLITICS", "authors": "Jordan Lee", "link": "https://sample.local/politics-transit-upgrade",
     "published_date": "2024-01-08"},
    {"headline": "Wearable Device Startup Pivots To Health Data Platform",
     "short_description": "The company says hardware margins pushed it toward software instead.",
     "category": "TECH", "authors": "Sam Okafor", "link": "https://sample.local/tech-wearable-pivot",
     "published_date": "2024-02-05"},
    {"headline": "Rookie Pitcher Throws Complete Game In MLB Debut",
     "short_description": "He allowed just three hits across nine innings.",
     "category": "SPORTS", "authors": "Casey Fields", "link": "https://sample.local/sports-rookie-complete-game",
     "published_date": "2024-03-22"},
    {"headline": "Bakery Chain Brings Back Discontinued Sourdough Recipe",
     "short_description": "Customers had petitioned for its return for over a year.",
     "category": "FOOD & DRINK", "authors": "Maria Gomez", "link": "https://sample.local/food-sourdough-return",
     "published_date": "2024-01-27"},
    {"headline": "Nutrition Experts Push Back On Latest Diet Trend",
     "short_description": "They warn the plan cuts entire food groups without clear benefit.",
     "category": "HEALTHY LIVING", "authors": "Dr. Elena Ruiz", "link": "https://sample.local/health-diet-trend-pushback",
     "published_date": "2024-02-29"},
    {"headline": "Governor Signs Bill Expanding Access To Broadband Grants",
     "short_description": "Small towns can now apply directly instead of going through the state.",
     "category": "POLITICS", "authors": "Jordan Lee", "link": "https://sample.local/politics-broadband-grants",
     "published_date": "2024-03-27"},
    {"headline": "Quarterly Earnings Beat Estimates For Major Retailer",
     "short_description": "Online sales grew faster than in-store traffic for the third straight quarter.",
     "category": "BUSINESS", "authors": "Priya Nair", "link": "https://sample.local/business-earnings-beat",
     "published_date": "2024-02-22"},
]


def _escape(value: str) -> str:
    # NOTE: this warehouse does NOT honor ANSI/Spark-SQL doubled-single-quote
    # escaping ('') as an embedded quote. Verified with a clean, shell-free
    # Python call to run_sql() (no CLI/shell quoting involved) against DBSQL
    # 2026.15 on this Databricks Free Edition warehouse:
    #   run_sql("SELECT 'a''b' AS result", warehouse_id) -> [{'result': 'ab'}]
    #   run_sql("SELECT 'a' 'b' AS result", warehouse_id) -> [{'result': 'ab'}]
    # i.e. 'a''b' is parsed the same as the *implicit adjacent string-literal
    # concatenation* 'a' 'b' -> "ab", silently dropping the quote rather than
    # embedding it. Backslash escaping is what this parser actually honors:
    #   run_sql("SELECT 'a\\'b' AS result", warehouse_id) -> [{'result': "a'b"}]
    # Backslash escaping is only safe if literal backslashes in the input are
    # also escaped first — otherwise a value like "back\slash" round-trips as
    # "backslash" (the `\s` is consumed as an escape sequence rather than
    # kept literal), and "quote'then\backslash" corrupts into
    # "quote'then\x08ackslash" (`\b` becomes a literal backspace character).
    # Both were reproduced live before adding the `\\` -> `\\\\` step below.
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _row_sql(row: dict) -> str:
    return (
        "(" +
        ", ".join([
            f"'{_escape(row['headline'])}'",
            f"'{_escape(row['short_description'])}'",
            f"'{_escape(row['category'])}'",
            f"'{_escape(row['authors'])}'",
            f"'{_escape(row['link'])}'",
            f"DATE'{row['published_date']}'",
        ]) +
        ")"
    )


def build_bootstrap_sql(catalog: str, schema: str) -> str:
    values = ",\n    ".join(_row_sql(r) for r in SAMPLE_ARTICLES)
    source_select = f"""
    SELECT * FROM VALUES
    {values}
    AS t(headline, short_description, category, authors, link, published_date)
    """
    return build_articles_merge(catalog, schema, source_select)


def main() -> None:
    settings = load_settings()
    sql = build_bootstrap_sql(settings.catalog, settings.schema)
    run_sql(sql, settings.warehouse_id)
    print(f"OK: merged {len(SAMPLE_ARTICLES)} sample articles")


if __name__ == "__main__":
    main()
