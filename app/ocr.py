"""Receipt OCR. Suggests values; the user always confirms them."""
import io
import re
from datetime import date

from PIL import Image, ImageOps

MONEY = re.compile(r"(?<![\d.])(\d{1,5}[.,]\d{2})(?!\d)")
NUM_DATE = re.compile(r"(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?!\d)")
ISO_DATE = re.compile(r"(?<!\d)(20\d{2})[/.\-](\d{1,2})[/.\-](\d{1,2})(?!\d)")
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DAY_MON_YEAR = re.compile(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?[\s\-/.]*" + MON + r"[\s\-/.,']*(\d{4}|\d{2})(?!\d)", re.I)
MON_DAY_YEAR = re.compile(MON + r"[\s\-/.]*(\d{1,2})(?:st|nd|rd|th)?[\s,\-/.]+(\d{4})(?!\d)", re.I)
US_NAMES = {"usa", "us", "united states", "united states of america"}


MON_DAY_QYY = re.compile(MON + r"[\s\-]*(\d{1,2})\s*['\u2019\u2018`\u00b4]\s*(\d{2})(?!\d)", re.I)


def _ok(y: int, m: int, d: int) -> str | None:
    y += 2000 if y < 100 else 0
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


def find_dates(text: str, prefer_mdy: bool = False) -> list[str]:
    """Every plausible date on the receipt, best guess first. Numeric dates that
    could be day/month or month/day give both readings (the trip window picks)."""
    out: list[str] = []
    text = re.sub(r"\$(?=ep\b|ep\d)", "S", text)       # thermal-print OCR reads "Sep" as "$ep"

    def add(v):
        if v and v not in out:
            out.append(v)
    for m in ISO_DATE.finditer(text):
        add(_ok(int(m[1]), int(m[2]), int(m[3])))
    for m in DAY_MON_YEAR.finditer(text):
        add(_ok(int(m[3]), MONTHS[m[2][:3].lower()], int(m[1])))
    for m in MON_DAY_YEAR.finditer(text):
        add(_ok(int(m[3]), MONTHS[m[1][:3].lower()], int(m[2])))
    for m in MON_DAY_QYY.finditer(text):
        add(_ok(int(m[3]), MONTHS[m[1][:3].lower()], int(m[2])))
    for m in NUM_DATE.finditer(text):
        a, b, y = int(m[1]), int(m[2]), int(m[3])
        order = [(a, b), (b, a)] if prefer_mdy else [(b, a), (a, b)]   # (month, day)
        for mo, d in order:
            add(_ok(y, mo, d))
    return out


def pick_date(cands: list[str], start: str | None, end: str | None) -> str | None:
    """First candidate inside the trip window, else the first one found."""
    if start and end:
        for c in cands:
            if start[:10] <= c <= end[:10]:
                return c
    return cands[0] if cands else None


def normalise(raw: bytes) -> Image.Image:
    """Apply phone rotation, drop EXIF (which can hold GPS), cap the size."""
    img = Image.open(io.BytesIO(raw))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((2000, 2800))
    return img


ALCOHOL = re.compile(
    r"\b(heineken|corona|budweiser|bud\s*light|coors|miller|stella|guinness|peroni|carlsberg|modelo|blue\s*moon|"
    r"sam\s*adams|yuengling|michelob|pbr|ipa|draft|draught|pint|pitcher|beer|lager|ale|stout|porter|cider|"
    r"wine|chardonnay|merlot|cabernet|pinot|prosecco|champagne|sangria|mimosa|spritz|"
    r"vodka|gin|rum|whisk(?:e)?y|bourbon|scotch|tequila|brandy|cognac|liqueur|margarita|mojito|martini|"
    r"cocktail|shot|bloody\s*mary|old\s*fashioned|spirit)\b", re.I)
ITEM_QTY = re.compile(r"^\W{0,3}(\d{1,2})\s+(?!\d)(.+?)\s+\$?\s*(\d{1,4}[.,]\d{2})\s*$")
ITEM_PLAIN = re.compile(r"^(.*?[A-Za-z]{3}.*?)\s+\$?\s*(\d{1,4}[.,]\d{2})\s*$")
PRICE_END = re.compile(r"(\d{1,4}[.,]\d{2})\s*$")
SKIP_MERCHANT = re.compile(r"dine\s*in|take\s*-?out|to\s*go|eat\s*in|reprint|closed check|copy|receipt|duplicate|invoice|guest check|^check\b|welcome|thank", re.I)


def _money(line: str) -> float | None:
    m = MONEY.findall(line)
    return float(m[-1].replace(",", ".")) if m else None


def _fields(text: str) -> dict:
    """Pull total / subtotal / tax / tip / alcohol lines out of one OCR pass."""
    f: dict = {"total": None, "sub": None, "tax": None, "tip": None, "alc": 0.0, "alc_n": 0, "items": 0.0, "liq": None, "tax_main": None, "item_list": []}
    for ln in (x.strip() for x in text.splitlines()):
        low = ln.lower()
        v = _money(ln)
        if re.search(r"sub\s*-?\s*tota", low):
            f["sub"] = v if v is not None else f["sub"]
        elif re.search(r"\b(liquor|alcohol)\b.*%|%.*\b(liquor|alcohol)\b|(liquor|alcohol)\s*tax", low):
            f["liq"] = v if v is not None else f["liq"]
        elif re.search(r"\btax\b|\bvat\b", low):
            f["tax_main"] = v if v is not None else f["tax_main"]
            f["tax"] = f["tax_main"]
        elif re.search(r"\btips?\b|gratuity|service\s*(charge|fee)|\bsvc\b", low) and not re.search(r"tota[l]?\s*paid", low):
            f["tip"] = v if v is not None else f["tip"]
        elif re.search(r"total\s*paid|amount\s*due|balance\s*due|payment|grand\s*total|to\s*pay|\btota[l1|]\b", low):
            if v is not None:
                f["total"] = v
        else:
            m = PRICE_END.search(ln)
            if m and re.search(r"[A-Za-z]{3}", ln):
                price = float(m[1].replace(",", "."))
                f["items"] += price
                is_alc = bool(ALCOHOL.search(ln))
                if is_alc:
                    f["alc"] += price
                    f["alc_n"] += 1
                q = ITEM_QTY.match(ln)
                if q:
                    f["item_list"].append({"name": q[2].strip(" .:$"), "qty": int(q[1]), "price": price, "alcohol": is_alc})
                else:
                    p2 = ITEM_PLAIN.match(ln)
                    if p2:
                        f["item_list"].append({"name": p2[1].strip(" .:$"), "qty": 1, "price": price, "alcohol": is_alc})
    if f["liq"] is not None and f["tax_main"] is not None:       # two tax lines: the total tax is both
        f["tax"] = round(f["tax_main"] + f["liq"], 2)
    return f


def _passes(img: Image.Image):
    """Faint thermal print (Sub-total / Tip / Tax lines) only reads after the mid-greys
    are darkened, so run several contrast treatments and combine them."""
    g = ImageOps.autocontrast(img.convert("L"), cutoff=2)
    for gamma, psm in ((1.0, 6), (2.0, 6), (3.5, 4), (3.5, 6), (5.0, 6)):
        v = g if gamma == 1.0 else ImageOps.autocontrast(g.point(lambda p, gm=gamma: int(255 * ((p / 255) ** gm))))
        yield v, psm


def _vote(vals: list) -> list:
    from collections import Counter
    c = Counter(v for v in vals if v is not None)
    return [v for v, _ in c.most_common(4)] + [None]      # None: the field may genuinely be absent


def _reconcile(fs: list[dict]) -> dict:
    """Choose total/sub/tax/tip by vote, preferring combinations where sub + tax + tip = total."""
    from collections import Counter
    from itertools import product
    cnt = {k: Counter(f[k] for f in fs if f[k] is not None) for k in ("total", "sub", "tax", "tip")}
    best, best_key = None, None
    for total, sub, tax, tip in product(*(_vote([f[k] for f in fs]) for k in ("total", "sub", "tax", "tip"))):
        known = [x for x in (total, sub, tax, tip) if x is not None]
        full = None not in (total, sub, tax, tip)
        ok = (abs(sub + tax + tip - total) < 0.015) if full else True
        if full and not ok:
            continue
        votes = sum(cnt[k][v] for k, v in zip(("total", "sub", "tax", "tip"), (total, sub, tax, tip)) if v is not None)
        key = (cnt["total"][total] if total is not None else 0, votes, full and ok)   # the total is the most trusted field
        if best_key is None or key > best_key:
            best, best_key = dict(total=total, sub=sub, tax=tax, tip=tip), key
    r = best or dict(total=None, sub=None, tax=None, tip=None)
    t, sb, tx, tp = r["total"], r["sub"], r["tax"], r["tip"]
    if t is not None and sb is not None and tp is None and t >= sb:
        # The subtotal and total are large print and read reliably; the small tax figure often is not.
        rem = round(t - sb, 2)
        if tx is not None and rem - tx >= 0.05 * sb:
            r["tip"] = round(rem - tx, 2)              # a plausible tip is left over after the tax
        elif rem <= 0.12 * sb:
            r["tax"] = rem                             # no tip line: the difference is the tax
    elif t is not None:                                # fill one missing piece by subtraction
        if sb is None and tx is not None and tp is not None:
            r["sub"] = round(t - tx - tp, 2)
        elif tx is None and sb is not None and tp is not None:
            r["tax"] = round(t - sb - tp, 2)
    return r


def _alcohol(fs: list[dict], sub: float | None) -> float:
    """Alcohol total. A pass whose item lines add up to the subtotal read every price right,
    so trust that one; otherwise take the commonest total among the passes that found most drinks."""
    from collections import Counter
    if sub is not None:
        exact = [f["alc"] for f in fs if f["alc_n"] and abs(f["items"] - sub) < 0.015]
        if exact:
            return round(Counter(round(x, 2) for x in exact).most_common(1)[0][0], 2)
    most = max((f["alc_n"] for f in fs), default=0)
    if not most:
        return 0.0
    alc = Counter(round(f["alc"], 2) for f in fs if f["alc_n"] == most).most_common(1)[0][0]
    return alc if sub is None or alc <= sub else 0.0


def _same_item(a: str, b: str) -> bool:
    from difflib import SequenceMatcher
    x, y = re.sub(r"[^a-z]", "", a.lower()), re.sub(r"[^a-z]", "", b.lower())
    return bool(x and y) and (SequenceMatcher(None, x, y).ratio() >= 0.7 or x[:5] == y[:5])


def _items(fs: list[dict], sub: float | None) -> tuple[list[dict], bool]:
    """Item list built from every OCR pass. One pass gives the lines; the others vote on each item's
    price and quantity (a leading '3' or a '$18.00' is often dropped or misread in one pass). The prices
    chosen are the ones that add up to the subtotal."""
    from collections import Counter
    cands = [f["item_list"] for f in fs if f["item_list"]]
    if not cands:
        return [], False
    ref = max(cands, key=len)
    out = []
    for it in ref:
        match = [it] + [j for lst in cands if lst is not ref for j in lst if _same_item(it["name"], j["name"])]
        prices = [p for p, _ in Counter(round(m["price"], 2) for m in match).most_common()]
        names = Counter(m["name"] for m in match)
        qtys = Counter(m["qty"] for m in match)          # commonest reading; on a tie the larger (a leading digit is often dropped)
        name = max(names, key=lambda n: (names[n], len(n)))
        name = re.sub(r"^(?:[a-z]{1,2}\s+)+(?=[A-Z0-9])", "", name)    # stray lowercase noise before the name
        out.append({"name": name, "qty": max(qtys, key=lambda q: (qtys[q], q)),
                    "price": prices[0], "alcohol": any(m["alcohol"] for m in match), "_alts": prices[1:]})
    total = lambda: round(sum(i["price"] for i in out), 2)
    ok = sub is not None and abs(total() - sub) < 0.015
    if sub is not None and not ok:                       # try one, then two, alternative readings
        from itertools import combinations
        base = [i["price"] for i in out]
        slots = [(k, alt) for k, i in enumerate(out) for alt in i["_alts"]]
        for n in (1, 2):
            for combo in combinations(slots, n):
                if len({k for k, _ in combo}) < n:
                    continue
                trial = list(base)
                for k, alt in combo:
                    trial[k] = alt
                if abs(sum(trial) - sub) < 0.015:
                    for k, alt in combo:
                        out[k]["price"] = alt
                    ok = True
                    break
            if ok:
                break
    for i in out:
        i.pop("_alts")
    return out, ok


def load(raw: bytes) -> tuple[Image.Image, str | None, str]:
    """Open an uploaded photo or PDF. Returns (page image, text embedded in the PDF or None, kind).

    A PDF e-receipt usually carries real text, which is read directly and is more accurate than OCR.
    A scanned PDF has none, so its first page is rendered to an image and OCR'd like a photo."""
    if raw[:5] != b"%PDF-":
        return normalise(raw), None, "image"
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(raw)
    if len(pdf) == 0:
        raise ValueError("empty PDF")
    pages = min(len(pdf), 5)
    text = "\n".join(pdf[i].get_textpage().get_text_range().replace("\r", "") for i in range(pages))
    img = pdf[0].render(scale=2.5).to_pil().convert("RGB")
    img.thumbnail((2000, 2800))
    has_text = len(re.findall(r"[A-Za-z0-9]", text)) > 40
    return img, (text if has_text else None), "pdf"


def read(img: Image.Image, start: str | None = None, end: str | None = None, country: str = "",
         text: str | None = None) -> dict:
    import pytesseract  # imported here so the date/amount helpers can be tested without the OCR engine
    from concurrent.futures import ThreadPoolExecutor

    def run(vp):
        v, psm = vp
        return pytesseract.image_to_string(v, config=f"--psm {psm}")

    if text:                                             # text taken straight from a PDF: nothing to OCR
        texts = [text]
    else:
        with ThreadPoolExecutor(max_workers=4) as ex:
            texts = list(ex.map(run, list(_passes(img))))
    fs = [_fields(t) for t in texts]
    best_text = max(texts, key=lambda t: len(MONEY.findall(t)))
    lines = [ln.strip() for ln in best_text.splitlines() if ln.strip()]
    merchant = next((ln for ln in lines if re.search(r"[A-Za-z]{3}", ln) and not SKIP_MERCHANT.search(ln)), "")

    r = _reconcile(fs)
    total = r["total"]
    if total is None:                                    # no labelled total: largest amount seen
        allm = [float(x.replace(",", ".")) for x in MONEY.findall(best_text)]
        total = max(allm) if allm else None
    alc = _alcohol(fs, r["sub"])

    cands: list[str] = []
    for t in texts:
        for d in find_dates(t, prefer_mdy=country.strip().lower() in US_NAMES):
            if d not in cands:
                cands.append(d)
    day = pick_date(cands, start, end)
    items, items_ok = _items(fs, r["sub"])
    from collections import Counter
    liq = Counter(f["liq"] for f in fs if f["liq"] is not None).most_common(1)

    return {"merchant": merchant[:60], "amount": total, "subtotal": r["sub"], "tax": r["tax"], "tip": r["tip"],
            "alcohol": alc or None, "items": items, "items_add_up": items_ok,
            "alcohol_tax": liq[0][0] if liq else None, "alcohol_suspected": any(ALCOHOL.search(t) for t in texts),
            "date": day, "date_candidates": cands[:4], "text": best_text}
