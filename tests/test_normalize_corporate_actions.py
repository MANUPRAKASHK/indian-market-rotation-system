import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pandas as pd
from scripts.normalize_corporate_actions import normalize


def test_normalize_bonus_split_and_dividend_purpose_rows():
    source=pd.DataFrame([
        {"SYMBOL":"ABC","SERIES":"EQ","PURPOSE":"BONUS 1:1","EX-DATE":"02-Jan-2024"},
        {"SYMBOL":"XYZ","SERIES":"EQ","PURPOSE":"Face Value Split (Sub-Division) - From Rs 10/- Per Share To Re 1/- Per Share","EX-DATE":"03-Jan-2024"},
        {"SYMBOL":"DEF","SERIES":"EQ","PURPOSE":"INTERIM DIVIDEND - RS 2 PER SHARE","EX-DATE":"04-Jan-2024"},
    ])
    out,review=normalize(source,"sample.csv")
    assert list(out.action_type)==["BONUS","SPLIT","DIVIDEND"]
    assert out.iloc[0].ratio_numerator==1 and out.iloc[0].ratio_denominator==1
    assert out.iloc[1].face_value_from==10 and out.iloc[1].face_value_to==1
    assert out.iloc[2].cash_amount==2
    assert review.empty


def test_unknown_action_is_preserved_for_manual_review():
    source=pd.DataFrame([{"SYMBOL":"ABC","SERIES":"EQ","PURPOSE":"Some new corporate event","EX-DATE":"bad"}])
    out,review=normalize(source,"sample.csv")
    assert len(out)==1 and len(review)==1
    assert out.iloc[0].purpose_raw=="Some new corporate event"
    assert out.iloc[0].review_status=="REVIEW_REQUIRED"
