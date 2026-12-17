from datetime import datetime

from app import rules


def trip(**kw):
    t = dict(type="day", country="Testland", daily_cap=30.0, fx_rate=1.0, currency="GBP", par_nights=0, par_rate=35.0,
             start="2026-03-02T07:00", end="2026-03-02T19:00")
    t.update(kw)
    return t


def meal(date="2026-03-02", amount=10.0, tip=0.0, alcohol=0.0, merchant="x", tax=0.0):
    return dict(category="meal", date=date, amount=amount, tip=tip, alcohol=alcohol, tax=tax,
                merchant=merchant, has_image=True)


def test_daily_cap_applies_per_day():
    s = rules.compute(trip(), [meal(amount=20), meal(amount=25)])
    assert s["ds_spent"] == 45 and s["ds_claim"] == 30


def test_alcohol_removed():
    assert rules.eligible_meal(meal(amount=25, alcohol=8)) == 17


def test_gratuity_limited_to_20_percent_of_bill():
    # bill 20, tip 8 -> only 4 allowed
    assert rules.eligible_meal(meal(amount=28, tip=8)) == 24


def test_aggregation_over_two_nights_uses_whole_trip_cap():
    t = trip(end="2026-03-04T19:00")
    rs = [meal("2026-03-02", 40), meal("2026-03-03", 10), meal("2026-03-04", 10)]
    s = rules.compute(t, rs)
    assert s["days"] == 3 and s["ds_claim"] == 60  # 60 spent, cap 90: not limited per day


def test_one_night_is_not_aggregated():
    t = trip(end="2026-03-03T09:00")
    s = rules.compute(t, [meal("2026-03-02", 40)])
    assert s["ds_claim"] == 30


def test_under_five_hours_warns():
    s = rules.compute(trip(end="2026-03-02T11:00"), [meal()])
    assert any("5h" in w for w in s["warnings"])


def test_par_and_ns_lines():
    t = trip(type="detached", end="2026-03-04T10:00", par_nights=1)
    stay = dict(category="accommodation", date="2026-03-02", amount=95.0, tip=0, alcohol=0, merchant="h", has_image=True)
    s = rules.compute(t, [stay])
    assert s["ns_claim"] == 95 and s["par_claim"] == 35 and s["total_local"] == 130


def test_purge_date_is_24_months_after_submission():
    assert rules.purge_date("2026-03-31T10:00:00") == "2028-03-31"
    assert rules.purge_date("2026-02-28T10:00:00") == "2028-02-28"
    assert rules.purge_date("2024-02-29T10:00:00") == "2026-02-28"
    assert rules.purge_date(None) is None


def test_fia_does_not_change_the_figure_because_jpa_abates():
    assert rules.compute(trip(fia=True), [meal(amount=40)])["ds_claim"] == 30
    assert rules.compute(trip(fia=True), [meal(amount=5)])["ds_claim"] == 5
    assert any("JPA takes the FIA" in w for w in rules.compute(trip(fia=True), [meal()])["warnings"])


def test_fia_warns_about_day_11_on_long_trips():
    t = trip(fia=True, end="2026-03-13T19:00")
    assert any("day 11" in w for w in rules.compute(t, [meal()])["warnings"])


def test_fia_off_changes_nothing():
    assert rules.compute(trip(), [meal(amount=20)])["ds_claim"] == 20


def test_fia_warns_when_day_would_be_zero_in_jpa():
    w = rules.compute(trip(fia=True), [meal(amount=5)])["warnings"]
    assert any("leave it out" in x for x in w)
    w = rules.compute(trip(fia=True), [meal(amount=20)])["warnings"]
    assert not any("leave it out" in x for x in w)


def test_overseas_fia_check_uses_yardstick_rate():
    t = trip(currency="USD", fx_rate=1.3333, daily_cap=110, fia=True)   # 1 GBP = 1.3333 USD, so 6.83 GBP is about 9.11 USD
    assert any("leave it out" in x for x in rules.compute(t, [meal(amount=8)])["warnings"])
    assert not any("leave it out" in x for x in rules.compute(t, [meal(amount=50)])["warnings"])
    t["fx_rate"] = 0
    assert any("add a yardstick" in x for x in rules.compute(t, [meal(amount=8)])["warnings"])


def test_us_receipt_with_beer_tax_and_tip():
    # Hotel bar: pizza 17.00 + 4 x Heineken 26.00 = 43.00, tip 8.60, tax 3.36, paid 54.96
    r = meal(amount=54.96, tax=3.36, tip=8.60, alcohol=26.00)
    # food 17.00 + its share of tax (3.36 * 17/43 = 1.33) + its share of tip (8.60 * 17/43 = 3.40)
    assert rules.eligible_meal(r) == 21.73


def test_tax_without_alcohol_is_claimable():
    assert rules.eligible_meal(meal(amount=34.41, tax=2.02)) == 34.41


def test_tip_limit_uses_bill_including_tax():
    # Sports bar: subtotal 32.39, tax 2.02, tip 6.94 (21% of the subtotal). Bill 34.41, so 20% = 6.88.
    r = meal(amount=41.35, tax=2.02, tip=6.94)
    assert rules.eligible_meal(r) == 41.29


GROUP = dict(category="meal", date="2026-09-17", merchant="Group dinner", amount=278.24, tax=13.98, alcohol_tax=1.62, tip=40.31,
            alcohol=0, has_image=True, items=[
                dict(name="HP+BBQ Dinner", qty=5, price=189.95, mine_qty=1, alcohol=False),
                dict(name="Diet Pepsi", qty=2, price=7.00, mine_qty=1, alcohol=False),
                dict(name="Miller Lite", qty=3, price=18.00, mine_qty=0, alcohol=True),
                dict(name="Lychee Lemonade", qty=1, price=4.50, mine_qty=1, alcohol=False),
                dict(name="Watermelon Lemonade", qty=1, price=4.50, mine_qty=0, alcohol=False)])


def test_group_bill_only_my_items_count():
    # mine: 1/5 of 189.95 + 1/2 of 7.00 + lychee 4.50 = 45.99; food tax rate 12.36/205.95 = 6%
    r = rules.eligible_meal(GROUP)
    bill = 45.99 * 1.06
    tip = 40.31 * 45.99 / 223.95
    assert abs(r - (bill + min(tip, 0.2 * bill))) < 0.02


def test_group_bill_others_owe():
    mine = rules.my_share(GROUP)
    assert abs(mine - 45.99 * 1.06 - 40.31 * 45.99 / 223.95) < 0.02
    assert 278.24 - mine > 220


def test_my_beer_on_group_bill_is_left_out_but_costs_me():
    k = {**GROUP, "items": [dict(i) for i in GROUP["items"]]}
    k["items"][2]["mine_qty"] = 2                      # I drank 2 of the 3 Miller Lites (12.00 + 9% liquor tax)
    assert abs(rules.eligible_meal(k) - rules.eligible_meal(GROUP)) < 0.001
    assert abs(rules.my_share(k) - rules.my_share(GROUP) - (12.00 * 1.09 + 40.31 * 12.0 / 223.95)) < 0.02


def test_single_tax_line_is_spread_over_items():
    r = dict(GROUP, tax=13.98, alcohol_tax=0)
    assert rules.eligible_meal(r) > 0


def multi_trip(**kw):
    # Exercise in the USA ($110 cap) leaving via Heathrow (UK, 30 GBP cap). 1 GBP = 1.25 USD.
    t = trip(type="exercise", country="United States", currency="USD", daily_cap=110.0, fx_rate=1.25,
             start="2026-09-13T07:00", end="2026-09-14T19:00",
             extra_countries=[dict(country="United Kingdom", currency="GBP", daily_cap=30.0, fx_rate=0)])
    t.update(kw)
    return t


def r_in(country, date, amount, **kw):
    return dict(meal(date=date, amount=amount, **kw), country=country)


def test_two_countries_on_the_same_day_use_the_higher_cap_in_one_currency():
    # Heathrow breakfast 10 GBP (= 12.50 USD) and a US dinner 60 USD on day 1: one USD claim, 72.50.
    rs = [r_in("United Kingdom", "2026-09-13", 10.0), r_in("United States", "2026-09-13", 60.0)]
    s = rules.compute(multi_trip(), rs)
    line = [l for l in s["jpa"] if l["type"].startswith("Day")]
    assert len(line) == 1 and line[0]["country"] == "United States" and line[0]["currency"] == "USD"
    assert line[0]["amount"] == 72.5
    assert any("05.0113" in w for w in s["warnings"])


def test_mixed_day_is_capped_at_the_highest_limit():
    rs = [r_in("United Kingdom", "2026-09-13", 20.0), r_in("United States", "2026-09-13", 100.0)]
    s = rules.compute(multi_trip(end="2026-09-13T19:00"), rs)
    assert s["jpa"][0]["amount"] == 110.0              # 100 + 25 = 125 USD, capped at 110


def test_separate_countries_on_different_days_get_separate_lines():
    rs = [r_in("United Kingdom", "2026-09-13", 12.0), r_in("United States", "2026-09-14", 50.0)]
    s = rules.compute(multi_trip(), rs)
    got = {l["country"]: (l["currency"], l["amount"]) for l in s["jpa"] if l["type"].startswith("Day")}
    assert got == {"United Kingdom": ("GBP", 12.0), "United States": ("USD", 50.0)}
    assert s["total_local"] is None                     # two currencies: no single total


def test_missing_rate_stops_the_mixed_day_being_combined():
    t = multi_trip(fx_rate=0)
    rs = [r_in("United Kingdom", "2026-09-13", 10.0), r_in("United States", "2026-09-13", 60.0)]
    s = rules.compute(t, rs)
    assert any("Add a rate" in w for w in s["warnings"])
