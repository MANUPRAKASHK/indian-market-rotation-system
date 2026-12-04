# V1 Methodology — Provisional

**Status:** Design baseline only. Weights and thresholds are not locked; they must be tested against historical data and reviewed after sufficient live observations.

## 1. Separate analytical layers

1. Market regime: broad-market trend, volatility and breadth.
2. Market-cap leadership: large vs mid vs small vs micro.
3. Index and sector rotation: official indices.
4. Industry rotation: consolidated industry groups, avoiding duplicate counting.
5. Stock discovery: leaders, improving candidates and constructive bases.
6. Risk/confidence: data quality, liquidity, volatility and event flags.

Keep a full index ranking for transparency and a separate consolidated industry ranking to reduce overlap.

## 2. Provisional 100-point strength score

| Component | Weight |
|---|---:|
| Relative strength vs appropriate benchmarks | 20 |
| RS momentum and improvement | 15 |
| Absolute price trend and structure | 15 |
| Industry/stock breadth and participation | 15 |
| Consolidation quality | 15 |
| Fundamental growth and quality | 15 |
| Volume/participation confirmation | 5 |
| **Total** | **100** |

The score is a research measure, not a buy/sell signal. Keep risk and confidence separate rather than hiding them inside the strength score.

## 3. Relative strength

Use relative-return ratios or normalised relative-performance series, not raw index-point differences. Compare each universe with appropriate benchmarks, potentially including Nifty 50 and Nifty Midcap 150; small/micro-cap comparisons should also use relevant segment benchmarks.

Initial observation windows: 4-week, 13-week, 26-week and 52-week. Initial weights for a composite horizon may be 15%, 25%, 30% and 30%, respectively. Validate these choices; do not treat them as final.

Measure both RS level and change/slope. A high cross-sectional rank can still represent absolute underperformance if the entire market is weak, so retain absolute benchmark-relative context.

## 4. Breadth

Potential measures:
- Percentage of constituents above 20-day, 50-day and 200-day moving averages.
- 52-week highs vs 52-week lows.
- Advances vs declines.
- Equal-weight performance vs cap-weight performance.
- Percentage of constituents with improving short- and medium-term RS.

Use the available constituent set for each date where possible. Flag incomplete or current-only historical membership.

## 5. Consolidation quality

Assess weekly closing-price zones together with weekly highs/lows. Closing prices define the main consolidation zone; highs/lows reveal volatility, rejection and true extremes.

Potential evidence:
- Stable or narrowing range.
- Higher lows or repeated support.
- Lower volatility and contracting pullback volume.
- Stable weekly trend references.
- Breadth stabilising or improving during price consolidation.

A long flat base can remain relevant even when RS temporarily flattens. Consolidation is not automatically accumulation; distribution risk must be assessed separately.

## 6. Adaptive history for new listings

| Available listing history | Treatment |
|---|---|
| Under 3 months | Price discovery; limited structural scoring |
| 3–6 months | Early base formation |
| 6–12 months | Emerging consolidation |
| 1–2 years | Developing/established base using available 26/52/78-week windows |
| Over 2 years | Full 26/52/78/104-week analysis where data exists |

Insufficient history is a confidence/data-coverage limitation, not a negative performance score.

## 7. Market regime and classifications

Market regime is a separate overlay. Possible states include bullish, improving, range-bound, deteriorating and bearish, subject to explicit definitions and validation.

Industry/stock life-cycle labels may include:
- Early improvement / emerging rotation.
- Confirming leadership.
- Mature or extended leadership.
- Healthy consolidation.
- Distribution / deterioration.
- Recovery / renewed rotation.
- Insufficient evidence.

Avoid abrupt label changes from one observation. Test multi-week confirmation, hysteresis and warning-versus-confirmation states.

## 8. Risk and confidence

Risk flags may cover liquidity, volatility, price gaps, concentration, surveillance measures, corporate actions, governance disclosures and data anomalies. Use only sourced and dated inputs.

Confidence should reflect history length, data completeness, benchmark agreement, daily/weekly agreement and classification stability. A strong score with low confidence must be visibly distinguished from a strong score with robust evidence.

## 9. Calibration

Store raw inputs, component scores, total score, classification, confidence, risk flags, configuration version and calculation timestamp. Backtest across different market regimes. Any change to weights or thresholds must be documented in the change log with rationale and impact.
