# Google Sheets dashboard setup

The GitHub Actions pipeline publishes the daily EOD rotation results to a Google Sheets workbook. GitHub remains the calculation engine and historical CSV archive; Sheets is the viewing layer.

## 1. Create the spreadsheet

1. Create a blank Google Spreadsheet in the Google account where you want to view the dashboard.
2. Give it a name such as **Indian Market Rotation Dashboard**.
3. Copy the spreadsheet ID from its URL. It is the value between `/d/` and `/edit`.

## 2. Create a Google service account

1. Open Google Cloud Console and create/select a project.
2. Enable the **Google Sheets API** and **Google Drive API** for that project.
3. Create a service account and generate a JSON key.
4. Download the JSON key securely. Do not commit it to this repository or share it in chat.
5. Open the JSON locally and copy the value of `client_email`.
6. Share the spreadsheet with that service-account email and grant **Editor** access.

## 3. Add GitHub Actions secrets

In the GitHub repository, open **Settings → Secrets and variables → Actions → New repository secret**.

Create these two secrets:

- `GSHEET_ID`: the spreadsheet ID copied in step 1.
- `GSHEET_CREDENTIALS`: the complete contents of the service-account JSON key file (not just the email address).

Do not add the JSON key to the repository, commit history, or a public issue.

## 4. Run the workflow

Open **Actions → Update NSE bhav copy → Run workflow** and run the latest-day workflow with the date and backfill inputs left blank. After the NSE data update, calculation, and GitHub commit succeed, the final workflow step publishes the Google Sheets tabs.

The workflow also publishes automatically on its weekday schedule after the EOD data run.

## Workbook tabs created automatically

- Main Dashboard
- All 73 Indices
- Sector Rotation
- Thematic Rotation
- Market Context
- Index History
- Data Status

The publisher refreshes these tabs on each successful daily run. The index history tab contains the captured NSE index observations. Historical source CSVs remain in GitHub as the system's durable archive.

## Data and interpretation notes

- This is an end-of-day dashboard, not an intraday feed.
- Missing history remains blank or explicitly marked unavailable; it is not converted to zero.
- The current rotation score is cross-sectional within each index category.
- 60-session measures and 200-session averages become available only after enough observations have accumulated.
- Market breadth and stock-level opportunity scanning are not yet part of this first Sheets dashboard release.
- Scores are research indicators, not buy/sell recommendations.
