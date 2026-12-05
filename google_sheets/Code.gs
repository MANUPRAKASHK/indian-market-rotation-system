/**
 * Google Sheets mirror for Indian Market Rotation System.
 * Set Script Properties SPREADSHEET_ID and SYNC_SECRET, then deploy as a web app.
 */
const RAW = "https://raw.githubusercontent.com/MANUPRAKASHK/indian-market-rotation-system/main/data/";

function doPost(e) {
  const props = PropertiesService.getScriptProperties();
  const expected = props.getProperty("SYNC_SECRET");
  const supplied = e && e.postData ? JSON.parse(e.postData.contents || "{}").secret : "";
  if (!expected || supplied !== expected) {
    return ContentService.createTextOutput("Unauthorized").setMimeType(ContentService.MimeType.TEXT);
  }
  const id = props.getProperty("SPREADSHEET_ID");
  if (!id) throw new Error("Missing SPREADSHEET_ID script property");
  const ss = SpreadsheetApp.openById(id);
  refreshCsvTab_(ss, "All 73 Indices", RAW + "sector_rotation.csv");
  refreshCsvTab_(ss, "Stock Relative Strength", RAW + "stock_relative_strength.csv");
  buildOverview_(ss);
  return ContentService.createTextOutput("OK").setMimeType(ContentService.MimeType.TEXT);
}

function refreshCsvTab_(ss, tabName, url) {
  const response = UrlFetchApp.fetch(url, {muteHttpExceptions: true});
  if (response.getResponseCode() !== 200) throw new Error("CSV fetch failed: " + response.getResponseCode());
  const values = Utilities.parseCsv(response.getContentText());
  if (!values || !values.length) throw new Error("Empty CSV: " + url);
  let sh = ss.getSheetByName(tabName) || ss.insertSheet(tabName);
  sh.clear();
  sh.getRange(1, 1, values.length, values[0].length).setValues(values);
  sh.setFrozenRows(1);
  sh.getRange(1, 1, 1, values[0].length).setFontWeight("bold").setBackground("#17365D").setFontColor("#FFFFFF");
  sh.getDataRange().createFilter();
  sh.autoResizeColumns(1, Math.min(values[0].length, 12));
}

function buildOverview_(ss) {
  const source = ss.getSheetByName("All 73 Indices");
  if (!source || source.getLastRow() < 2) return;
  const data = source.getDataRange().getValues();
  const headers = data[0].map(String);
  const col = name => headers.indexOf(name);
  const rows = data.slice(1);
  const phaseCol = col("ROTATION_PHASE");
  const dateCol = col("AS_OF_DATE");
  const count = phase => rows.filter(r => r[phaseCol] === phase).length;
  const latest = dateCol >= 0 ? rows.map(r => r[dateCol]).filter(String).sort().slice(-1)[0] || "NOT AVAILABLE" : "NOT AVAILABLE";
  const overview = [
    ["INDIAN MARKET ROTATION — DAILY OVERVIEW", ""],
    ["Latest available EOD date", latest],
    ["Indices in data file", rows.length],
    ["Leading", count("LEADING")],
    ["Improving", count("IMPROVING")],
    ["Weakening", count("WEAKENING")],
    ["Lagging", count("LAGGING")],
    ["", ""],
    ["Interpretation", "Rotation score is a relative ranking, not a buy/sell signal."],
    ["Constituent analysis", "Stocks are ranked by return minus their own index return; weight is contextual only."],
    ["Coverage", "Stock Relative Strength stays unavailable until verified, dated constituent mappings are added."]
  ];
  let sh = ss.getSheetByName("Market Dashboard") || ss.insertSheet("Market Dashboard", 0);
  sh.clear();
  sh.getRange(1, 1, overview.length, 2).setValues(overview);
  sh.getRange(1, 1, 1, 2).merge().setFontWeight("bold").setFontSize(16).setBackground("#17365D").setFontColor("#FFFFFF");
  sh.getRange(2, 1, overview.length - 1, 1).setFontWeight("bold");
  sh.setColumnWidth(1, 260);
  sh.setColumnWidth(2, 620);
  sh.setFrozenRows(1);
}
