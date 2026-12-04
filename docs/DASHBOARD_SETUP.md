# Free browser dashboard setup

The project now uses a static browser dashboard hosted by **GitHub Pages**. It does not require Google Sheets, Google Drive APIs, service accounts, paid subscriptions, or additional credentials.

## One-time activation

1. Open the repository's **Settings**.
2. Open **Pages** under the Code and automation section.
3. Under **Build and deployment**, set **Source** to **GitHub Actions**.
4. Save the setting.

The repository is public, so GitHub Pages can host this project dashboard on the free public-repository tier.

## Dashboard address

After the first successful deployment, open:

https://manuprakashk.github.io/indian-market-rotation-system/

The first deployment is performed by the existing scheduled/manual EOD workflow. The deployment job runs after the data update and calculation job.

## Daily operation

- GitHub Actions downloads NSE EOD data and updates the historical CSV files.
- The rotation engine recalculates the latest snapshot for all selected indices.
- The workflow deploys the static dashboard.
- Open the dashboard URL in a browser; no GitHub login or manual workflow run is required for normal daily viewing.

The dashboard reads the public CSV files from this repository. It can be opened on a phone or desktop. Reload the page to fetch the latest published data.

## Dashboard contents

- Market regime context using Nifty 500.
- Count of indices in Leading, Improving, Weakening and Lagging phases.
- Top sector and thematic rotation scores.
- Filters for Broad, Market-cap, Sector and Thematic index groups.
- Search and sorting across the 73-index snapshot.
- History depth, score status and data availability notes.

## Limitations in this first version

- End-of-day only; it is not an intraday feed.
- The dashboard requires internet access to load the published CSV data.
- The repository is public. The dashboard and data files are therefore publicly accessible. Do not put private or account-specific data in this repository.
- Sector breadth, constituent stock leadership, volume/accumulation and fundamentals are future modules.
- Score rankings are research indicators, not buy/sell recommendations.
- Longer lookbacks remain unavailable until enough valid observations accumulate.

GitHub Pages deployment is free for this public repository under GitHub's standard public-repository offering. If GitHub changes its free-tier rules, we will review before adopting any paid service.
