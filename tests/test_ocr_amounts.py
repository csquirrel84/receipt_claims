from app import ocr

# OCR passes of a hotel bar receipt: each pass misses something.
PASSES = [
    "PEPPERONI PIZZA 17.00\nHEINEKEN 6.50\nHEINEKEN 6.50\nHEINEKEN 6.50\nHEINEKEN 6.50\nSub-total: 43.00\nTip Total: 8.60\nPayment: 54.96\nTotal Paid: 54.96",
    "PEPPERONI PIZZA 17.00\nHEINEKEN 6.50\nHEINEKEN 6.50\nSub-total: 43,00\nTip Total: 8.60\nTax Total: 3.36\nPayment: 54.96\nTotal Paid: 54.96",
    "PEPPERONI PIZZA 17.00\nHEINEKEN 6.50\nHEINEKEN 6.50\nHEINEKEN 6.50\nSub-total: 43.00\nTip Total: 8.60\nTax Total: 3.30\nPayment: 54.96",
    "Tip Total: 8.60\nTax Total: 3.36\nPayment: 54.96\nTotal Paid: 54.96",
]


def test_fields_from_one_pass():
    f = ocr._fields(PASSES[1])
    assert (f["sub"], f["tip"], f["tax"], f["total"]) == (43.0, 8.6, 3.36, 54.96)
    assert f["alc"] == 13.0


def test_misread_tax_is_outvoted_and_reconciled():
    r = ocr._reconcile([ocr._fields(t) for t in PASSES])
    assert (r["sub"], r["tax"], r["tip"], r["total"]) == (43.0, 3.36, 8.6, 54.96)


def test_missing_piece_is_derived():
    r = ocr._reconcile([ocr._fields("Sub-total 43.00\nTip 8.60\nTotal 54.96")])
    assert r["tax"] == 3.36


def test_beer_brand_is_alcohol():
    assert ocr.ALCOHOL.search("1 HEINEKEN 6.50") and ocr.ALCOHOL.search("Corona 5.00")
    assert not ocr.ALCOHOL.search("Chicken wrap 5.60")


def test_alcohol_uses_the_pass_whose_items_add_up():
    bad = "PIZZA 17.00\nHEINEKEN 6.90\nHEINEKEN 6.50\nHEINEKEN 6.50\nHEINEKEN 6.50\nSub-total 43.00"   # 6.90 misread
    good = "PIZZA 17.00\nHEINEKEN 6.50\nHEINEKEN 6.50\nHEINEKEN 6.50\nHEINEKEN 6.50\nSub-total 43.00"
    fs = [ocr._fields(bad), ocr._fields(good)]
    assert ocr._alcohol(fs, 43.0) == 26.0


def test_bogus_tip_does_not_override_better_voted_total():
    passes = ["Subtotal 32.39\nTax 2.02\nTotal 34.41", "Subtotal 32.39\nTax 2.02\nTotal 34.41\nTip 0.30\nTotal 34.71",
              "Subtotal 32.39\nTax 2.02\nTotal 34.41"]
    r = ocr._reconcile([ocr._fields(t) for t in passes])
    assert r["total"] == 34.41 and not r["tip"]


def test_sports_bar_tax_comes_from_total_minus_subtotal():
    # Real passes: the tax digit is misread (2.02, 2.92) but subtotal and total agree; no tip line exists.
    passes = ["Subtotal 32.39\nTax 2.02\nTotal 34.71", "Subtotal 32.39\nTax 2.92", "Subtotal 32.39\nTotal 34.71"]
    r = ocr._reconcile([ocr._fields(t) for t in passes])
    assert (r["sub"], r["tax"], r["total"]) == (32.39, 2.32, 34.71) and not r["tip"]


GROUP_PASS = """Hot Pot Restaurant
09/17/26 18:38:03 GST: 5 Guest
5 HP+BBQ Dinner $189.95
2 Diet Pepsi $7.00
3 Miller Lite $18.00
1 Lychee Lemonade $4.50
1 Watermelon Lemonade $4.50
Subtotal $223.95
Tax 6% $12.36
Liquor 9% $1.62
Tips: $40.31
Total: $278.24"""


def test_group_receipt_items_and_two_tax_lines():
    f = ocr._fields(GROUP_PASS)
    assert (f["sub"], f["tip"], f["total"], f["liq"]) == (223.95, 40.31, 278.24, 1.62)
    assert f["tax"] == 13.98
    assert [(i["qty"], i["price"], i["alcohol"]) for i in f["item_list"]] == [
        (5, 189.95, False), (2, 7.0, False), (3, 18.0, True), (1, 4.5, False), (1, 4.5, False)]
    items, ok = ocr._items([f], 223.95)
    assert ok and len(items) == 5


def test_items_vote_across_passes_and_hit_the_subtotal():
    clean = "2 Diet Pepsi $7.00\n3 Miller Lite $18.00\n5 HP+BBQ Dinner $189.95\n1 Lychee Lemonade $4.50\n1 Watermelon $4.50"
    noisy = "1 Diet Pepsi $7.00\n1 Miller Lite $13.00\n5 +8BQ Dinner $189.95\n1 Lychee Lemonade $4.50\n1 Watermelon $4.50"
    fs = [ocr._fields(noisy), ocr._fields("Diet Pepsi $7.00\nMiller Lite $18.00")]
    items, ok = ocr._items(fs, 223.95)
    assert ok
    assert [i["price"] for i in items] == [7.0, 18.0, 189.95, 4.5, 4.5]
    assert items[1]["alcohol"] is True
