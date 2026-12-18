# Receipt claims

A self-hosted web app for food and subsistence claims under JSP 752. Scan or upload a receipt, check what is claimable, see what to enter on JPA, and export a claim pack. Receipts are kept for 24 months from the date you enter the claim on JPA, then deleted.

It runs in one Docker container and works on a phone browser.

**It does not submit anything to JPA.** It tells you what to enter. You confirm every figure.

Rules source: JSP 752 v67.1 (Oct 2026), Ch 5 Sect 1 (Subsistence), Ch 3 Sect 1 (rates), 04.0303 (receipts and audit). See [PLAN.md](PLAN.md) for the rule table with paragraph references.

## What it does

- Reads a receipt from the camera, an image upload or a PDF (Tesseract OCR). It picks out the date, merchant, total, tax, tip and alcohol, and you can correct anything.
- Group bills: every item gets "how many were yours" and "alcohol?". Your share of tax and tip follows your items. The app shows what the others owe you.
- Trips: day trip, detached duty or exercise, UK or overseas. You enter the daily cap your unit gives you.
- More than one country on a trip. Each receipt has its own country. Two countries on the same day use the higher cap in one currency (05.0113).
- FIA: JPA takes the FIA food element off itself. The app warns when a day would be zero or negative, which JPA rejects.
- Shows the lines to enter on JPA, with country and receipt currency. No currency conversion is needed.
- Records the date you entered the claim on JPA, which starts the 24 month retention clock.
- Exports a claim pack (zip): `claim.csv`, `README.txt` and the receipt images.
- Checks gov.uk monthly for a new version of JSP 752 and shows a banner if one is published.

## Requirements

- Docker (Docker Desktop on Windows or Mac, or Docker Engine with the compose plugin on Linux)
- Git

## Install and run

1. Get the code.

   ```
   git clone https://github.com/csquirrel84/receipt_claims.git
   cd receipt_claims
   ```

2. Create a file called `.env` in the project folder with a login:

   ```
   APP_USER=yourname
   APP_PASSWORD=choose-a-long-password
   ```

   `APP_PASSWORD` is required. The app will not start without it. `APP_USER` is optional. `.env` is ignored by git and Docker, so it is never committed or copied into the image.

3. Build and start it.

   ```
   docker compose up -d --build
   ```

4. Open `http://localhost:8080` and sign in with the user and password from `.env`.

To stop it: `docker compose down`. To update after pulling new code: `docker compose up -d --build`.

## Using it from your phone

The phone must reach the machine running Docker.

1. Find the machine's address on your network (for example `http://192.168.1.50:8080`), or its Tailscale address if you use Tailscale.
2. Open that address in the phone browser and sign in.
3. If Windows Firewall asks, allow port 8080 on private networks only.

Taking a photo works over plain HTTP. Installing it to the home screen as an app needs HTTPS, which comes with putting it behind a reverse proxy.

## How to use it

1. **New trip.** Enter the name, type, country (search the list; the currency fills in), the dates you left and returned, and the daily cap from your unit. Set FIA if you receive it. Add "Other countries on this trip" if you will claim in more than one country, each with its cap and the yardstick rate (£1 = how many of that currency).
2. **Add receipts.** Open the trip, then Take photo, Upload receipt or Add by hand. Check the date, total, tax and tip. Tick **Yours?** (or enter how many were yours) for each item, and tick **Alcohol?** for drinks. Change the country on a receipt if it differs from the trip's main country. Press Save.
3. **Check.** The trip page shows the claim, the lines to enter on JPA and any warnings. The Check card at the bottom lists what to look at before you submit.
4. **Save trip** keeps your work as you go. **Download claim pack** gives you the zip.
5. **Enter it on JPA** under "Subsistence Expense", with the country, in the receipt currency.
6. **Date entered on JPA.** Enter the date you submitted the claim and press Save date. Receipts are deleted 24 months after that date.

Receipts for a trip with no JPA date are never deleted.

## Where the data is kept

Everything is in the Docker volume `receipt-claims_receipts-data`, mounted at `/data` in the container:

- `receipts.db` is the database (SQLite)
- `receipts/` holds the receipt images and PDFs
- `jsp_status.json` holds the JSP 752 check result

The volume survives rebuilds and `docker compose down`. It is deleted by `docker compose down -v` or `docker volume rm`.

**There is no built-in backup.** To copy the data out:

```
docker run --rm -v receipt-claims_receipts-data:/data -v "$PWD":/backup alpine tar czf /backup/receipts-backup.tgz -C /data .
```

To restore, extract the archive back into an empty volume the same way.

## Retention

The app checks at start-up and once a day. It deletes the receipts of any trip whose JPA date is more than 24 months old (JSP 752 04.0303). Scans that were never attached to a receipt are removed after 24 hours.

## JSP 752 update check

The app asks gov.uk once a month when JSP 752 was last published and compares it with the version the rules were built from (`RULES_BASED_ON` in `app/main.py`). If gov.uk has a newer one, the trip list shows a banner with the change notes. Read what changed and update `app/rules.py` if needed. Then press **I have reviewed it** to clear the banner. **Check now** runs it straight away. The container needs internet access for this.

## Run the tests

The tests do not need Docker or Tesseract.

```
pip install -r requirements.txt pytest
python -m pytest
```

## Security notes

- The app uses HTTP Basic auth with one user. It has no HTTPS of its own. Do not expose it to the internet as it is. Put it behind a reverse proxy with HTTPS first, or use a VPN such as Tailscale.
- The OCR text comes from your receipts and is treated as untrusted. The pages build their content with `textContent`, never `innerHTML`.
- Receipts can contain personal data. Keep the volume and any backups somewhere private.

## Project layout

```
app/main.py        API, database, retention, JSP check
app/rules.py       claim rules and calculations
app/ocr.py         receipt reading
app/static/        web app (HTML, JS, manifest)
tests/             unit tests
PLAN.md            scope and the rules table
```

## Limits

- Food and subsistence only.
- Overseas and exercise caps are not in JSP 752. Your unit gives them to you, and you enter them per trip.
- Receipts that are not itemised or are unreadable need a manual check. The app warns about them.
- Single user.
