from scripts.price_baseline import build_price_baselines, market_value_signal, price_position, sqm_bucket


def test_sqm_bucket_is_deterministic():
    assert sqm_bucket(19) == "under_20"
    assert sqm_bucket(20) == "20_29"
    assert sqm_bucket(30) == "30_59"
    assert sqm_bucket(60) == "60_plus"


def test_baseline_uses_total_monthly_and_returns_percentiles():
    rows = [
        {"area": "Valby", "sqm": 45, "total_monthly": 9000, "monthly_rent": 8500},
        {"area": "Valby", "sqm": 48, "total_monthly": 10000, "monthly_rent": 9500},
        {"area": "Valby", "sqm": 42, "total_monthly": 11000, "monthly_rent": 10500},
    ]
    baselines = build_price_baselines(rows)
    assert len(baselines) == 1
    assert baselines[0]["area"] == "valby"
    assert baselines[0]["median_price"] == 10000
    assert baselines[0]["sample_size"] == 3
    assert price_position(8000, baselines[0])["label"] == "good_value"


def test_market_value_signal_is_bounded_and_explainable():
    baselines = {
        ("valby", "30_59"): {
            "area": "valby",
            "sqm_bucket": "30_59",
            "sample_size": 10,
            "median_price": 10000,
        }
    }

    signal = market_value_signal(
        {"area": "Valby", "sqm": 45, "total_monthly": 8000},
        baselines,
    )

    assert signal == {
        "label": "good_value",
        "delta_pct": -20.0,
        "points": 8,
        "sample_size": 10,
    }


def test_market_value_signal_is_neutral_without_reliable_baseline():
    signal = market_value_signal(
        {"area": "valby", "sqm": 45, "total_monthly": 8000},
        {("valby", "30_59"): {"sample_size": 4, "median_price": 10000}},
    )

    assert signal["label"] == "unknown"
    assert signal["points"] == 0
