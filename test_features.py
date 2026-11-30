"""Batch/expiry FEFO, partial dispatch, returns, e-invoice, Tally, visits."""

import json, xml.etree.ElementTree as ET
import core, seed
from test_benchmark import setup, run_benchmark


def order(c, m, cust, qty):
    o = core.new_order(c, "s", cust, [(m, qty)])
    core.approve(c, "a", o)
    return core.invoice(c, "a", o)


def test_fefo_takes_earliest_expiry_first():
    c, ids, q = setup()
    m, _ = run_benchmark(c, ids, q)
    assert [(b["batch"], b["q"]) for b in core.batches(c, m)] == [
        ("OPEN-FG", q(50)),
        ("B0001", q(188)),
    ]  # opening expires first
    core.dispatch(c, "a", order(c, m, 1, 150))
    assert [(b["batch"], b["q"]) for b in core.batches(c, m)] == [("B0001", q(88))]


def test_expired_stock_is_not_saleable():
    c, ids, q = setup()
    m, _ = run_benchmark(c, ids, q)
    core.move_in(c, m, q(10), 0, "x", "", "OLD", "2020-01-01")
    assert core.saleable(c, m) == core.bal(c, m)[0] - q(10) and any(
        "EXPIRED" in x for x in core.dashboard(c)["expiry"]
    )
    assert any(r[1] == "OLD" and r[4] == "EXPIRED" for r in core.report(c, "batch_stock")[1])


def test_partial_dispatch_then_return_with_gst_reversal():
    c, ids, q = setup()
    m, _ = run_benchmark(c, ids, q)
    i = order(c, m, 1, 100)
    core.dispatch(c, "a", i, {m: 60})
    assert core.bal(c, m)[0] == q(178) and c.execute("select dispatched from invoices").fetchone()[0] == 2
    core.dispatch(c, "a", i)
    assert core.bal(c, m)[0] == q(138) and c.execute("select dispatched from invoices").fetchone()[0] == 1
    cn = core.sales_return(c, "a", i, {m: 10}, "damaged")
    assert core.bal(c, m)[0] == q(148)
    n = c.execute("select * from credit_notes where no=?", (cn,)).fetchone()
    assert (n["taxable"], n["cgst"], n["sgst"], n["amount"]) == (50000, 1250, 1250, 52500)
    assert core.outstanding(c, 1) == 525000 - 52500
    try:
        core.sales_return(c, "a", i, {m: 91})
        assert False
    except core.Short:
        pass
    assert (
        core.report(c, "gst3b")[1][0][1] == "4,500.00" and core.report(c, "sales_product")[1][0][1] == 90
    )  # net of return
    core.cancel_invoice(c, "a", i)
    assert core.bal(c, m)[0] == q(238)  # net dispatched (90) goes back


def test_einvoice_irn_and_eway_bill():
    c, ids, q = setup()
    m, _ = run_benchmark(c, ids, q)
    i = order(c, m, 1, 150)
    irn = core.mock_irp(c, "a", i)
    assert len(irn) == 64 and core.mock_irp.__name__ and json.dumps(core.einvoice_json(c, i))
    j = core.einvoice_json(c, i)
    assert (
        j["ValDtls"]["TotInvVal"] == 7875.0
        and j["SellerDtls"]["Stcd"] == "33"
        and j["DocDtls"]["Typ"] == "INV"
    )
    e = core.ewaybill_json(c, i, "TN45AB1234", 12)
    assert e["vehicleNo"] == "TN45AB1234" and e["_required_by_value"] is False and e["toStateCode"] == 33
    try:
        core.mock_irp(c, "a", i)
        assert False
    except core.Short:
        pass


def test_tally_xml_is_well_formed_and_balanced():
    c, ids, q = setup()
    m, _ = run_benchmark(c, ids, q)
    i = order(c, m, 1, 150)
    core.pay(c, "a", 1, 400000, i)
    ET.fromstring(core.tally_masters(c))
    root = ET.fromstring(core.tally_vouchers(c))
    for v in root.iter("VOUCHER"):
        assert abs(sum(float(a.text) for a in v.iter("AMOUNT"))) < 1e-9  # every voucher balances to zero
    assert len(list(root.iter("VOUCHER"))) == 2


def test_visit_log_and_reports():
    c, ids, q = setup()
    core.visit(c, "sales_a", 1, "10.80", "78.68", "stock check")
    assert core.report(c, "visits")[1][0][1] == "sales_a"
    for n in core.REPORTS:
        core.report(c, n)


def _rejects(fn, *a):
    try:
        fn(*a)
        return False
    except core.Short:
        return True


def test_bad_input_is_rejected_and_never_corrupts_stock():
    c, ids, q = setup()
    m, _ = run_benchmark(c, ids, q)
    flour = core.bal(c, ids["Flour"])
    assert (
        _rejects(core.new_order, c, "s", 1, [])
        and _rejects(core.new_order, c, "s", 1, [(m, -5)])
        and _rejects(core.new_order, c, "s", 999, [(m, 1)])
    )
    assert _rejects(core.purchase, c, "p", ids["Flour"], q(-5), core.paise(45)) and _rejects(
        core.purchase, c, "p", ids["Flour"], 0, core.paise(45)
    )
    assert _rejects(core.pay, c, "a", 1, -100) and _rejects(core.pay, c, "a", 999, 100)
    assert _rejects(core.produce, c, "p", m, 1, {ids["Flour"]: q(-40)}, 5) and _rejects(
        core.produce, c, "p", m, 1, {ids["Flour"]: q(1)}, 0
    )
    assert (
        _rejects(core.invoice, c, "a", 999)
        and _rejects(core.dispatch, c, "a", 999)
        and _rejects(core.void_run, c, "a", 999)
        and _rejects(core.cancel_invoice, c, "a", 999)
    )
    assert core.bal(c, ids["Flour"]) == flour  # nothing above changed stock
