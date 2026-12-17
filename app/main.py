import base64
import csv
import json
import io
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.request
import uuid
import zipfile
from datetime import date, datetime
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ocr, rules

DATA = Path(os.environ.get("DATA_DIR", "./data"))
IMG = DATA / "receipts"
IMG.mkdir(parents=True, exist_ok=True)
DB = DATA / "receipts.db"
USER = os.environ.get("APP_USER", "robbo")
PASSWORD = os.environ["APP_PASSWORD"]
MAX_UPLOAD = 15 * 1024 * 1024
HEX = re.compile(r"^[0-9a-f]{32}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS trips(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, type TEXT NOT NULL,
  country TEXT NOT NULL, currency TEXT NOT NULL, daily_cap REAL NOT NULL,
  fx_rate REAL NOT NULL DEFAULT 1, start TEXT NOT NULL, end TEXT NOT NULL,
  par_nights INTEGER NOT NULL DEFAULT 0, par_rate REAL NOT NULL DEFAULT 35,
  submitted_at TEXT);
CREATE TABLE IF NOT EXISTS receipts(
  id INTEGER PRIMARY KEY, trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
  date TEXT NOT NULL, merchant TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT 'meal',
  amount REAL NOT NULL, tip REAL NOT NULL DEFAULT 0, alcohol REAL NOT NULL DEFAULT 0,
  image TEXT, ocr_text TEXT NOT NULL DEFAULT '');
"""


def img_path(fid: str) -> Path:
    """Stored receipt file: a JPEG for photos, the original PDF for PDF receipts."""
    for ext in (".jpg", ".pdf"):
        if (IMG / f"{fid}{ext}").exists():
            return IMG / f"{fid}{ext}"
    return IMG / f"{fid}.jpg"


def drop_img(fid: str) -> None:
    for ext in (".jpg", ".pdf"):
        (IMG / f"{fid}{ext}").unlink(missing_ok=True)


def media_type(p: Path) -> str:
    return "application/pdf" if p.suffix == ".pdf" else "image/jpeg"


def db() -> sqlite3.Connection:
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c


with db() as c:
    c.executescript(SCHEMA)
    have = {r["name"] for r in c.execute("PRAGMA table_info(trips)")}
    rhave = {r["name"] for r in c.execute("PRAGMA table_info(receipts)")}
    if "country" not in rhave:  # country the meal was bought in ('' = the trip's main country)
        c.execute("ALTER TABLE receipts ADD COLUMN country TEXT NOT NULL DEFAULT ''")
    if "extra_countries" not in have:  # JSON: other countries visited, each with its cap and rate
        c.execute("ALTER TABLE trips ADD COLUMN extra_countries TEXT NOT NULL DEFAULT ''")
    if "items" not in rhave:  # itemised group bills: JSON list of {name, qty, price, mine_qty, alcohol}
        c.execute("ALTER TABLE receipts ADD COLUMN items TEXT NOT NULL DEFAULT ''")
        c.execute("ALTER TABLE receipts ADD COLUMN alcohol_tax REAL NOT NULL DEFAULT 0")
    if "tax" not in rhave:  # sales tax / VAT inside the total (05.0110: DS reimburses tax)
        c.execute("ALTER TABLE receipts ADD COLUMN tax REAL NOT NULL DEFAULT 0")
    if "fia" not in have:  # added after v1: FIA abatement (05.0124)
        c.execute("ALTER TABLE trips ADD COLUMN fia INTEGER NOT NULL DEFAULT 0")
        c.execute("ALTER TABLE trips ADD COLUMN fia_abatement REAL NOT NULL DEFAULT 6.83")

app = FastAPI(title="Receipt claims", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def basic_auth(request: Request, call_next):
    h = request.headers.get("authorization", "")
    ok = False
    if h.lower().startswith("basic "):
        try:
            u, _, p = base64.b64decode(h[6:]).decode().partition(":")
            ok = secrets.compare_digest(u, USER) & secrets.compare_digest(p, PASSWORD)
        except Exception:
            ok = False
    if not ok:
        return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="receipts"'})
    resp = await call_next(request)
    if not request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-cache"   # always revalidate, so a rebuilt app shows up on the phone
    return resp


class CountryIn(BaseModel):
    country: str = Field(min_length=1, max_length=60)
    currency: str = Field(min_length=3, max_length=3)
    daily_cap: float = Field(gt=0)
    fx_rate: float = Field(default=0.0, ge=0)      # local currency per 1 GBP (yardstick)


class TripIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    type: str = Field(pattern="^(day|detached|exercise)$")
    country: str = Field(min_length=1, max_length=60)
    currency: str = Field(min_length=3, max_length=3)
    daily_cap: float = Field(gt=0)
    fx_rate: float = Field(default=0.0, ge=0)
    start: str
    end: str
    par_nights: int = Field(default=0, ge=0)
    par_rate: float = Field(default=35.0, ge=0)
    fia: bool = False
    fia_abatement: float = Field(default=6.83, ge=0)
    extra_countries: list[CountryIn] = Field(default_factory=list, max_length=10)


class ItemIn(BaseModel):
    name: str = Field(default="", max_length=80)
    qty: int = Field(default=1, ge=1, le=99)
    price: float = Field(ge=0)            # line price for all `qty` units
    mine_qty: int = Field(default=1, ge=0)
    alcohol: bool = False


class ReceiptIn(BaseModel):
    country: str = Field(default="", max_length=60)
    date: str
    merchant: str = Field(default="", max_length=80)
    category: str = Field(default="meal", pattern="^(meal|accommodation)$")
    amount: float = Field(gt=0)
    tax: float = Field(default=0, ge=0)
    alcohol_tax: float = Field(default=0, ge=0)
    tip: float = Field(default=0, ge=0)
    alcohol: float = Field(default=0, ge=0)
    items: list[ItemIn] = Field(default_factory=list, max_length=60)
    image: str | None = None
    ocr_text: str = Field(default="", max_length=8000)


def _check_items(r: ReceiptIn) -> list[dict]:
    for i in r.items:
        if i.mine_qty > i.qty:
            raise HTTPException(422, f"'{i.name}': more of yours ({i.mine_qty}) than were bought ({i.qty})")
    return [i.model_dump() for i in r.items]


def _iso(s: str, what: str) -> str:
    try:
        return datetime.fromisoformat(s).date().isoformat()
    except ValueError:
        raise HTTPException(422, f"{what} is not a valid date")


def _trip_dict(r) -> dict:
    d = dict(r)
    d["extra_countries"] = json.loads(d["extra_countries"]) if d.get("extra_countries") else []
    return d


def _trip_or_404(c, tid: int) -> dict:
    r = c.execute("SELECT * FROM trips WHERE id=?", (tid,)).fetchone()
    if not r:
        raise HTTPException(404, "Trip not found")
    return _trip_dict(r)


def _extras(t: TripIn) -> str:
    seen = {t.country.strip()}
    out = []
    for x in t.extra_countries:
        if x.country.strip() in seen:
            raise HTTPException(422, f"{x.country} is listed twice")
        seen.add(x.country.strip())
        out.append({**x.model_dump(), "currency": x.currency.upper()})
    return json.dumps(out) if out else ""


def _receipts(c, tid: int) -> list[dict]:
    out = []
    for r in c.execute("SELECT * FROM receipts WHERE trip_id=? ORDER BY date, id", (tid,)):
        d = dict(r)
        d["has_image"] = bool(d["image"])
        d["image_kind"] = ("pdf" if img_path(d["image"]).suffix == ".pdf" else "image") if d["image"] else None
        d["items"] = json.loads(d["items"]) if d["items"] else []
        out.append(d)
    return out


@app.get("/api/trips")
def list_trips():
    with db() as c:
        rows = [_trip_dict(r) for r in c.execute("SELECT * FROM trips ORDER BY start DESC")]
    for t in rows:
        t["purge_on"] = rules.purge_date(t["submitted_at"])
    return rows


@app.post("/api/trips")
def create_trip(t: TripIn):
    s, e = _iso(t.start, "start"), _iso(t.end, "end")
    if e < s:
        raise HTTPException(422, "End is before start")
    with db() as c:
        cur = c.execute(
            "INSERT INTO trips(name,type,country,currency,daily_cap,fx_rate,start,end,par_nights,par_rate,fia,fia_abatement,extra_countries)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (t.name, t.type, t.country, t.currency.upper(), t.daily_cap, t.fx_rate, s, e, t.par_nights, t.par_rate,
             int(t.fia), t.fia_abatement, _extras(t)))
        return {"id": cur.lastrowid}


@app.put("/api/trips/{tid}")
def update_trip(tid: int, t: TripIn):
    s, e = _iso(t.start, "start"), _iso(t.end, "end")
    if e < s:
        raise HTTPException(422, "End is before start")
    with db() as c:
        _trip_or_404(c, tid)
        c.execute("UPDATE trips SET name=?,type=?,country=?,currency=?,daily_cap=?,fx_rate=?,start=?,end=?,"
                  "par_nights=?,par_rate=?,fia=?,fia_abatement=?,extra_countries=? WHERE id=?",
                  (t.name, t.type, t.country, t.currency.upper(), t.daily_cap, t.fx_rate, s, e, t.par_nights,
                   t.par_rate, int(t.fia), t.fia_abatement, _extras(t), tid))
    return {"ok": True}


@app.get("/api/trips/{tid}")
def get_trip(tid: int):
    with db() as c:
        t = _trip_or_404(c, tid)
        rs = _receipts(c, tid)
    t["purge_on"] = rules.purge_date(t["submitted_at"])
    for r in rs:
        r["claimable"] = rules.eligible_meal(r) if r["category"] == "meal" else None
        r["my_share"] = rules.my_share(r)
    return {"trip": t, "receipts": rs, "summary": rules.compute(t, rs)}


@app.delete("/api/trips/{tid}")
def delete_trip(tid: int):
    with db() as c:
        _trip_or_404(c, tid)
        files = [r["image"] for r in c.execute("SELECT image FROM receipts WHERE trip_id=?", (tid,)) if r["image"]]
        c.execute("DELETE FROM trips WHERE id=?", (tid,))
    for f in files:
        drop_img(f)
    return {"ok": True}


class SubmitIn(BaseModel):
    date: str = ""


JSP_API = "https://www.gov.uk/api/content/government/publications/jsp-752-tri-service-regulations-for-expenses-and-allowances"
JSP_PAGE = "https://www.gov.uk/government/publications/jsp-752-tri-service-regulations-for-expenses-and-allowances"
RULES_BASED_ON = "2026-10-01"   # gov.uk publication date of the JSP 752 these rules were built from (v67.1)


JSP_STATE = DATA / "jsp_status.json"   # on the data volume, so it survives rebuilds


def _jsp_state() -> dict:
    try:
        return json.loads(JSP_STATE.read_text())
    except Exception:
        return {}


def _jsp_save(st: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    JSP_STATE.write_text(json.dumps(st))


def _jsp_fetch() -> dict:
    """Ask gov.uk when JSP 752 was last updated; store the answer."""
    with urllib.request.urlopen(urllib.request.Request(JSP_API, headers={"User-Agent": "receipt-claims"}), timeout=10) as r:
        d = json.load(r)
    st = _jsp_state()
    st["latest"] = d["public_updated_at"][:10]
    st["checked_at"] = datetime.now().isoformat(timespec="seconds")
    st["notes"] = [{"date": n["public_timestamp"][:10], "note": n["note"]} for n in d.get("details", {}).get("change_history", [])[:3]]
    _jsp_save(st)
    return st


def _jsp_view(st: dict) -> dict:
    reviewed = st.get("reviewed", RULES_BASED_ON)
    latest = st.get("latest")
    return {"based_on": RULES_BASED_ON, "reviewed": reviewed, "latest": latest, "checked_at": st.get("checked_at"),
            "newer": bool(latest and latest > reviewed), "notes": st.get("notes", []), "url": JSP_PAGE}


@app.get("/api/jsp-check")
def jsp_status():
    """Last stored result (the monthly check keeps it fresh)."""
    return _jsp_view(_jsp_state())


@app.post("/api/jsp-check")
def jsp_check_now():
    try:
        st = _jsp_fetch()
    except Exception:
        raise HTTPException(502, "Could not reach gov.uk. Check the server has internet access.")
    return _jsp_view(st)


@app.post("/api/jsp-check/reviewed")
def jsp_reviewed():
    """I have read the new version and checked the rules: stop the banner."""
    st = _jsp_state()
    if st.get("latest"):
        st["reviewed"] = st["latest"]
        _jsp_save(st)
    return _jsp_view(st)


class SubmitIn(BaseModel):
    date: str = ""


JSP_API = "https://www.gov.uk/api/content/government/publications/jsp-752-tri-service-regulations-for-expenses-and-allowances"
JSP_PAGE = "https://www.gov.uk/government/publications/jsp-752-tri-service-regulations-for-expenses-and-allowances"
RULES_BASED_ON = "2026-10-01"   # gov.uk publication date of the JSP 752 these rules were built from (v67.1)


@app.get("/api/jsp-check")
def jsp_check():
    """Ask gov.uk when JSP 752 was last updated and compare with the version the rules were built from."""
    try:
        with urllib.request.urlopen(urllib.request.Request(JSP_API, headers={"User-Agent": "receipt-claims"}), timeout=10) as r:
            d = json.load(r)
        latest = d["public_updated_at"][:10]
        notes = [{"date": n["public_timestamp"][:10], "note": n["note"]} for n in d.get("details", {}).get("change_history", [])[:3]]
    except Exception:
        raise HTTPException(502, "Could not reach gov.uk. Check the server has internet access.")
    return {"based_on": RULES_BASED_ON, "latest": latest, "newer": latest > RULES_BASED_ON, "notes": notes, "url": JSP_PAGE}


@app.post("/api/trips/{tid}/submit")
def submit_trip(tid: int, body: SubmitIn):
    """Record the date the claim was entered on JPA (starts the 24-month receipt clock). Empty date clears it."""
    d = None
    if body.date:
        try:
            d = datetime.fromisoformat(body.date).date().isoformat()
        except ValueError:
            raise HTTPException(422, "Not a valid date")
    with db() as c:
        _trip_or_404(c, tid)
        c.execute("UPDATE trips SET submitted_at=? WHERE id=?", (d, tid))
        t = _trip_or_404(c, tid)
    return {"submitted_at": t["submitted_at"], "purge_on": rules.purge_date(t["submitted_at"])}


@app.post("/api/scan")
async def scan(file: UploadFile = File(...), trip_id: int | None = None):
    raw = await file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "File too large")
    try:
        img, embedded, kind = ocr.load(raw)
    except Exception:
        raise HTTPException(415, "Not a readable image or PDF")
    fid = uuid.uuid4().hex
    if kind == "pdf":
        (IMG / f"{fid}.pdf").write_bytes(raw)            # keep the original: it is the receipt for audit (04.0303)
    else:
        img.save(IMG / f"{fid}.jpg", "JPEG", quality=85)
    start = end = None
    country = ""
    if trip_id:
        with db() as c:
            t = c.execute("SELECT start, end, country FROM trips WHERE id=?", (trip_id,)).fetchone()
        if t:
            start, end, country = t["start"], t["end"], t["country"]
    result = ocr.read(img, start, end, country, text=embedded)
    result["image"] = fid
    result["kind"] = kind
    return result


@app.get("/api/scan/{fid}")
def scan_image(fid: str):
    if not HEX.match(fid) or not img_path(fid).exists():
        raise HTTPException(404, "No image")
    return FileResponse(img_path(fid), media_type=media_type(img_path(fid)))


@app.post("/api/trips/{tid}/receipts")
def add_receipt(tid: int, r: ReceiptIn):
    if r.image and not HEX.match(r.image):
        raise HTTPException(422, "Bad image id")
    if r.image and not img_path(r.image).exists():
        raise HTTPException(422, "Image not found")
    _iso(r.date, "date")
    items = _check_items(r)
    with db() as c:
        _trip_or_404(c, tid)
        cur = c.execute(
            "INSERT INTO receipts(trip_id,date,merchant,category,amount,tax,alcohol_tax,tip,alcohol,items,image,ocr_text,country)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (tid, r.date[:10], r.merchant, r.category, r.amount, r.tax, r.alcohol_tax, r.tip, r.alcohol,
             json.dumps(items) if items else "", r.image, r.ocr_text, r.country))
        return {"id": cur.lastrowid}


@app.post("/api/receipts/preview")
def preview_receipt(r: ReceiptIn):
    """Live figures for the receipt form, from the same rules the claim uses."""
    d = r.model_dump()
    d["items"] = _check_items(r)
    return {"claimable": rules.eligible_meal(d) if r.category == "meal" else None, "my_share": rules.my_share(d)}


@app.put("/api/receipts/{rid}")
def update_receipt(rid: int, r: ReceiptIn):
    """Edit the figures on a saved receipt. The image and the OCR text stay as they were."""
    _iso(r.date, "date")
    items = _check_items(r)
    with db() as c:
        cur = c.execute(
            "UPDATE receipts SET date=?, merchant=?, category=?, amount=?, tax=?, alcohol_tax=?, tip=?, alcohol=?, items=?, country=? WHERE id=?",
            (r.date[:10], r.merchant, r.category, r.amount, r.tax, r.alcohol_tax, r.tip, r.alcohol,
             json.dumps(items) if items else "", r.country, rid))
        if not cur.rowcount:
            raise HTTPException(404, "Receipt not found")
    return {"ok": True}


@app.delete("/api/receipts/{rid}")
def delete_receipt(rid: int):
    with db() as c:
        row = c.execute("SELECT image FROM receipts WHERE id=?", (rid,)).fetchone()
        if not row:
            raise HTTPException(404, "Receipt not found")
        c.execute("DELETE FROM receipts WHERE id=?", (rid,))
    if row["image"]:
        drop_img(row["image"])
    return {"ok": True}


@app.get("/api/receipts/{rid}/image")
def receipt_image(rid: int):
    with db() as c:
        row = c.execute("SELECT image FROM receipts WHERE id=?", (rid,)).fetchone()
    if not row or not row["image"]:
        raise HTTPException(404, "No image")
    return FileResponse(img_path(row["image"]), media_type=media_type(img_path(row["image"])))


@app.get("/api/trips/{tid}/export")
def export(tid: int):
    """Zip: claim summary + receipt list (CSV) + numbered receipt images."""
    with db() as c:
        t = _trip_or_404(c, tid)
        rs = _receipts(c, tid)
    s = rules.compute(t, rs)

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["JPA option", "Claim type", "Country", "Currency", "Amount (enter in this currency; JPA converts)"])
    for line in s["jpa"]:
        w.writerow([line["jpa_option"], line["type"], line["country"], line["currency"], f"{line['amount']:.2f}"])
    if s["total_local"] is not None:
        w.writerow([])
        w.writerow(["Total", "", "", t["currency"], f"{s['total_local']:.2f}"])
    w.writerow([])
    w.writerow(["Receipt no", "Date", "Country", "Merchant", "Category", "Paid (receipt currency)",
                "Tax inside", "Gratuity inside", "Alcohol (before tax)", "Claimable", "Owed back by others", "Image file"])
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, r in enumerate(rs, 1):
            name = ""
            if r["image"] and img_path(r["image"]).exists():
                src = img_path(r["image"])
                name = f"receipts/{n:02d}_{r['date']}{src.suffix}"
                z.write(src, name)
            w.writerow([n, r["date"], r["country"] or t["country"], r["merchant"], r["category"], f"{r['amount']:.2f}",
                        f"{r['tax']:.2f}", f"{r['tip']:.2f}", f"{r['alcohol']:.2f}",
                        f"{rules.eligible_meal(r):.2f}" if r["category"] == "meal" else f"{r['amount']:.2f}",
                        f"{r['amount'] - rules.my_share(r):.2f}" if rules.my_share(r) is not None else "", name or "NONE - complete JPA F025A"])
        z.writestr("claim.csv", buf.getvalue())
        notes = [f"{t['name']} ({t['type']}), {t['country']}, {t['start']} to {t['end']}",
                 f"Cap: {s['cap_note']} {t['currency']}", "", "Check before you submit:"]
        notes += [f"- {x}" for x in s["warnings"]] or ["- no warnings"]
        notes += ["", "Enter under 'Subsistence Expense' in JPA (JSP 752 05.0101).",
                  "Keep receipts for 24 months from the date you submit (04.0303)."]
        z.writestr("README.txt", "\n".join(notes))
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", t["name"])[:40]
    return Response(zbuf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="claim_{safe}.zip"'})


# --- retention -------------------------------------------------------------

def purge() -> dict:
    """Delete receipts 24 months after their claim was submitted; sweep orphan scans."""
    today = date.today().isoformat()
    removed = 0
    with db() as c:
        for t in c.execute("SELECT id, submitted_at FROM trips WHERE submitted_at IS NOT NULL").fetchall():
            if rules.purge_date(t["submitted_at"]) <= today:
                for r in c.execute("SELECT image FROM receipts WHERE trip_id=?", (t["id"],)).fetchall():
                    if r["image"]:
                        drop_img(r["image"])
                removed += c.execute("DELETE FROM receipts WHERE trip_id=?", (t["id"],)).rowcount
                c.execute("DELETE FROM trips WHERE id=?", (t["id"],))
        used = {r["image"] for r in c.execute("SELECT image FROM receipts WHERE image IS NOT NULL")}
    cutoff = time.time() - 86400
    for f in [*IMG.glob("*.jpg"), *IMG.glob("*.pdf")]:
        if f.stem not in used and f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)
    return {"receipts_removed": removed}


def _daily():
    while True:
        try:
            purge()
        except Exception as e:  # keep the loop alive; log it
            print("purge failed:", e, flush=True)
        try:
            last = _jsp_state().get("checked_at")
            if not last or (datetime.now() - datetime.fromisoformat(last)).days >= 30:
                _jsp_fetch()
        except Exception as e:
            print("JSP 752 check failed:", e, flush=True)
        time.sleep(86400)


threading.Thread(target=_daily, daemon=True).start()

app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")
