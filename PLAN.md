# Receipt claims (working name)

Scans food/subsistence receipts, tells you what to claim and under which JPA entry, keeps receipts 24 months after you submit the claim, exports a claim pack.

Source rules: JSP 752 v67.1 (Oct 26), Ch 5 Sect 1 (Subsistence), Ch 3 Sect 1 (UK rates), 04.0303 (audit/receipts).

## Scope (v1)
Food and subsistence only. Three trip types: day trip, detached duty, exercise. UK and overseas.

## Rules the app applies (all from JSP 752)
| Rule | Ref |
|---|---|
| JPA entry is "Subsistence Expense" | 05.0101 |
| DS needs more than 5 hours away | 05.0110 |
| DS is actual receipted cost up to the cap; no alcohol | 05.0110, 05.0119 |
| Cap is per trip typed in by the user (unit gives overseas/exercise rates) | 05.0174d |
| 2+ nights away: DS may be aggregated over the trip, single country only | 05.0110 |
| Sales tax/VAT and gratuity are reimbursed with the meal; tax and tip on alcohol come off pro rata | 05.0110, 05.0119 |
| Gratuity claimable up to 20% of the bill (incl. tax), still inside the cap | 05.0111 |
| NS via Amex GBT: B&B actuals, outside the DS cap | 05.0108a |
| PAR is a flat rate per 24h, no DS for those periods | 05.0108b |
| Multi-country in 24h: highest cap of the countries visited | 05.0113 |
| Keep receipts 24 months from claim submission; itemised only; lost = JPA F025A | 04.0303 |
| In receipt of FIA: JPA abates the claim itself (FIA food element, first 10 days away only), so the app shows the pre-FIA figure, warns when a day is not more than the 6.83 food element (JPA rejects zero/negative), and adds a note | 05.0124, 05.0508d, 05.0509b |
| Food provided free (hospitality, working environment) is not claimable | 05.0110 |

The app warns, it never decides. The user confirms every figure.

## Data model
- trips: name, type (day/detached/exercise), country, currency, daily_cap, start, end, par_nights, par_rate, submitted_at
- receipts: trip_id, date, merchant, category (meal/accommodation), amount (total paid), tip, alcohol, image file, ocr text

## Retention
Purge runs at start-up and daily. A receipt is deleted 24 months after its trip's submitted_at. Unsubmitted trips are never purged.

## Stack
FastAPI + SQLite + Tesseract OCR in one container. Plain HTML/JS web app with a manifest so it installs on the phone. Basic auth. Data in the `data` volume.

## Not in v1
Submitting to JPA (not possible), non-food claims, multi-user, HTTPS. HTTPS comes with the Proxmox move (reverse proxy), which is also what makes phone install work properly.

## Moving to Proxmox later
Same image, same volume. Push to the registry on the management box, run as an LXC with Docker or a VM, put it behind the existing HAProxy.
