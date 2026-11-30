# Design note

## Data model (ER)
```
users(role) ─ audit(user, action, ts)
items(kind raw|pack|fg, unit, reorder, primary_pack) ─1:1─ products(price, hsn, gst_bp, yield, packs_per_carton)
products ─1:n─ bom(item_id, qty per batch)
runs(product, batches, good, damaged, labour, power, status) ─1:n─ run_lines(item, planned, actual, value)
orders ─1:n─ order_lines(product, qty, price) ; orders ─1:1─ invoices ─1:n─ invoice_lines(snapshot: hsn, rate, taxable, cgst, sgst, igst)
invoices ─1:n─ credit_notes ; customers ─1:n─ payments(invoice optional) ; suppliers (named on purchases)
ledger(item, qty, value, ref, note, ts)   <- the single source of truth for every stock movement
```
`ledger.ref` links each movement to its document: `purchase`, `opening`, `adjustment`, `run:N`, `void:run:N`, `invoice:NO`, `creditnote:NO`.

## Stock and BOM consumption
Balances are never stored: `balance = sum(ledger.qty)`, value = `sum(ledger.value)`, so opening + receipts - issues +/- adjustments = closing by construction (verified by a test via `stock_summary`). Quantities are integer milli-units, money integer paise; every rounding is explicit half-up integer maths. Units entered as g/ml are converted to the item's unit on entry (`to_milli`); salesmen may order in cartons, converted with `packs_per_carton`.
A run computes `planned = BOM qty x batches`, then issues the actual quantities. Variance % = (actual - planned) / planned, flagged when |variance| > 3% (`core.TOL`); the same test is applied to yield (good packets vs `yield x batches`). Saving a run posts issue rows for each material and one output row for finished goods carrying the total material cost. Wrong runs are corrected by `void_run`, which posts reversing rows (never deletes) and refuses if the output was already sold.

## Costing and valuation
* **Valuation: weighted average.** On each issue, cost = qty x (running balance value / running balance qty). Chosen because purchases are frequent and mixed-price batches of flour cannot be traced to a packet; it is stable and auditor-friendly. (Flour: (100x42 + 60x45)/160 = Rs 43.125/kg.)
* **Overheads:** labour, gas and power entered per run are allocated 100% to that run's good packets (one product per run, so no cross-product split is needed). They are booked as a value-only finished-goods ledger row, so dispatch COGS includes them.
* **Cost per packet** = (material + overhead) / good packets; margin = selling price - cost. Benchmark: 5,855.00 / 188 = Rs 31.14.

## Sales, tax, audit
Order -> (admin edits qty/price, stock check shown) -> approve (blocked if finished goods are short) -> GST invoice -> dispatch (stock down). Intra-state (customer state = Tamil Nadu) -> CGST+SGST, else IGST; invoice lines snapshot HSN/rate/tax so later master changes never alter a posted invoice. Numbering `INV/<FY>/NNNN`. Posted invoices are never edited or deleted: `cancel_invoice` issues a credit note `CN/<FY>/NNNN`, returns dispatched stock at its original cost and removes the invoice from receivables and GST. Every create/edit/approve/dispatch/payment/void writes `audit(user, action, ts)`; order edits record old -> new values.

## Batches, expiry, FEFO
`ledger.batch/expiry` tag every movement. Production output gets batch `B<run>` and expiry = today + `products.shelf_days`; purchases may carry a batch and expiry. `move_out` issues from batches with the earliest expiry first (items without expiry last) and, for finished goods, skips expired batches, so `saleable()` (used by the stock check) excludes them. Valuation stays weighted-average per item; each FEFO slice is valued at the running average.
## Partial dispatch, returns, credit notes
`invoice_lines.dispatched/returned` track fulfilment; `invoices.dispatched` is 0 none, 2 partial, 1 complete. A return posts a credit note (`kind=return`, per-line GST reversal in `credit_note_lines`) and puts stock back into the batches it left from at its original cost. Receivables, GSTR-3B, HSN and sales reports are net of return credit notes. Cancelling an invoice reverses the remaining net dispatched stock.
## Integrations
Tally: `/export/tally-masters.xml` and `/export/tally-vouchers.xml` (Sales, Receipt, Credit Note; each voucher balances to zero, tested). e-Invoice/e-Way Bill: `core.einvoice_json`, `core.ewaybill_json`, IRN via `mock_irp`. GPS: `visits` table filled by browser geolocation.
