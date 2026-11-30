# OrderAudit: order-to-audit prototype (Murukku benchmark)

Built by **Sushovan Bandopadhyay** for the CDI, NIT Tiruchirappalli internship shortlisting task.

**Stack:** Python, Flask, SQLite, ReportLab. Chosen for a one-command run and a schema that is easy to explain; the UI is plain server-rendered mobile-first HTML, so it works on weak networks.

## Features (against section 6)
**Must have:** roles (salesman, admin, production, auditor, owner); product/customer/supplier/raw/BOM master screens; mobile order entry and admin edit/approve with stock check; GST invoice PDF (seller GSTIN, HSN, CGST/SGST/IGST, FY numbering, WhatsApp/email share link); production runs that update raw, packaging and finished-goods stock; planned-vs-actual consumption and yield with flags; stock summary and ledger; sales register and stock report as CSV, Excel and PDF.
**Should have:** purchases with suppliers; payments, outstanding and ageing; cost per packet with overheads; GST summary (GSTR-1 B2B/B2C and HSN tables, GSTR-3B 3.1(a)); variance alerts; owner dashboard.
**Stretch (all built):** offline order capture with auto-sync; batch and expiry tracking with first-expiry-first-out dispatch (expired batches are never sold); reorder levels and low-stock flags; production planning from pending orders; GPS visit check-in log; Tally XML export (ledger masters, sales, receipt and credit-note vouchers); e-invoice IRN and e-way bill JSON (mocked government APIs); Tamil interface for floor staff (switch with the language link, `TA` dictionary in `app.py`).
**Also built:** partial dispatch, partial customer returns with GST-reversing credit notes, invoice cancellation by credit note, run correction by reversal, stock adjustments, date-range filters, audit log with old-to-new values.

## Run
    pip install -r requirements.txt
    python seed.py && python app.py      # http://localhost:5000
    docker compose up --build            # alternative; data kept in a volume
    # hosting: render.yaml (Render blueprint) and Procfile are included; set the repo and deploy
    pytest                               # 14 tests: benchmark, IGST, credit notes, ledger identity, units, void, BOM copy, FEFO, expiry, partial dispatch, returns, e-invoice, Tally, visits, input validation
Logins (password `demo123`): `sales_a`, `sales_b`, `admin`, `prod`, `auditor` (read-only), `owner`.
Stack: Python/Flask/SQLite/ReportLab/openpyxl. Chosen for a one-command run, a schema simple enough to explain live, and server-rendered mobile-first HTML that works on weak networks. See `DESIGN.md`; demo walkthrough in `DEMO_SCRIPT.md`.

## Benchmark (all asserted in `test_benchmark.py`)
| Check | Result |
|---|---|
| Flour / oil / pouches closing | 120 kg / 19.5 L / 306 |
| FG after run / after Retailer A dispatch | 238 / 88 |
| Yield variance / oil variance | -6.00% flagged / +5.00% flagged |
| Retailer A invoice | 7,500 + 187.50 + 187.50 = 7,875 |
| Retailer A outstanding | 3,875 |
| Distributor B | short by 32, invoice blocked (IGST would apply) |
| **Cost per packet** | **Rs 31.14** = (1725 flour + 1470 oil + 240 spice + 485 pouches + 135 cartons + 1800 overhead) / 188; margin Rs 18.86 |

Differences: flour is issued at the blended Rs 43.125 (weighted average), not 42 or 45. Pouch variance is exactly -3.00% (194 vs 200), so it is not flagged (rule: beyond 3%). Cartons -10% flagged.

## Assumptions
Opening finished goods valued at Rs 30/packet (not given). Primary pouch consumption = good + damaged unless entered. One product per run. Stock check at approval looks at current finished goods (no reservation across other pending orders). Overheads go 100% to the run's good output.

## Notes
If you used an earlier build, delete `factory.db` and re-run `python seed.py` (the schema gained batch/expiry columns). Translations are a first draft and should be checked by a native Tamil speaker. e-Invoice and e-Way Bill are mocks: payload shapes follow the NIC schemas, IRN is a real SHA-256 of GSTIN+FY+type+number, nothing is sent to the government.

## Known gaps
No hosted URL yet (deploy via `render.yaml`; I could not publish one for you) and the demo video must be recorded by you (`DEMO_SCRIPT.md`). Stock check at approval does not reserve stock across other pending orders. One product line per invoice line (no duplicate lines per product). e-Invoice/e-Way Bill/Tally files are not validated against the live portals or Tally.

## Deploy
**Test logins** (password `demo123`): `sales_a`, `sales_b` (salesman), `admin`, `prod` (production), `auditor` (read-only), `owner`. Demo data only; never load real data.

**Render (hosted link):** push this repo to GitHub, then Render -> New -> Blueprint -> select the repo. `render.yaml` sets a persistent disk and a generated `SECRET`. Paste the resulting URL here: `<your-live-link>`.

**Docker:** `docker compose up --build`, then open http://localhost:5000 (set `SECRET` in `docker-compose.yml`).

**Local:** `pip install -r requirements.txt && python seed.py && python app.py`. If `SECRET` is not set, a random key is generated once and stored in `.secret_key` beside the database (git-ignored).

**Push to GitHub:**

    git remote add origin https://github.com/<your-username>/<repo-name>.git
    git branch -M main && git push -u origin main
