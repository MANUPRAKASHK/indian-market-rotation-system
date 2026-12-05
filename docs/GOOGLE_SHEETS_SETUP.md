# Google Sheets setup (no service account / no paid API)

This is a separate mirror. It does not modify the existing GitHub Pages website dashboard.

## One-time user setup
1. Create a blank Google Sheet in your own Google Drive.
2. Open Extensions > Apps Script and paste the contents of google_sheets/Code.gs.
3. In Apps Script Project Settings > Script Properties, add:
   - SPREADSHEET_ID: the ID from the Google Sheet URL
   - SYNC_SECRET: a long random secret (keep it private)
4. Deploy > New deployment > Web app:
   - Execute as: Me
   - Who has access: Anyone
   - Copy the deployed URL ending in /exec.
5. In GitHub repository Settings > Secrets and variables > Actions, add:
   - GOOGLE_SHEETS_WEBAPP_URL: deployed /exec URL
   - GOOGLE_SHEETS_SYNC_SECRET: same secret as the Apps Script property

The web app is publicly reachable but rejects requests without the secret. Do not put the secret in repository files or the spreadsheet itself.

## Automatic updates
After the NSE data pipeline succeeds and pushes the new CSVs to main, a separate GitHub Actions job sends a signed sync request. The Apps Script reads the public CSVs and refreshes the Sheet. The scheduled run starts at 19:00 IST on weekdays; actual refresh depends on the workflow completing and NSE files being available.

## Tabs in this first pass
- Market Dashboard: latest EOD date, index coverage and rotation phase counts.
- All 73 Indices: full index-level snapshot from sector_rotation.csv.
- Stock Relative Strength: constituent-vs-own-index returns when dated membership mappings exist.
- Index Constituents View: select a row in All 73 Indices to display that index's constituent stocks and relative-strength fields. Reload the spreadsheet after installing the Apps Script so the selection trigger is active.

The stock tab and click-through view will not be populated until verified constituent lists are added to config/index_constituents.csv. Public constituent files commonly provide membership but not official weights. Missing weights are left blank; weights are never estimated. The current code does not fabricate membership data.

## Troubleshooting
- If the sheet does not update, inspect the GitHub Actions run named Sync Google Sheet.
- If it reports unauthorized, confirm SYNC_SECRET in Apps Script Script Properties matches GOOGLE_SHEETS_SYNC_SECRET in GitHub.
- If the web app URL changes after redeployment, update the GitHub secret.
