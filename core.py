"""Core engine: ledger-based stock, BOM production, costing, GST, orders, credit notes, reports.
Quantities are integer milli-units, money is integer paise. No floats anywhere in stock/money maths."""

import sqlite3, os
from datetime import datetime, date, timedelta
import hashlib
from decimal import Decimal as D, ROUND_HALF_UP

DB = os.environ.get("DB", "factory.db")
SELLER = dict(
    name="Sri Murugan Snacks Pvt Ltd (demo)",
    gstin="33ABCDE1234F1Z5",
    state="Tamil Nadu",
    addr="Tiruchirappalli, Tamil Nadu",
)
TOL = D("3")  # variance tolerance, percent
UNIT = {("g", "kg"): D("0.001"), ("ml", "l"): D("0.001")}  # (from, to-item-unit) factors; same-unit is 1

SCHEMA = """
create table if not exists users(id integer primary key,username text unique,pw text,role text);
create table if not exists items(id integer primary key,name text unique,kind text,unit text,reorder integer default 0,primary_pack integer default 0);
create table if not exists products(item_id integer primary key,price integer,hsn text,gst_bp integer,yield integer,packs_per_carton integer default 1,shelf_days integer default 90);
create table if not exists bom(product_id integer,item_id integer,qty integer);
create table if not exists customers(id integer primary key,name text unique,gstin text,state text);
create table if not exists suppliers(id integer primary key,name text unique,gstin text,phone text);
create table if not exists ledger(id integer primary key,item_id integer,qty integer,value integer,ref text,note text,ts text,batch text default '',expiry text default '');
create table if not exists runs(id integer primary key,product_id integer,batches integer,good integer,damaged integer,labour integer default 0,power integer default 0,status text default 'posted',user text,ts text);
create table if not exists run_lines(run_id integer,item_id integer,planned integer,actual integer,value integer);
create table if not exists orders(id integer primary key,salesman text,customer_id integer,status text,ts text);
create table if not exists order_lines(order_id integer,product_id integer,qty integer,price integer);
create table if not exists invoices(id integer primary key,no text unique,order_id integer,customer_id integer,taxable integer,cgst integer,sgst integer,igst integer,total integer,dispatched integer default 0,status text default 'posted',ts text,irn text,ack_no text,ack_dt text);
create table if not exists invoice_lines(invoice_id integer,product_id integer,hsn text,qty integer,price integer,rate_bp integer,taxable integer,cgst integer,sgst integer,igst integer,dispatched integer default 0,returned integer default 0);
create table if not exists credit_notes(id integer primary key,no text unique,invoice_id integer,amount integer,reason text,ts text,kind text default 'cancel',taxable integer default 0,cgst integer default 0,sgst integer default 0,igst integer default 0);
create table if not exists credit_note_lines(cn_id integer,product_id integer,hsn text,qty integer,rate_bp integer,taxable integer,cgst integer,sgst integer,igst integer);
create table if not exists payments(id integer primary key,customer_id integer,invoice_id integer,amount integer,ts text);
create table if not exists visits(id integer primary key,salesman text,customer_id integer,lat text,lon text,note text,ts text);
create table if not exists audit(id integer primary key,user text,action text,ts text);
"""


class Short(Exception):
    pass


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def milli(x):
    return int((D(str(x)) * 1000).to_integral_value(ROUND_HALF_UP))


def paise(x):
    return int((D(str(x or 0)) * 100).to_integral_value(ROUND_HALF_UP))


def to_milli(qty, frm, to):
    """Convert qty given in unit `frm` into milli-units of item unit `to` (g->kg, ml->l)."""
    f = D(1) if frm == to else UNIT[(frm, to)]
    return int((D(str(qty)) * f * 1000).to_integral_value(ROUND_HALF_UP))


def compat_units(unit):
    return [unit] + [a for (a, b) in UNIT if b == unit]


def rupees(p):
    return f"{D(p) / 100:,.2f}"


def units(q):
    return f"{D(q) / 1000:.3f}".rstrip("0").rstrip(".")


def fy(d=None):
    d = d or datetime.now()
    y = d.year if d.month >= 4 else d.year - 1
    return f"{y}-{str(y + 1)[2:]}"


def connect(path=None):
    c = sqlite3.connect(path or DB, timeout=15)
    c.row_factory = sqlite3.Row
    if (path or DB) != ":memory:":
        c.execute("pragma journal_mode=wal")
    c.executescript(SCHEMA)
    return c


def need_row(c, sql, params, what):
    r = c.execute(sql, params).fetchone()
    if r is None:
        raise Short(f"{what} not found")
    return r


def log(c, user, action):
    c.execute("insert into audit values(null,?,?,?)", (user, action, now()))


def name(c, item):
    return c.execute("select name from items where id=?", (item,)).fetchone()[0]


# ---------- masters ----------
def add_item(c, nm, kind, unit, reorder=0, primary_pack=0):
    return c.execute(
        "insert into items(name,kind,unit,reorder,primary_pack) values(?,?,?,?,?)",
        (nm, kind, unit, reorder, primary_pack),
    ).lastrowid


def add_product(c, nm, unit, price, hsn, gst_bp, yield_, ppc=1, shelf=90):
    i = add_item(c, nm, "fg", unit)
    c.execute("insert into products values(?,?,?,?,?,?,?)", (i, price, hsn, gst_bp, yield_, ppc, shelf))
    return i


def set_bom_text(c, product, text):
    """Lines 'Item name,qty,unit' -> BOM per batch (units converted to the item's own unit)."""
    rows = []
    for ln in filter(None, (x.strip() for x in text.splitlines())):
        n, q, u = [p.strip() for p in ln.split(",")]
        it = c.execute("select id,unit from items where name=?", (n,)).fetchone()
        if not it:
            raise ValueError(f"Unknown item {n}")
        rows.append((product, it["id"], to_milli(q, u, it["unit"])))
    c.execute("delete from bom where product_id=?", (product,))
    c.executemany("insert into bom values(?,?,?)", rows)


def copy_bom(c, src, dst, scale=1):
    """Share a BOM with another pack size: every quantity multiplied by scale (e.g. 2.5 for 500 g from 200 g)."""
    for r in c.execute("select * from bom where product_id=?", (src,)).fetchall():
        c.execute(
            "insert into bom values(?,?,?)",
            (dst, r["item_id"], int((D(r["qty"]) * D(str(scale))).to_integral_value(ROUND_HALF_UP))),
        )


# ---------- ledger (batch + expiry aware, FEFO issue) ----------
def bal(c, item, upto=None):
    s, p = "select coalesce(sum(qty),0) q,coalesce(sum(value),0) v from ledger where item_id=?", [item]
    if upto:
        s += " and date(ts)<=?"
        p.append(upto)
    r = c.execute(s, p).fetchone()
    return r["q"], r["v"]


def move_in(c, item, qty, value, ref, note="", batch="", expiry=""):
    c.execute(
        "insert into ledger(item_id,qty,value,ref,note,ts,batch,expiry) values(?,?,?,?,?,?,?,?)",
        (item, qty, value, ref, note, now(), batch or "", expiry or ""),
    )


def batches(c, item, saleable_only=False):
    """Batches with stock, earliest expiry first (no expiry last). Expired batches are excluded when saleable_only."""
    rows = c.execute(
        "select batch,expiry,sum(qty) q from ledger where item_id=? group by batch,expiry having sum(qty)>0 order by (expiry=''),expiry,min(id)",
        (item,),
    ).fetchall()
    today = date.today().isoformat()
    return [r for r in rows if not (saleable_only and r["expiry"] and r["expiry"] < today)]


def saleable(c, item):
    return sum(r["q"] for r in batches(c, item, True))


def move_out(c, item, qty, ref, note=""):
    """Issue FEFO (first-expiry-first-out) at weighted-average cost; finished goods never issue from expired batches. Returns value (paise)."""
    if qty <= 0:
        return 0
    fg = c.execute("select kind from items where id=?", (item,)).fetchone()[0] == "fg"
    avail = saleable(c, item) if fg else bal(c, item)[0]
    if qty > avail:
        raise Short(f"{name(c, item)}: need {units(qty)}, have {units(avail)}")
    total, need = 0, qty
    for b in batches(c, item, fg):
        take = min(need, b["q"])
        bq, bv = bal(c, item)
        val = (2 * bv * take + bq) // (2 * bq)
        c.execute(
            "insert into ledger(item_id,qty,value,ref,note,ts,batch,expiry) values(?,?,?,?,?,?,?,?)",
            (item, -take, -val, ref, note, now(), b["batch"], b["expiry"]),
        )
        total += val
        need -= take
        if need == 0:
            break
    return total


def opening(c, item, qty, value, batch="", expiry=""):
    move_in(c, item, qty, value, "opening", "opening balance", batch, expiry)


def purchase(c, user, item, qty, rate, supplier=None, batch="", expiry=""):
    need_row(c, "select 1 from items where id=?", (item,), "Item")
    if qty <= 0 or rate < 0:
        raise Short("Purchase quantity must be positive and rate cannot be negative")
    sup = c.execute("select name from suppliers where id=?", (supplier,)).fetchone() if supplier else None
    move_in(c, item, qty, (qty * rate + 500) // 1000, "purchase", sup[0] if sup else "", batch, expiry)
    log(c, user, f"purchase {name(c, item)} {units(qty)}")
    c.commit()


def adjust(c, user, item, qty, reason):
    """Stock adjustment (+/-) at current average cost, with reason."""
    need_row(c, "select 1 from items where id=?", (item,), "Item")
    if qty == 0:
        raise Short("Adjustment quantity cannot be zero")
    if qty >= 0:
        bq, bv = bal(c, item)
        move_in(c, item, qty, (bv * qty // bq) if bq else 0, "adjustment", reason)
    else:
        move_out(c, item, -qty, "adjustment", reason)
    log(c, user, f"adjust {name(c, item)} {units(qty)} ({reason})")
    c.commit()


# ---------- production ----------
def planned(c, product, batches):
    return {
        r["item_id"]: r["qty"] * batches
        for r in c.execute("select * from bom where product_id=?", (product,))
    }


def produce(c, user, product, batches, actual, good, damaged=0):
    """actual: {item_id: milli qty issued}. Issues materials, adds finished goods at full material cost."""
    need_row(c, "select 1 from products where item_id=?", (product,), "Product")
    if batches < 1 or good < 1 or damaged < 0:
        raise Short("Batches and good packets must be at least 1; damaged cannot be negative")
    for it, q in actual.items():
        need_row(c, "select 1 from items where id=?", (it,), "Item")
        if q < 0:
            raise Short("Consumed quantity cannot be negative")
    plan = planned(c, product, batches)
    run = c.execute(
        "insert into runs(product_id,batches,good,damaged,user,ts) values(?,?,?,?,?,?)",
        (product, batches, good, damaged, user, now()),
    ).lastrowid
    total = 0
    for item, qty in actual.items():
        v = move_out(c, item, qty, f"run:{run}", "production issue")
        c.execute("insert into run_lines values(?,?,?,?,?)", (run, item, plan.get(item, 0), qty, v))
        total += v
    exp = (
        date.today()
        + timedelta(
            days=c.execute("select shelf_days from products where item_id=?", (product,)).fetchone()[0]
        )
    ).isoformat()
    move_in(c, product, good * 1000, total, f"run:{run}", "production output", f"B{run:04d}", exp)
    log(c, user, f"production run {run} created")
    c.commit()
    return run


def add_overhead(c, user, run, labour, power):
    """Overheads allocated wholly to the run's good output; booked as a value-only FG ledger adjustment."""
    r = c.execute("select product_id from runs where id=? and status='posted'", (run,)).fetchone()
    if not r:
        raise Short("Run not found or void")
    if labour < 0 or power < 0:
        raise Short("Overheads cannot be negative")
    c.execute("update runs set labour=labour+?,power=power+? where id=?", (labour, power, run))
    o = c.execute(
        "select batch,expiry from ledger where ref=? and note='production output'", (f"run:{run}",)
    ).fetchone()
    move_in(
        c, r["product_id"], 0, labour + power, f"run:{run}", "overhead allocation", o["batch"], o["expiry"]
    )
    log(c, user, f"overhead run {run}: labour {labour} power {power}")
    c.commit()


def void_run(c, user, run):
    """Correct a wrong run: post reversing ledger rows (never delete), then re-enter."""
    if need_row(c, "select status from runs where id=?", (run,), "Production run")["status"] != "posted":
        raise Short("Already void")
    rows = c.execute("select * from ledger where ref=?", (f"run:{run}",)).fetchall()
    for r in rows:
        if bal(c, r["item_id"])[0] - r["qty"] < 0:
            raise Short(f"Cannot void: {name(c, r['item_id'])} already used/sold")
    for r in rows:
        move_in(
            c,
            r["item_id"],
            -r["qty"],
            -r["value"],
            f"void:run:{run}",
            "run reversed",
            r["batch"],
            r["expiry"],
        )
    c.execute("update runs set status='void' where id=?", (run,))
    log(c, user, f"production run {run} voided")
    c.commit()


def pct(actual, plan):
    return (D(actual - plan) * 100 / D(plan)).quantize(D("0.01")) if plan else D(0)


def run_report(c, run):
    r = c.execute(
        "select r.*,i.name pname,p.price,p.yield from runs r join items i on i.id=r.product_id join products p on p.item_id=r.product_id where r.id=?",
        (run,),
    ).fetchone()
    exp = r["yield"] * r["batches"]
    lines, mat = [], 0
    for l in c.execute(
        "select l.*,i.name,i.unit from run_lines l join items i on i.id=l.item_id where run_id=?", (run,)
    ):
        v = pct(l["actual"], l["planned"])
        mat += l["value"]
        lines.append(
            dict(
                item=l["name"],
                unit=l["unit"],
                planned=l["planned"],
                actual=l["actual"],
                var=v,
                flag=abs(v) > TOL,
                value=l["value"],
            )
        )
    yv = pct(r["good"], exp)
    total = mat + r["labour"] + r["power"]
    cpp = (2 * total + r["good"]) // (2 * r["good"]) if r["good"] else 0
    return dict(
        id=run,
        product=r["pname"],
        status=r["status"],
        lines=lines,
        expected=exp,
        good=r["good"],
        damaged=r["damaged"],
        yield_var=yv,
        yield_flag=abs(yv) > TOL,
        material=mat,
        overhead=r["labour"] + r["power"],
        total=total,
        cost_per_packet=cpp,
        margin=r["price"] - cpp,
        wastage=exp - r["good"],
    )


# ---------- sales ----------
def new_order(c, salesman, customer, lines):
    need_row(c, "select 1 from customers where id=?", (customer,), "Customer")
    if any(q < 0 for _, q in lines):
        raise Short("Quantities cannot be negative")
    lines = [(p, q) for p, q in lines if q > 0]
    if not lines:
        raise Short("Add a quantity for at least one product")
    for p, _ in lines:
        need_row(c, "select 1 from products where item_id=?", (p,), "Product")
    oid = c.execute(
        "insert into orders values(null,?,?,'submitted',?)", (salesman, customer, now())
    ).lastrowid
    for pid, qty in lines:
        if qty > 0:
            c.execute(
                "insert into order_lines values(?,?,?,(select price from products where item_id=?))",
                (oid, pid, qty, pid),
            )
    log(c, salesman, f"order {oid} submitted")
    c.commit()
    return oid


def edit_order(c, user, order, edits):
    """edits {rowid:(qty,price_paise)}; only while submitted. Old values logged."""
    if need_row(c, "select status from orders where id=?", (order,), "Order")["status"] != "submitted":
        raise Short("Only submitted orders can be edited")
    if any(q < 0 or p < 0 for q, p in edits.values()):
        raise Short("Quantity and price cannot be negative")
    for rid, (q, p) in edits.items():
        o = c.execute("select qty,price from order_lines where rowid=?", (rid,)).fetchone()
        if (o["qty"], o["price"]) != (q, p):
            log(
                c,
                user,
                f"order {order} line {rid}: qty {o['qty']}->{q}, price {rupees(o['price'])}->{rupees(p)}",
            )
            c.execute(
                (
                    "delete from order_lines where rowid=?"
                    if q == 0
                    else "update order_lines set qty=?,price=? where rowid=?"
                ),
                (rid,) if q == 0 else (q, p, rid),
            )
    c.commit()


def shortage(c, order):
    out = {}
    for l in c.execute(
        "select product_id,sum(qty) q from order_lines where order_id=? group by product_id", (order,)
    ):
        have = saleable(c, l["product_id"]) // 1000
        if l["q"] > have:
            out[l["product_id"]] = l["q"] - have
    return out


def _short_msg(c, sh):
    return "Insufficient stock, short by " + ", ".join(f"{name(c, k)}: {v} packets" for k, v in sh.items())


def approve(c, user, order):
    need_row(c, "select 1 from orders where id=?", (order,), "Order")
    sh = shortage(c, order)
    if sh:
        raise Short(_short_msg(c, sh) + ". Edit the quantity or produce more.")
    c.execute("update orders set status='approved' where id=? and status='submitted'", (order,))
    log(c, user, f"order {order} approved")
    c.commit()


def reject(c, user, order):
    need_row(c, "select 1 from orders where id=?", (order,), "Order")
    c.execute("update orders set status='rejected' where id=?", (order,))
    log(c, user, f"order {order} rejected")
    c.commit()


def invoice(c, user, order):
    o = need_row(c, "select * from orders where id=?", (order,), "Order")
    if o["status"] != "approved":
        raise Short("Order must be approved first")
    sh = shortage(c, order)
    if sh:
        raise Short(_short_msg(c, sh))
    cust = c.execute("select * from customers where id=?", (o["customer_id"],)).fetchone()
    inter = cust["state"] != SELLER["state"]
    n = c.execute("select count(*) from invoices where no like ?", (f"INV/{fy()}/%",)).fetchone()[0] + 1
    iid = c.execute(
        "insert into invoices(no,order_id,customer_id,taxable,cgst,sgst,igst,total,ts) values(?,?,?,0,0,0,0,0,?)",
        (f"INV/{fy()}/{n:04d}", order, o["customer_id"], now()),
    ).lastrowid
    T = [0, 0, 0, 0]
    for l in c.execute(
        "select l.*,p.gst_bp,p.hsn from order_lines l join products p on p.item_id=l.product_id where order_id=?",
        (order,),
    ).fetchall():
        t = l["qty"] * l["price"]
        ig = (t * l["gst_bp"] + 5000) // 10000 if inter else 0
        cg = sg = 0 if inter else (t * l["gst_bp"] + 10000) // 20000
        c.execute(
            "insert into invoice_lines(invoice_id,product_id,hsn,qty,price,rate_bp,taxable,cgst,sgst,igst) values(?,?,?,?,?,?,?,?,?,?)",
            (iid, l["product_id"], l["hsn"], l["qty"], l["price"], l["gst_bp"], t, cg, sg, ig),
        )
        for k, v in enumerate((t, cg, sg, ig)):
            T[k] += v
    c.execute("update invoices set taxable=?,cgst=?,sgst=?,igst=?,total=? where id=?", (*T, sum(T), iid))
    c.execute("update orders set status='invoiced' where id=?", (order,))
    log(c, user, f"invoice {iid} raised for order {order}")
    c.commit()
    return iid


def dispatch(c, user, inv, qtys=None):
    """Dispatch invoiced goods (FEFO). qtys {product: packets} allows partial dispatch; default = everything still pending."""
    i = need_row(c, "select * from invoices where id=?", (inv,), "Invoice")
    if i["status"] != "posted" or i["dispatched"] == 1:
        raise Short("Invoice cancelled or already fully dispatched")
    moved = 0
    for l in c.execute(
        "select product_id,sum(qty) q,sum(dispatched) d from invoice_lines where invoice_id=? group by product_id",
        (inv,),
    ).fetchall():
        q = l["q"] - l["d"] if qtys is None else qtys.get(l["product_id"], 0)
        if q < 0 or q > l["q"] - l["d"]:
            raise Short("Cannot dispatch more than invoiced")
        if q:
            move_out(c, l["product_id"], q * 1000, f"invoice:{i['no']}", "dispatch")
            c.execute(
                "update invoice_lines set dispatched=dispatched+? where invoice_id=? and product_id=?",
                (q, inv, l["product_id"]),
            )
            moved += q
    if not moved:
        raise Short("Nothing to dispatch")
    left = c.execute("select sum(qty-dispatched) from invoice_lines where invoice_id=?", (inv,)).fetchone()[0]
    c.execute("update invoices set dispatched=? where id=?", (1 if left == 0 else 2, inv))
    c.execute(
        "update orders set status=? where id=?",
        ("dispatched" if left == 0 else "part-dispatched", i["order_id"]),
    )
    log(c, user, f"dispatch {i['no']} ({moved} packets, {'complete' if left == 0 else 'partial'})")
    c.commit()


def _cn_no(c):
    return f"CN/{fy()}/{c.execute('select count(*) from credit_notes').fetchone()[0] + 1:04d}"


def cancel_invoice(c, user, inv, reason="cancelled"):
    """Posted invoices are never deleted: a credit note is issued and the net dispatched stock goes back to its original batches."""
    i = need_row(c, "select * from invoices where id=?", (inv,), "Invoice")
    if i["status"] != "posted":
        raise Short("Already cancelled")
    cn = _cn_no(c)
    c.execute(
        "insert into credit_notes(no,invoice_id,amount,reason,ts,kind,taxable,cgst,sgst,igst) values(?,?,?,?,?,'cancel',?,?,?,?)",
        (cn, inv, i["total"], reason, now(), i["taxable"], i["cgst"], i["sgst"], i["igst"]),
    )
    c.execute("update invoices set status='cancelled' where id=?", (inv,))
    for r in c.execute(
        "select item_id,batch,expiry,sum(qty) q,sum(value) v from ledger where ref in (?,?) group by item_id,batch,expiry",
        (f"invoice:{i['no']}", f"return:{i['no']}"),
    ).fetchall():
        if r["q"] < 0:
            move_in(
                c,
                r["item_id"],
                -r["q"],
                -r["v"],
                f"creditnote:{cn}",
                "sales return (invoice cancelled)",
                r["batch"],
                r["expiry"],
            )
    c.execute("update orders set status='cancelled' where id=?", (i["order_id"],))
    log(c, user, f"invoice {i['no']} cancelled, credit note {cn}: {reason}")
    c.commit()
    return cn


def sales_return(c, user, inv, qtys, reason="sales return"):
    """Partial return of dispatched goods {product: packets}: credit note with GST reversal, stock back into the batches it left from."""
    i = need_row(
        c,
        "select i.*,c.state from invoices i join customers c on c.id=i.customer_id where i.id=?",
        (inv,),
        "Invoice",
    )
    if i["status"] != "posted":
        raise Short("Invoice is cancelled")
    inter = i["state"] != SELLER["state"]
    T = [0, 0, 0, 0]
    cn = _cn_no(c)
    cid = c.execute(
        "insert into credit_notes(no,invoice_id,amount,reason,ts,kind) values(?,?,0,?,?,'return')",
        (cn, inv, reason, now()),
    ).lastrowid
    for pid, q in qtys.items():
        l = c.execute(
            "select * from invoice_lines where invoice_id=? and product_id=?", (inv, pid)
        ).fetchone()
        if q <= 0 or q > l["dispatched"] - l["returned"]:
            raise Short(f"{name(c, pid)}: can return at most {l['dispatched'] - l['returned']}")
        t = q * l["price"]
        ig = (t * l["rate_bp"] + 5000) // 10000 if inter else 0
        cg = sg = 0 if inter else (t * l["rate_bp"] + 10000) // 20000
        c.execute(
            "insert into credit_note_lines values(?,?,?,?,?,?,?,?,?)",
            (cid, pid, l["hsn"], q, l["rate_bp"], t, cg, sg, ig),
        )
        c.execute(
            "update invoice_lines set returned=returned+? where invoice_id=? and product_id=?", (q, inv, pid)
        )
        for k, v in enumerate((t, cg, sg, ig)):
            T[k] += v
        out = c.execute(
            "select batch,expiry,-sum(qty) q,-sum(value) v from ledger where item_id=? and ref=? group by batch,expiry",
            (pid, f"invoice:{i['no']}"),
        ).fetchall()
        back = {
            (r["batch"], r["expiry"]): r["q"]
            for r in c.execute(
                "select batch,expiry,sum(qty) q from ledger where item_id=? and ref=? group by batch,expiry",
                (pid, f"return:{i['no']}"),
            )
        }
        rem = q * 1000
        for r in reversed(out):
            take = min(rem, r["q"] - back.get((r["batch"], r["expiry"]), 0))
            if take > 0:
                move_in(
                    c,
                    pid,
                    take,
                    (2 * r["v"] * take + r["q"]) // (2 * r["q"]),
                    f"return:{i['no']}",
                    "sales return",
                    r["batch"],
                    r["expiry"],
                )
                rem -= take
    c.execute(
        "update credit_notes set amount=?,taxable=?,cgst=?,sgst=?,igst=? where id=?",
        (sum(T), T[0], T[1], T[2], T[3], cid),
    )
    log(c, user, f"sales return {cn} on {i['no']}: {reason}")
    c.commit()
    return cn


def pay(c, user, cust, amount, inv=None):
    need_row(c, "select 1 from customers where id=?", (cust,), "Customer")
    if amount <= 0:
        raise Short("Payment amount must be positive")
    c.execute("insert into payments values(null,?,?,?,?)", (cust, inv or None, amount, now()))
    log(c, user, f"payment {rupees(amount)} customer {cust}")
    c.commit()


def billed(c, cust):
    b = c.execute(
        "select coalesce(sum(total),0) from invoices where customer_id=? and status='posted'", (cust,)
    ).fetchone()[0]
    return (
        b
        - c.execute(
            "select coalesce(sum(n.amount),0) from credit_notes n join invoices i on i.id=n.invoice_id where i.customer_id=? and i.status='posted' and n.kind='return'",
            (cust,),
        ).fetchone()[0]
    )


def outstanding(c, cust):
    return (
        billed(c, cust)
        - c.execute("select coalesce(sum(amount),0) from payments where customer_id=?", (cust,)).fetchone()[0]
    )


def ageing(c, asof=None):
    asof = date.fromisoformat(asof) if asof else date.today()
    out = []
    for cu in c.execute("select * from customers").fetchall():
        paid = c.execute(
            "select coalesce(sum(amount),0) from payments where customer_id=?", (cu["id"],)
        ).fetchone()[0]
        b = [0, 0, 0, 0]
        for i in c.execute(
            "select * from invoices where customer_id=? and status='posted' order by id", (cu["id"],)
        ).fetchall():
            net = (
                i["total"]
                - c.execute(
                    "select coalesce(sum(amount),0) from credit_notes where invoice_id=? and kind='return'",
                    (i["id"],),
                ).fetchone()[0]
            )
            used = min(paid, net)
            paid -= used
            d = (asof - date.fromisoformat(i["ts"][:10])).days
            b[0 if d <= 30 else 1 if d <= 60 else 2 if d <= 90 else 3] += net - used
        out.append([cu["name"]] + [rupees(x) for x in b] + [rupees(sum(b))])
    return out


def plan(c):
    """Production planning from pending orders: batches needed to cover demand not met by stock."""
    out = []
    for p in c.execute(
        "select i.id,i.name,p.yield from products p join items i on i.id=p.item_id"
    ).fetchall():
        d = c.execute(
            "select coalesce(sum(l.qty),0) from order_lines l join orders o on o.id=l.order_id where o.status in('submitted','approved') and l.product_id=?",
            (p["id"],),
        ).fetchone()[0]
        need = d - bal(c, p["id"])[0] // 1000
        if need > 0:
            out.append((p["name"], d, need, -(-need // p["yield"])))
    return out


def dashboard(c):
    s = []
    for i in c.execute("select * from items where kind!='fg'").fetchall():
        q = bal(c, i["id"])[0]
        s.append([i["name"], units(q) + " " + i["unit"], "LOW" if q < i["reorder"] * 1000 else "ok"])
    runs = [
        run_report(c, r[0])
        for r in c.execute("select id from runs where status='posted' order by id desc limit 10")
    ]
    alerts = [f"Run {r['id']} {r['product']}: yield {r['yield_var']}%" for r in runs if r["yield_flag"]] + [
        f"Run {r['id']} {l['item']}: {l['var']}%" for r in runs for l in r["lines"] if l["flag"]
    ]
    last = {}
    for r in reversed(runs):
        last[r["product"]] = r
    return dict(
        today=c.execute("select count(*) from orders where date(ts)=date('now','localtime')").fetchone()[0],
        pending=c.execute("select count(*) from orders where status in('submitted','approved')").fetchone()[
            0
        ],
        stock=s,
        fg=[
            [i["name"], bal(c, i["id"])[0] // 1000]
            for i in c.execute("select i.* from items i where kind='fg'")
        ],
        alerts=alerts,
        expiry=_expiring(c),
        cost=[[k, rupees(v["cost_per_packet"]), rupees(v["margin"])] for k, v in last.items()],
        due=sum(outstanding(c, x[0]) for x in c.execute("select id from customers")),
    )


# ---------- reports: (headers, rows). frm/to = YYYY-MM-DD ----------
def _w(col, frm, to):
    return f" and date({col}) between ? and ?", [frm or "0000-01-01", to or "9999-12-31"]


def report(c, nm, frm=None, to=None):
    def Q(sql, p=()):
        return [list(r) for r in c.execute(sql, p)]

    if nm == "stock":
        rows = []
        for i in c.execute("select * from items order by kind,name").fetchall():
            q, v = bal(c, i["id"], to)
            rows.append(
                [i["name"], i["kind"], i["unit"], units(q), rupees(v), rupees(v * 1000 // q) if q else "0.00"]
            )
        return ["Item", "Type", "Unit", "Closing qty", "Value", "Avg rate"], rows
    if (
        nm == "stock_summary"
    ):  # opening + receipts - issues +/- adjustments = closing, per item for the period
        rows = []
        lo, hi = frm or "0000-01-01", to or "9999-12-31"
        for i in c.execute("select * from items order by kind,name").fetchall():
            f = lambda cond: c.execute(
                f"select coalesce(sum(qty),0) from ledger where item_id=? and ({cond})", (i["id"], *prm)
            ).fetchone()[0]
            prm = [lo]
            op = f("date(ts)<? or ref='opening'")
            prm = [lo, hi]
            rec = f("date(ts) between ? and ? and ref!='opening' and ref!='adjustment' and qty>0")
            iss = f("date(ts) between ? and ? and ref!='adjustment' and qty<0")
            adj = f("date(ts) between ? and ? and ref='adjustment'")
            rows.append(
                [i["name"], units(op), units(rec), units(-iss), units(adj), units(op + rec + iss + adj)]
            )
        return ["Item", "Opening", "Receipts", "Issues/Sales", "Adjustments", "Closing"], rows
    s, p = _w("ts", frm, to)
    if nm == "ledger":
        return ["Time", "Item", "Qty", "Value", "Source", "Batch", "Expiry", "Note"], [
            [r[0], r[1], units(r[2]), rupees(r[3]), r[4], r[5], r[6], r[7]]
            for r in c.execute(
                "select ts,name,qty,value,ref,batch,expiry,note from ledger join items i on i.id=item_id where 1"
                + s
                + " order by ledger.id",
                p,
            )
        ]
    sc, pc = _w("n.ts", frm, to)
    si, pi = _w("i.ts", frm, to)
    if nm == "sales":
        return [
            "Invoice",
            "Date",
            "Customer",
            "State",
            "Taxable",
            "CGST",
            "SGST",
            "IGST",
            "Total",
            "Status",
        ], [
            [r[0], r[1], r[2], r[3]] + [rupees(x) for x in r[4:9]] + [r[9]]
            for r in c.execute(
                "select no,date(i.ts),name,state,taxable,cgst,sgst,igst,total,i.status from invoices i join customers c on c.id=i.customer_id where 1"
                + si
                + " order by i.id",
                pi,
            )
        ]
    if nm == "sales_customer":
        rows = {
            r[0]: [r[1], r[2], r[3]]
            for r in c.execute(
                "select c.name,count(*),sum(taxable),sum(total) from invoices i join customers c on c.id=i.customer_id where i.status='posted'"
                + si
                + " group by c.name",
                pi,
            )
        }
        for r in c.execute(
            "select c.name,sum(n.taxable),sum(n.amount) from credit_notes n join invoices i on i.id=n.invoice_id join customers c on c.id=i.customer_id where n.kind='return' and i.status='posted'"
            + sc
            + " group by c.name",
            pc,
        ):
            if r[0] in rows:
                rows[r[0]][1] -= r[1]
                rows[r[0]][2] -= r[2]
        return ["Customer", "Invoices", "Taxable (net of returns)", "Total (net of returns)"], [
            [k, v[0], rupees(v[1]), rupees(v[2])] for k, v in rows.items()
        ]
    if nm == "sales_product":
        rows = {
            r[0]: [r[1], r[2]]
            for r in c.execute(
                "select it.name,sum(l.qty),sum(l.taxable) from invoice_lines l join invoices i on i.id=l.invoice_id join items it on it.id=l.product_id where i.status='posted'"
                + si
                + " group by it.name",
                pi,
            )
        }
        for r in c.execute(
            "select it.name,sum(k.qty),sum(k.taxable) from credit_note_lines k join credit_notes n on n.id=k.cn_id join invoices i on i.id=n.invoice_id join items it on it.id=k.product_id where n.kind='return' and i.status='posted'"
            + sc
            + " group by it.name",
            pc,
        ):
            if r[0] in rows:
                rows[r[0]][0] -= r[1]
                rows[r[0]][1] -= r[2]
        return ["Product", "Qty (net of returns)", "Taxable (net of returns)"], [
            [k, v[0], rupees(v[1])] for k, v in rows.items()
        ]
    if nm == "gstr1":  # B2B / B2C invoice-wise, rate-wise (GSTR-1 tables 4 & 7 shape)
        return [
            "Type",
            "GSTIN",
            "Customer",
            "Invoice",
            "Date",
            "Invoice value",
            "Place of supply",
            "Rate %",
            "Taxable",
            "IGST",
            "CGST",
            "SGST",
        ], [
            [("B2B" if r[0] else "B2C"), r[0] or "", r[1], r[2], r[3], rupees(r[4]), r[5], str(D(r[6]) / 100)]
            + [rupees(x) for x in r[7:]]
            for r in c.execute(
                "select c.gstin,c.name,i.no,date(i.ts),i.total,c.state,l.rate_bp,sum(l.taxable),sum(l.igst),sum(l.cgst),sum(l.sgst) from invoice_lines l join invoices i on i.id=l.invoice_id join customers c on c.id=i.customer_id where i.status='posted'"
                + si
                + " group by i.id,l.rate_bp order by i.id",
                pi,
            )
        ]
    if nm == "hsn":  # GSTR-1 table 12 shape, net of credit notes for returns
        rows = {
            (r[0], r[1]): [r[2], r[3], r[4], r[5], r[6]]
            for r in c.execute(
                "select l.hsn,l.rate_bp,sum(l.qty),sum(l.taxable),sum(l.igst),sum(l.cgst),sum(l.sgst) from invoice_lines l join invoices i on i.id=l.invoice_id where i.status='posted'"
                + si
                + " group by l.hsn,l.rate_bp",
                pi,
            )
        }
        for r in c.execute(
            "select k.hsn,k.rate_bp,sum(k.qty),sum(k.taxable),sum(k.igst),sum(k.cgst),sum(k.sgst) from credit_note_lines k join credit_notes n on n.id=k.cn_id join invoices i on i.id=n.invoice_id where n.kind='return' and i.status='posted'"
            + sc
            + " group by k.hsn,k.rate_bp",
            pc,
        ):
            if (r[0], r[1]) in rows:
                rows[(r[0], r[1])] = [a - b for a, b in zip(rows[(r[0], r[1])], r[2:])]
        return ["HSN", "Qty", "Rate %", "Taxable", "IGST", "CGST", "SGST"], [
            [k[0], v[0], str(D(k[1]) / 100)] + [rupees(x) for x in v[1:]] for k, v in rows.items()
        ]
    if nm == "gst3b":  # GSTR-3B table 3.1(a), net of cancelled invoices and return credit notes
        r = c.execute(
            "select coalesce(sum(taxable),0),coalesce(sum(igst),0),coalesce(sum(cgst),0),coalesce(sum(sgst),0) from invoices i where status='posted'"
            + si,
            pi,
        ).fetchone()
        n = c.execute(
            "select coalesce(sum(n.taxable),0),coalesce(sum(n.igst),0),coalesce(sum(n.cgst),0),coalesce(sum(n.sgst),0) from credit_notes n join invoices i on i.id=n.invoice_id where n.kind='return' and i.status='posted'"
            + sc,
            pc,
        ).fetchone()
        return ["3.1(a) Outward taxable supplies", "Taxable", "IGST", "CGST", "SGST"], [
            ["Total (net of cancellations and returns)"] + [rupees(a - b) for a, b in zip(r, n)]
        ]
    if nm == "purchases":
        return ["Time", "Item", "Qty", "Value", "Supplier"], [
            [r[0], r[1], units(r[2]), rupees(r[3]), r[4]]
            for r in c.execute(
                "select ts,name,qty,value,note from ledger join items i on i.id=item_id where ref='purchase'"
                + s,
                p,
            )
        ]
    if nm == "collections":
        sp, pp = _w("p.ts", frm, to)
        return ["Date", "Customer", "Invoice", "Amount"], [
            [r[0], r[1], r[2] or "(on account)", rupees(r[3])]
            for r in c.execute(
                "select date(p.ts),c.name,i.no,p.amount from payments p join customers c on c.id=p.customer_id left join invoices i on i.id=p.invoice_id where 1"
                + sp,
                pp,
            )
        ]
    if nm == "outstanding":
        return ["Customer", "Billed (net of returns)", "Paid", "Outstanding"], [
            [
                r["name"],
                rupees(billed(c, r["id"])),
                rupees(
                    c.execute(
                        "select coalesce(sum(amount),0) from payments where customer_id=?", (r["id"],)
                    ).fetchone()[0]
                ),
                rupees(outstanding(c, r["id"])),
            ]
            for r in c.execute("select * from customers")
        ]
    if nm == "credit_notes":
        return [
            "Credit note",
            "Date",
            "Invoice",
            "Customer",
            "GSTIN",
            "Type",
            "Taxable",
            "CGST",
            "SGST",
            "IGST",
            "Amount",
            "Reason",
        ], [
            [r[0], r[1], r[2], r[3], r[4] or "", r[5]] + [rupees(x) for x in r[6:11]] + [r[11]]
            for r in c.execute(
                "select n.no,date(n.ts),i.no,c.name,c.gstin,n.kind,n.taxable,n.cgst,n.sgst,n.igst,n.amount,n.reason from credit_notes n join invoices i on i.id=n.invoice_id join customers c on c.id=i.customer_id where 1"
                + sc,
                pc,
            )
        ]
    if nm == "batch_stock":
        today = date.today()
        rows = []
        for i in c.execute("select * from items order by kind,name").fetchall():
            for b in batches(c, i["id"]):
                d = (date.fromisoformat(b["expiry"]) - today).days if b["expiry"] else None
                rows.append(
                    [
                        i["name"],
                        b["batch"] or "-",
                        b["expiry"] or "-",
                        units(b["q"]),
                        (
                            "EXPIRED"
                            if d is not None and d < 0
                            else (f"expires in {d}d" if d is not None and d <= 30 else "ok")
                        ),
                    ]
                )
        return ["Item", "Batch", "Expiry", "Qty", "Status"], rows
    if nm == "visits":
        sv, pv = _w("v.ts", frm, to)
        return ["Time", "Salesman", "Customer", "Latitude", "Longitude", "Note"], [
            list(r)
            for r in c.execute(
                "select v.ts,v.salesman,c.name,coalesce(v.lat,'no GPS'),coalesce(v.lon,''),v.note from visits v join customers c on c.id=v.customer_id where 1"
                + sv
                + " order by v.id",
                pv,
            )
        ]
    if nm == "ageing":
        return ["Customer", "0-30 days", "31-60", "61-90", "90+", "Total due"], ageing(c, to)
    if nm == "production":
        rows = []
        sr, pr = _w("ts", frm, to)
        for r in c.execute("select id from runs where status='posted'" + sr, pr).fetchall():
            x = run_report(c, r["id"])
            for l in x["lines"]:
                rows.append(
                    [
                        r["id"],
                        x["product"],
                        l["item"],
                        units(l["planned"]),
                        units(l["actual"]),
                        f"{l['var']}%",
                        "FLAG" if l["flag"] else "ok",
                    ]
                )
            rows.append(
                [
                    r["id"],
                    x["product"],
                    "YIELD (packets)",
                    x["expected"],
                    x["good"],
                    f"{x['yield_var']}%",
                    "FLAG" if x["yield_flag"] else "ok",
                ]
            )
            rows.append(
                [
                    r["id"],
                    x["product"],
                    "WASTAGE (packets) / damaged pouches",
                    x["wastage"],
                    x["damaged"],
                    "",
                    "",
                ]
            )
            rows.append(
                [
                    r["id"],
                    x["product"],
                    "COST PER PACKET",
                    "",
                    "",
                    rupees(x["cost_per_packet"]),
                    f"margin {rupees(x['margin'])}",
                ]
            )
        return ["Run", "Product", "Item", "Planned", "Actual", "Variance", "Flag"], rows
    if nm == "audit":
        return ["Time", "User", "Action"], Q(
            "select ts,user,action from audit where 1" + s + " order by id", p
        )
    raise KeyError(nm)


REPORTS = [
    "sales",
    "credit_notes",
    "sales_customer",
    "sales_product",
    "gstr1",
    "hsn",
    "gst3b",
    "purchases",
    "stock",
    "stock_summary",
    "batch_stock",
    "ledger",
    "production",
    "collections",
    "outstanding",
    "ageing",
    "visits",
    "audit",
]


def visit(c, user, cust, lat=None, lon=None, note=""):
    need_row(c, "select 1 from customers where id=?", (cust,), "Customer")
    c.execute("insert into visits values(null,?,?,?,?,?,?)", (user, cust, lat, lon, note, now()))
    c.commit()


def _expiring(c, days=30):
    out = []
    for i in c.execute("select * from items").fetchall():
        for b in batches(c, i["id"]):
            if b["expiry"]:
                d = (date.fromisoformat(b["expiry"]) - date.today()).days
                if d <= days:
                    out.append(
                        f"{i['name']} batch {b['batch'] or '-'}: {units(b['q'])} "
                        + ("EXPIRED" if d < 0 else f"expires in {d} days")
                    )
    return out


# ---- Tally-compatible XML (masters + vouchers) ----
from xml.sax.saxutils import escape as _x


def _env(report, msgs):
    return (
        '<?xml version="1.0" encoding="UTF-8"?><ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER><BODY><IMPORTDATA><REQUESTDESC><REPORTNAME>'
        + report
        + "</REPORTNAME></REQUESTDESC><REQUESTDATA>"
        + "".join(msgs)
        + "</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>"
    )


def _le(nm, signed_paise):
    return f'<ALLLEDGERENTRIES.LIST><LEDGERNAME>{_x(nm)}</LEDGERNAME><ISDEEMEDPOSITIVE>{"Yes" if signed_paise < 0 else "No"}</ISDEEMEDPOSITIVE><AMOUNT>{D(signed_paise) / 100:.2f}</AMOUNT></ALLLEDGERENTRIES.LIST>'


def _v(vt, ts, no, party, narr, entries):
    return f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><VOUCHER VCHTYPE="{vt}" ACTION="Create"><DATE>{ts[:10].replace("-", "")}</DATE><VOUCHERTYPENAME>{vt}</VOUCHERTYPENAME><VOUCHERNUMBER>{_x(no)}</VOUCHERNUMBER><PARTYLEDGERNAME>{_x(party)}</PARTYLEDGERNAME><NARRATION>{_x(narr)}</NARRATION>{"".join(entries)}</VOUCHER></TALLYMESSAGE>'


def tally_masters(c):
    L = (
        [(r[0], "Sundry Debtors") for r in c.execute("select name from customers")]
        + [(r[0], "Sundry Creditors") for r in c.execute("select name from suppliers")]
        + [
            ("Sales - GST", "Sales Accounts"),
            ("Output CGST", "Duties & Taxes"),
            ("Output SGST", "Duties & Taxes"),
            ("Output IGST", "Duties & Taxes"),
        ]
    )
    return _env(
        "All Masters",
        [
            f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><LEDGER NAME="{_x(n)}" ACTION="Create"><NAME>{_x(n)}</NAME><PARENT>{_x(p)}</PARENT></LEDGER></TALLYMESSAGE>'
            for n, p in L
        ],
    )


def tally_vouchers(c, frm=None, to=None):
    m = []
    si, pi = _w("i.ts", frm, to)
    tax = lambda r, sign: [
        _le(n, sign * r[k])
        for n, k in (("Output CGST", "cgst"), ("Output SGST", "sgst"), ("Output IGST", "igst"))
        if r[k]
    ]
    for r in c.execute(
        "select i.*,c.name cn from invoices i join customers c on c.id=i.customer_id where i.status='posted'"
        + si,
        pi,
    ).fetchall():
        m.append(
            _v(
                "Sales",
                r["ts"],
                r["no"],
                r["cn"],
                f"Sales invoice {r['no']}",
                [_le(r["cn"], -r["total"]), _le("Sales - GST", r["taxable"])] + tax(r, 1),
            )
        )
    sp, pp = _w("p.ts", frm, to)
    for r in c.execute(
        "select p.*,c.name cn,i.no ino from payments p join customers c on c.id=p.customer_id left join invoices i on i.id=p.invoice_id where 1"
        + sp,
        pp,
    ).fetchall():
        m.append(
            _v(
                "Receipt",
                r["ts"],
                f"RCPT-{r['id']}",
                r["cn"],
                f"Receipt against {r['ino'] or 'account'}",
                [_le("Cash", -r["amount"]), _le(r["cn"], r["amount"])],
            )
        )
    sc, pc = _w("n.ts", frm, to)
    for r in c.execute(
        "select n.*,c.name cn from credit_notes n join invoices i on i.id=n.invoice_id join customers c on c.id=i.customer_id where n.kind='return' and i.status='posted'"
        + sc,
        pc,
    ).fetchall():
        m.append(
            _v(
                "Credit Note",
                r["ts"],
                r["no"],
                r["cn"],
                r["reason"],
                [_le(r["cn"], r["amount"]), _le("Sales - GST", -r["taxable"])] + tax(r, -1),
            )
        )
    return _env("Vouchers", m)


# ---- e-Invoice (IRN) and e-Way Bill: MOCK of the government APIs, real payload shapes ----
STATE_CODE = {
    "Tamil Nadu": "33",
    "Karnataka": "29",
    "Kerala": "32",
    "Andhra Pradesh": "37",
    "Telangana": "36",
    "Maharashtra": "27",
    "Gujarat": "24",
    "Delhi": "07",
}


def _r(p):
    return float(D(p) / 100)  # display only; all calculation stays in integer paise


def _inv(c, inv):
    i = c.execute(
        "select i.*,c.name cn,c.gstin cg,c.state cs from invoices i join customers c on c.id=i.customer_id where i.id=?",
        (inv,),
    ).fetchone()
    return (
        i,
        c.execute(
            "select l.*,it.name from invoice_lines l join items it on it.id=l.product_id where invoice_id=?",
            (inv,),
        ).fetchall(),
    )


def mock_irp(c, user, inv):
    """Mock Invoice Registration Portal: IRN = SHA-256(supplier GSTIN + FY + doc type + doc no), as in the real scheme."""
    i, _ = _inv(c, inv)
    if i["irn"]:
        raise Short("IRN already generated")
    irn = hashlib.sha256(f"{SELLER['gstin']}{fy()}INV{i['no']}".encode()).hexdigest()
    c.execute(
        "update invoices set irn=?,ack_no=?,ack_dt=? where id=?",
        (irn, str(int(irn[:12], 16) % 10**15).zfill(15), now(), inv),
    )
    log(c, user, f"MOCK IRN generated for {i['no']}")
    c.commit()
    return irn


def einvoice_json(c, inv):
    i, ls = _inv(c, inv)
    sc = lambda g, st: (g[:2] if g else STATE_CODE.get(st, "00"))
    d = lambda t: f"{t[8:10]}/{t[5:7]}/{t[:4]}"
    return {
        "_mock": "Not submitted to the NIC IRP; payload follows e-invoice schema 1.1",
        "Version": "1.1",
        "Irn": i["irn"],
        "AckNo": i["ack_no"],
        "AckDt": i["ack_dt"],
        "TranDtls": {
            "TaxSch": "GST",
            "SupTyp": "B2B" if i["cg"] else "B2C",
            "RegRev": "N",
            "IgstOnIntra": "N",
        },
        "DocDtls": {"Typ": "INV", "No": i["no"], "Dt": d(i["ts"])},
        "SellerDtls": {
            "Gstin": SELLER["gstin"],
            "LglNm": SELLER["name"],
            "Addr1": SELLER["addr"],
            "Loc": SELLER["addr"].split(",")[0],
            "Stcd": sc(SELLER["gstin"], SELLER["state"]),
        },
        "BuyerDtls": {
            "Gstin": i["cg"] or "URP",
            "LglNm": i["cn"],
            "Pos": sc(i["cg"], i["cs"]),
            "Stcd": sc(i["cg"], i["cs"]),
            "Loc": i["cs"],
        },
        "ItemList": [
            {
                "SlNo": str(k + 1),
                "PrdDesc": l["name"],
                "IsServc": "N",
                "HsnCd": l["hsn"],
                "Qty": l["qty"],
                "Unit": "NOS",
                "UnitPrice": _r(l["price"]),
                "TotAmt": _r(l["taxable"]),
                "AssAmt": _r(l["taxable"]),
                "GstRt": l["rate_bp"] / 100,
                "IgstAmt": _r(l["igst"]),
                "CgstAmt": _r(l["cgst"]),
                "SgstAmt": _r(l["sgst"]),
                "TotItemVal": _r(l["taxable"] + l["cgst"] + l["sgst"] + l["igst"]),
            }
            for k, l in enumerate(ls)
        ],
        "ValDtls": {
            "AssVal": _r(i["taxable"]),
            "CgstVal": _r(i["cgst"]),
            "SgstVal": _r(i["sgst"]),
            "IgstVal": _r(i["igst"]),
            "TotInvVal": _r(i["total"]),
        },
    }


def ewaybill_json(c, inv, vehicle="", distance=0, transporter=""):
    i, ls = _inv(c, inv)
    sc = lambda g, st: (g[:2] if g else STATE_CODE.get(st, "00"))
    return {
        "_mock": "Not submitted to the NIC e-Way Bill portal",
        "_required_by_value": i["total"] > 5000000,
        "supplyType": "O",
        "subSupplyType": "1",
        "docType": "INV",
        "docNo": i["no"],
        "docDate": i["ts"][:10],
        "fromGstin": SELLER["gstin"],
        "fromTrdName": SELLER["name"],
        "fromStateCode": int(sc(SELLER["gstin"], SELLER["state"])),
        "toGstin": i["cg"] or "URP",
        "toTrdName": i["cn"],
        "toStateCode": int(sc(i["cg"], i["cs"]) or 0),
        "totalValue": _r(i["taxable"]),
        "cgstValue": _r(i["cgst"]),
        "sgstValue": _r(i["sgst"]),
        "igstValue": _r(i["igst"]),
        "totInvValue": _r(i["total"]),
        "transMode": "1",
        "transDistance": str(distance),
        "transporterName": transporter,
        "vehicleNo": vehicle,
        "vehicleType": "R",
        "itemList": [
            {
                "productName": l["name"],
                "hsnCode": l["hsn"],
                "quantity": l["qty"],
                "qtyUnit": "NOS",
                "taxableAmount": _r(l["taxable"]),
                "cgstRate": l["rate_bp"] / 200 if l["cgst"] else 0,
                "sgstRate": l["rate_bp"] / 200 if l["sgst"] else 0,
                "igstRate": l["rate_bp"] / 100 if l["igst"] else 0,
            }
            for l in ls
        ],
    }
