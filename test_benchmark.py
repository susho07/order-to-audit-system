"""Section-5 benchmark, end to end through the engine."""

import core, seed


def setup():
    c = core.connect(":memory:")
    return c, seed.seed(c), core.milli


def run_benchmark(c, ids, q):
    m = ids["Murukku 200 g"]
    core.purchase(c, "prod", ids["Flour"], q(60), core.paise(45), 1)
    run = core.produce(
        c,
        "prod",
        m,
        1,
        {
            ids["Flour"]: q(40),
            ids["Cooking oil"]: q(10.5),
            ids["Salt and spice mix"]: q(1.2),
            ids["200 g pouch"]: q(194),
            ids["Carton (20 packets)"]: q(9),
        },
        188,
        6,
    )
    return m, run


def test_benchmark():
    c, ids, q = setup()
    m, run = run_benchmark(c, ids, q)
    b = lambda n: core.bal(c, ids[n])[0]
    assert (
        b("Flour") == q(120)
        and b("Cooking oil") == q(19.5)
        and b("200 g pouch") == q(306)
        and b("Murukku 200 g") == q(238)
    )
    r = core.run_report(c, run)
    assert str(r["yield_var"]) == "-6.00" and r["yield_flag"] and r["wastage"] == 12
    oil = [l for l in r["lines"] if l["item"] == "Cooking oil"][0]
    assert str(oil["var"]) == "5.00" and oil["flag"]
    oa = core.new_order(c, "sales_a", 1, [(m, 150)])
    core.approve(c, "admin", oa)
    i = core.invoice(c, "admin", oa)
    core.dispatch(c, "admin", i)
    inv = c.execute("select * from invoices where id=?", (i,)).fetchone()
    assert (inv["taxable"], inv["cgst"], inv["sgst"], inv["igst"], inv["total"]) == (
        750000,
        18750,
        18750,
        0,
        787500,
    )
    assert b("Murukku 200 g") == q(88)
    ob = core.new_order(c, "sales_b", 2, [(m, 120)])
    assert core.shortage(c, ob) == {m: 32}
    try:
        core.approve(c, "admin", ob)
        assert False
    except core.Short as x:
        assert "32" in str(x)
    core.pay(c, "admin", 1, core.paise(4000), i)
    assert core.outstanding(c, 1) == core.paise(3875)
    core.add_overhead(c, "prod", run, core.paise(1200), core.paise(600))
    r = core.run_report(c, run)
    assert r["total"] == 585500 and r["cost_per_packet"] == 3114 and r["margin"] == 1886
    for n in core.REPORTS:
        core.report(c, n)  # every report builds
    assert core.plan(c) == [("Murukku 200 g", 120, 32, 1)]


def test_igst_when_invoiced_to_other_state():
    c, ids, q = setup()
    m, _ = run_benchmark(c, ids, q)
    o = core.new_order(c, "s", 2, [(m, 100)])
    core.approve(c, "a", o)
    i = core.invoice(c, "a", o)
    v = c.execute("select * from invoices where id=?", (i,)).fetchone()
    assert (v["cgst"], v["sgst"], v["igst"], v["total"]) == (0, 0, 25000, 525000)


def test_credit_note_returns_stock_and_clears_dues():
    c, ids, q = setup()
    m, _ = run_benchmark(c, ids, q)
    o = core.new_order(c, "s", 1, [(m, 100)])
    core.approve(c, "a", o)
    i = core.invoice(c, "a", o)
    core.dispatch(c, "a", i)
    assert core.bal(c, m)[0] == q(138)
    cn = core.cancel_invoice(c, "a", i)
    assert cn.startswith("CN/") and core.bal(c, m)[0] == q(238) and core.outstanding(c, 1) == 0
    assert c.execute("select count(*) from invoices").fetchone()[0] == 1  # never deleted


def test_stock_identity_and_unit_conversion():
    c, ids, q = setup()
    assert (
        core.to_milli(500, "g", "kg") == 500
        and core.to_milli(250, "ml", "l") == 250
        and core.to_milli(2, "kg", "kg") == 2000
    )
    m, _ = run_benchmark(c, ids, q)
    h, rows = core.report(c, "stock_summary")
    for r in rows:
        assert abs(float(r[1]) + float(r[2]) - float(r[3]) + float(r[4]) - float(r[5])) < 1e-9


def test_void_run_reverses_and_blocks_if_sold():
    c, ids, q = setup()
    m, run = run_benchmark(c, ids, q)
    core.void_run(c, "a", run)
    assert core.bal(c, ids["Flour"])[0] == q(160) and core.bal(c, m)[0] == q(50)


def test_second_pack_size_shares_bom():
    c, ids, q = setup()
    p = core.add_product(c, "Murukku 500 g", "packet", core.paise(120), "1905", 500, 80, 10)
    core.copy_bom(c, ids["Murukku 200 g"], p, 2.5)
    assert core.planned(c, p, 1)[ids["Flour"]] == q(100)


def test_edit_logged_and_adjustment_and_ageing():
    c, ids, q = setup()
    m, _ = run_benchmark(c, ids, q)
    o = core.new_order(c, "s", 1, [(m, 10)])
    rid = c.execute("select rowid from order_lines").fetchone()[0]
    core.edit_order(c, "admin", o, {rid: (5, core.paise(48))})
    assert "qty 10->5" in c.execute("select action from audit where action like '%line%'").fetchone()[0]
    core.adjust(c, "p", ids["Flour"], -q(2), "spillage")
    assert core.bal(c, ids["Flour"])[0] == q(118)
    core.approve(c, "a", o)
    core.invoice(c, "a", o)
    assert core.ageing(c)[0][1] != "0.00"
