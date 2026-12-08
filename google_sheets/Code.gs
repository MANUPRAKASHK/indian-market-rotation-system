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
  refreshCsvTab_(ss, "Stock Indicators", RAW + "stock_indicators.csv");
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
function checkSyncConfiguration() {
  const props = PropertiesService.getScriptProperties();

  const secret = props.getProperty("SYNC_SECRET");
  const spreadsheetId = props.getProperty("SPREADSHEET_ID");

  Logger.log("SYNC_SECRET exists: " + Boolean(secret));
  Logger.log("SYNC_SECRET length: " + (secret ? secret.length : 0));
  Logger.log("SPREADSHEET_ID exists: " + Boolean(spreadsheetId));
  Logger.log("SPREADSHEET_ID length: " + (spreadsheetId ? spreadsheetId.length : 0));
}
  sh.clear();
  sh.getRange(1, 1, values.length, values[0].length).setValues(values);
  sh.setFrozenRows(1);
  sh.getRange(1, 1, 1, values[0].length).setFontWeight("bold").setBackground("#17365D").setFontColor("#FFFFFF");
  const existingFilter = sh.getFilter();
  if (existingFilter) existingFilter.remove();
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


/**
 * Click/select a row in All 73 Indices to load that index's constituents.
 * After saving this script, reload the spreadsheet once to activate the trigger.
 */
function onSelectionChange(e) {
  if (!e || !e.range) return;
  const selectedSheet = e.range.getSheet();
  if (selectedSheet.getName() !== "All 73 Indices" || e.range.getRow() < 2) return;
  const ss = e.source;
  const indexValues = selectedSheet.getRange(1, 1, 1, selectedSheet.getLastColumn()).getValues()[0];
  const indexCol = indexValues.indexOf("INDEX") + 1;
  if (!indexCol) return;
  const indexName = selectedSheet.getRange(e.range.getRow(), indexCol).getDisplayValue();
  const source = ss.getSheetByName("Stock Relative Strength");
  const view = ss.getSheetByName("Index Constituents View") || ss.insertSheet("Index Constituents View");
  view.clear();
  view.getRange(1, 1, 1, 2).merge().setValue("CONSTITUENT RELATIVE STRENGTH — " + indexName)
    .setFontWeight("bold").setFontSize(15).setBackground("#17365D").setFontColor("#FFFFFF");
  if (!source || source.getLastRow() < 2) {
    view.getRange(3, 1).setValue("No verified constituent data is available yet.");
    return;
  }
  const values = source.getDataRange().getValues();
  const headers = values[0];
  const col = headers.indexOf("INDEX");
  if (col < 0) {
    view.getRange(3, 1).setValue("Stock Relative Strength source is missing INDEX column.");
    return;
  }
  const matches = values.slice(1).filter(row => row[col] === indexName);
  if (!matches.length) {
    view.getRange(3, 1).setValue("No verified constituent mapping is loaded for this index yet.");
    view.getRange(4, 1).setValue("Add the latest dated membership list to config/index_constituents.csv; weights are optional and never used for ranking.");
    return;
  }
  view.getRange(3, 1, 1, headers.length).setValues([headers]);
  view.getRange(4, 1, matches.length, headers.length).setValues(matches);
  view.setFrozenRows(3);
  view.getRange(3, 1, 1, headers.length).setFontWeight("bold").setBackground("#D9EAF7");
  const oldFilter = view.getFilter();
  if (oldFilter) oldFilter.remove();
  view.getRange(3, 1, matches.length + 1, headers.length).createFilter();
function testConnection() {
  Logger.log("Apps Script is running correctly");
}
  view.autoResizeColumns(1, Math.min(headers.length, 12));
}
