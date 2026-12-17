"""JSP 752 (v67.1) subsistence checks. Pure functions, no I/O.

Warns and calculates; the user confirms every figure.
"""
from datetime import date, datetime, timedelta

GRATUITY_LIMIT = 0.20          # 05.0111
DS_MIN_HOURS = 5               # 05.0110
AGGREGATE_MIN_NIGHTS = 2       # 05.0110
FIA_FOOD_ELEMENT_GBP = 6.83    # JSP 752 Ch 3 Sect 1, 1 Apr 26: food element JPA abates per day
FIA_MAX_DAYS = 10              # 05.0508d: FIA ceases on the 11th day away


def _item_split(r: dict) -> dict:
    """Itemised receipt (group bills). Each item has a line price for `qty` units and the user ticks
    how many are theirs (`mine_qty`) and whether it is alcohol. Tax and tip follow the items.
    """
    items = r["items"]
    tax = r.get("tax", 0.0) or 0.0
    alc_tax = r.get("alcohol_tax", 0.0) or 0.0
    tip = r.get("tip", 0.0) or 0.0
    sub = sum(i["price"] for i in items)
    alc_all = sum(i["price"] for i in items if i["alcohol"])
    mine_food = mine_alc = 0.0
    for i in items:
        part = i["price"] * i["mine_qty"] / i["qty"]
        if i["alcohol"]:
            mine_alc += part
        else:
            mine_food += part
    if sub <= 0:
        return dict(sub=0, mine_food=0, mine_alc=0, food_tax=0, alc_tax=0, tip=0)
    if alc_tax > 0 and sub > alc_all:                      # US style: separate liquor tax line (e.g. MD 6% / 9%)
        food_rate = (tax - alc_tax) / (sub - alc_all)
        alc_rate = alc_tax / alc_all if alc_all else 0.0
    else:                                                   # one tax line: spread it evenly over the items
        food_rate = alc_rate = tax / sub
    return dict(sub=sub, mine_food=mine_food, mine_alc=mine_alc, food_tax=mine_food * food_rate,
                alc_tax=mine_alc * alc_rate, tip=tip)


def _meal_parts(r: dict) -> tuple[float, float]:
    """(claimable food bill incl. its tax, the tip that belongs to it) for one meal receipt.

    amount = total paid. tax (sales tax/VAT) and tip (gratuity/service charge) are inside it.
    DS reimburses tax and gratuities (05.0110) but not alcohol (05.0119), so alcohol and the
    tax and tip on it are left out. On a group bill only the user's own items count.
    """
    if r.get("items"):
        x = _item_split(r)
        if x["sub"] <= 0:
            return 0.0, 0.0
        return x["mine_food"] + x["food_tax"], x["tip"] * x["mine_food"] / x["sub"]
    tax = r.get("tax", 0.0) or 0.0
    sub = max(r["amount"] - tax - r["tip"], 0.0)          # items before tax and tip
    if sub <= 0:
        return 0.0, 0.0
    food = max(sub - r["alcohol"], 0.0)
    share = food / sub
    return food + tax * share, r["tip"] * share


def eligible_meal(r: dict) -> float:
    """Claimable part of one meal receipt, before the cap. Gratuity is limited to 20% of the bill (05.0111)."""
    bill, tip = _meal_parts(r)
    return round(bill + min(tip, GRATUITY_LIMIT * bill), 2)


def my_share(r: dict) -> float | None:
    """What the user's own items cost them in total (food, drink, tax and tip). Only for itemised
    receipts; the rest of the bill is what the group owes back."""
    if not r.get("items"):
        return None
    x = _item_split(r)
    if x["sub"] <= 0:
        return 0.0
    mine = x["mine_food"] + x["mine_alc"]
    return round(mine + x["food_tax"] + x["alc_tax"] + x["tip"] * mine / x["sub"], 2)


def add_months(d: datetime, months: int) -> datetime:
    y, m = divmod(d.month - 1 + months, 12)
    y += d.year
    m += 1
    last = [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28,
            31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return d.replace(year=y, month=m, day=min(d.day, last))


def purge_date(submitted_at: str | None) -> str | None:
    """Receipts may go 24 months after the claim was submitted (04.0303)."""
    if not submitted_at:
        return None
    return add_months(datetime.fromisoformat(submitted_at), 24).date().isoformat()


def _rate(currency: str, fx) -> float | None:
    """Local currency per 1 GBP: 1 for GBP, else the user's yardstick rate, else unknown."""
    if currency == "GBP":
        return 1.0
    fx = float(fx or 0)
    return fx if fx > 0 else None


def countries_of(trip: dict) -> dict:
    """{name: {country, currency, cap, rate}} for the trip's main country and any others visited."""
    table = {trip["country"]: dict(country=trip["country"], currency=trip["currency"], cap=float(trip["daily_cap"]),
                                   rate=_rate(trip["currency"], trip.get("fx_rate")))}
    for x in trip.get("extra_countries") or []:
        table.setdefault(x["country"], dict(country=x["country"], currency=x["currency"], cap=float(x["daily_cap"]),
                                            rate=_rate(x["currency"], x.get("fx_rate"))))
    return table


def compute(trip: dict, receipts: list[dict]) -> dict:
    start = datetime.fromisoformat(trip["start"])
    end = datetime.fromisoformat(trip["end"])
    nights = (end.date() - start.date()).days
    days = nights + 1
    table = countries_of(trip)
    primary = trip["country"]
    multi = len(table) > 1
    warnings: list[str] = []

    def cty(r: dict) -> str:
        c = r.get("country") or primary
        if c not in table:
            warnings.append(f"{r.get('merchant') or r['date']}: country {c} is not on this trip; counted as {primary}")
            return primary
        return c

    meals = [r for r in receipts if r["category"] == "meal"]
    stays = [r for r in receipts if r["category"] == "accommodation"]

    # --- day subsistence: what was spent on each date, in each country --------------
    per_day: dict[str, dict[str, float]] = {}
    for r in meals:
        c = cty(r)
        per_day.setdefault(r["date"], {})
        per_day[r["date"]][c] = per_day[r["date"]].get(c, 0.0) + eligible_meal(r)

    # One claim per date. A date with meals in two countries is claimed in one currency against the
    # highest of the countries' caps (05.0113), so it is converted at the user's yardstick rates.
    entries: list[tuple[str, str, float]] = []        # (date, claim country, amount in that country's currency)
    for d, parts in sorted(per_day.items()):
        if len(parts) == 1:
            (c, v), = parts.items()
            entries.append((d, c, v))
            continue
        rates = {c: table[c]["rate"] for c in parts}
        names = " and ".join(sorted(parts))
        if any(v is None for v in rates.values()):
            warnings.append(f"{d}: meals in {names}. Add a rate for each non-GBP country on the trip so they can be combined (05.0113)")
            for c, v in sorted(parts.items()):
                entries.append((d, c, v))
            continue
        best = max(parts, key=lambda c: table[c]["cap"] / rates[c])
        amount = sum(v / rates[c] for c, v in parts.items()) * rates[best]
        entries.append((d, best, round(amount, 2)))
        warnings.append(f"{d}: meals in {names}. Claimed in {table[best]['currency']} against the higher cap "
                        f"({table[best]['cap']:.2f}), converted at your rates (05.0113); enter it under {best}")

    window = {(start.date() + timedelta(days=i)).isoformat() for i in range(days)}
    assigned = {d: primary for d in window}           # days with no meals count towards the main country
    for d, c, _ in entries:
        assigned[d] = c

    aggregated = nights >= AGGREGATE_MIN_NIGHTS
    ds_by: dict[str, float] = {}
    spent_by: dict[str, float] = {}
    for d, c, v in entries:
        spent_by[c] = round(spent_by.get(c, 0.0) + v, 2)
    if aggregated:                                    # aggregation stays inside one country (05.0110)
        for c in table:
            days_c = sum(1 for d, x in assigned.items() if d in window and x == c)
            if c in spent_by:
                ds_by[c] = min(spent_by[c], table[c]["cap"] * max(days_c, 1))
                if spent_by[c] > table[c]["cap"] * max(days_c, 1):
                    warnings.append(f"{c}: total {spent_by[c]:.2f} is over the aggregated cap {table[c]['cap'] * max(days_c, 1):.2f}")
    else:
        for d, c, v in entries:
            cap = table[c]["cap"]
            ds_by[c] = ds_by.get(c, 0.0) + min(v, cap)
            if v > cap:
                warnings.append(f"{d}: spent {v:.2f}, over the {cap:.2f} cap; the excess is not claimable")
    ds_by = {c: round(v, 2) for c, v in ds_by.items()}

    if multi:
        cap_note = "caps: " + ", ".join(f"{c} {x['cap']:.2f} {x['currency']}" for c, x in table.items())
    elif aggregated:
        cap_note = f"aggregated over {days} days, cap {table[primary]['cap'] * days:.2f}"
    else:
        cap_note = f"daily cap {table[primary]['cap']:.2f}"

    if trip.get("fia"):
        note = ("FIA: enter the figure above in JPA; JPA takes the FIA food element off itself "
                "(05.0124), so do not take it off here. No MOE or daily food charge refund with FIA (05.0509a)")
        if days > FIA_MAX_DAYS:
            note += f". FIA stops on day {FIA_MAX_DAYS + 1} away (05.0508d), so days after that are not abated"
        warnings.append(note)
        for c, x in table.items():
            if c not in spent_by:
                continue
            pre = f"{c}: " if multi else ""
            rate = x["rate"]
            if x["currency"] == "GBP":
                floor, unit = FIA_FOOD_ELEMENT_GBP, "GBP"
            elif rate:
                floor = FIA_FOOD_ELEMENT_GBP * rate          # rate = local currency per 1 GBP, a yardstick only
                unit = f"{x['currency']} (approx, at your yardstick rate; the Army rate differs)"
            else:
                floor = None
            if floor is None:
                warnings.append(f"{pre}JPA rejects a day if the amount is not more than the FIA food element ({FIA_FOOD_ELEMENT_GBP:.2f} GBP per day, converted); add a yardstick rate to the trip to check small days")
            elif aggregated:
                fia_days = sum(1 for d, a in assigned.items() if d in window and a == c
                               and (date.fromisoformat(d) - start.date()).days + 1 <= FIA_MAX_DAYS)
                total_floor = floor * max(fia_days, 1)
                if 0 < ds_by.get(c, 0) <= total_floor:
                    warnings.append(f"{pre}JPA will reject this: {ds_by[c]:.2f} is not more than the FIA food element ({total_floor:.2f} {unit}), so nothing is reimbursable")
            else:
                for d, cc, v in entries:
                    if cc == c and min(v, x["cap"]) <= floor:
                        warnings.append(f"{d}: {pre}{min(v, x['cap']):.2f} is not more than the FIA food element ({floor:.2f} {unit}); JPA rejects zero or negative amounts, so leave it out")

    hours = (end - start).total_seconds() / 3600
    if nights == 0 and "T" in trip["start"] and "T" in trip["end"] and hours <= DS_MIN_HOURS and meals:
        warnings.append(f"Only {hours:.1f}h away: DS needs more than {DS_MIN_HOURS}h (05.0110)")

    for r in meals:
        if r.get("items"):
            alc_mine = sum(i["price"] * i["mine_qty"] / i["qty"] for i in r["items"] if i["alcohol"])
            if alc_mine > 0:
                warnings.append(f"{r['merchant'] or r['date']}: your alcohol {alc_mine:.2f} left out, with its tax and tip (05.0119)")
            if all(i["mine_qty"] == i["qty"] for i in r["items"]) and len(r["items"]) > 3:
                warnings.append(f"{r['merchant'] or r['date']}: every item is ticked as yours; untick what the group ate")
        elif r["alcohol"] > 0:
            warnings.append(f"{r['merchant'] or r['date']}: alcohol {r['alcohol']:.2f} removed (05.0119)")
        bill, tip = _meal_parts(r)
        if tip > GRATUITY_LIMIT * bill + 0.005:
            warnings.append(f"{r['merchant'] or r['date']}: gratuity over 20% of the bill, limited (05.0111)")

    for r in receipts:
        if not r.get("has_image"):
            warnings.append(f"{r['merchant'] or r['date']}: no receipt image; complete JPA F025A (04.0303)")

    # --- night subsistence / PAR -------------------------------------------
    ns_by: dict[str, float] = {}
    for r in stays:
        c = cty(r)
        ns_by[c] = round(ns_by.get(c, 0.0) + r["amount"], 2)
    if stays and trip["type"] == "day":
        warnings.append("Accommodation on a day trip: check you are entitled to NS")
    if stays:
        warnings.append("NS needs a Non-Availability Certificate or hosting-unit letter (05.0107)")
    par = round(trip["par_nights"] * trip["par_rate"], 2)
    if par and trip["par_nights"] > nights:
        warnings.append("More PAR nights than nights away")
    if par:
        warnings.append("PAR is taxable and covers all meals for that 24h: no DS for those periods (05.0108b)")

    jpa = []
    for c, x in table.items():
        if c in ds_by or (c == primary and not ds_by):
            jpa.append({"jpa_option": "Subsistence Expense", "type": "Day Subsistence (DS)", "country": c,
                        "currency": x["currency"], "amount": ds_by.get(c, 0.0)})
    for c, v in ns_by.items():
        jpa.append({"jpa_option": "Subsistence Expense", "type": "Night Subsistence (NS) actuals", "country": c,
                    "currency": table[c]["currency"], "amount": v})
    if par:
        jpa.append({"jpa_option": "Subsistence Expense", "type": "Private Arrangements Rate (PAR)", "country": primary,
                    "currency": table[primary]["currency"], "amount": par})
    one_currency = len({l["currency"] for l in jpa}) == 1
    return {
        "currency": table[primary]["currency"],
        "multi_country": multi,
        "nights": nights,
        "days": days,
        "cap_note": cap_note,
        "ds_spent": round(sum(spent_by.values()), 2) if not multi else None,
        "ds_claim": round(sum(ds_by.values()), 2) if one_currency else None,
        "ns_claim": round(sum(ns_by.values()), 2) if one_currency else None,
        "par_claim": par,
        "total_local": round(sum(l["amount"] for l in jpa), 2) if one_currency else None,
        "warnings": warnings,
        "jpa": jpa,
    }
