import os, io, csv, json, sqlite3, secrets
from functools import wraps
from urllib.parse import quote
from flask import Flask, request, session, redirect, flash, get_flashed_messages, send_file, Response, abort
from itsdangerous import URLSafeSerializer
from markupsafe import escape as e
from werkzeug.security import check_password_hash
import core
from core import rupees, units


def _secret():
    """SECRET env var if set; otherwise a random key generated once and stored beside the database (shared by all workers)."""
    if os.environ.get("SECRET"):
        return os.environ["SECRET"]
    p = os.path.join(os.path.dirname(os.path.abspath(core.DB)), ".secret_key")
    try:
        return open(p).read().strip() or 1 / 0
    except (OSError, ZeroDivisionError):
        k = secrets.token_hex(32)
        try:
            open(p, "w").write(k)
        except OSError:
            pass
        return k


app = Flask(__name__)
app.secret_key = _secret()
app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_HTTPONLY=True)
tok = URLSafeSerializer(app.secret_key)
HOME = {
    "salesman": "/order/new",
    "admin": "/dashboard",
    "production": "/prod",
    "auditor": "/reports",
    "owner": "/dashboard",
}
NAV = {
    "salesman": [("New order", "/order/new"), ("My orders", "/orders"), ("Visit", "/visit")],
    "admin": [
        ("Dashboard", "/dashboard"),
        ("Orders", "/admin"),
        ("Masters", "/masters"),
        ("Production", "/prod"),
        ("Reports", "/reports"),
    ],
    "production": [("Production", "/prod"), ("Reports", "/reports")],
    "auditor": [("Reports", "/reports")],
    "owner": [("Dashboard", "/dashboard"), ("Reports", "/reports")],
}
CSS = """body{font:16px system-ui;margin:0;background:#f6f4ef;color:#222}nav{background:#7a3b10;padding:8px;position:sticky;top:0}nav a{color:#fff;margin-right:12px;text-decoration:none;font-size:14px}
main{padding:12px;max-width:960px;margin:auto}input,select,button,textarea{font:inherit;padding:10px;margin:4px 0;width:100%;box-sizing:border-box}button{background:#7a3b10;color:#fff;border:0;border-radius:6px}
table{border-collapse:collapse;width:100%;font-size:14px;display:block;overflow-x:auto}td,th{border:1px solid #ccc;padding:5px 8px;text-align:left}.m{background:#fde8c8;padding:8px;border-radius:6px}
.card{background:#fff;padding:12px;margin:10px 0;border-radius:8px}.f{color:#b00;font-weight:bold}.ok{color:#070}form.i{display:inline}form.i button,.row button{width:auto}.row{display:flex;gap:8px;flex-wrap:wrap}.row>*{flex:1;min-width:110px}
@media(prefers-color-scheme:dark){body{background:#1b1a18;color:#eee}.card{background:#2a2825}td,th{border-color:#555}input,select,textarea{background:#3a3733;color:#eee;border:1px solid #555}.m{background:#5a3d14}}"""

TA = {
    "Run": "இயக்கம்",
    "yield": "விளைச்சல்",
    "wastage": "வீணானது",
    "packets": "பாக்கெட்டுகள்",
    "planned": "திட்டம்",
    "actual": "உண்மை",
    "Cost/packet": "ஒரு பாக்கெட் செலவு",
    "Void run": "இயக்கத்தை ரத்து செய்",
    "Batches": "தொகுதிகள்",
    "Good packets": "நல்ல பாக்கெட்டுகள்",
    "Damaged pouches": "சேதமடைந்த பைகள்",
    "Production": "உற்பத்தி",
    "Record purchase": "கொள்முதலைப் பதிவு செய்",
    "Purchase (receipt)": "கொள்முதல் (பெறுதல்)",
    "Save run": "உற்பத்தியைச் சேமி",
    "Production run": "உற்பத்தி இயக்கம்",
    "Add overheads": "செலவுகளைச் சேர்",
    "Overheads for a run": "இயக்கத்தின் மேல்நிலைச் செலவுகள்",
    "Post adjustment": "சரிசெய்தலைப் பதிவு செய்",
    "Stock adjustment": "இருப்பு சரிசெய்தல்",
    "New order": "புதிய ஆர்டர்",
    "My orders": "என் ஆர்டர்கள்",
    "Submit order": "ஆர்டரை அனுப்பு",
    "Dashboard": "முகப்புப் பலகை",
    "Orders": "ஆர்டர்கள்",
    "Masters": "முதன்மைத் தரவு",
    "Reports": "அறிக்கைகள்",
    "Visit": "வருகை",
    "Login": "உள்நுழை",
    "Logout": "வெளியேறு",
}


def T(k):
    return TA.get(k, k) if session.get("lang") == "ta" else k


@app.route("/lang/<l>")
def lang(l):
    session["lang"] = "ta" if l == "ta" else "en"
    return redirect(request.referrer or "/")


def page(body):
    role = session.get("role")
    nav = "".join(f'<a href="{u}">{T(t)}</a>' for t, u in NAV.get(role, []))
    msgs = "".join(f"<p class=m>{e(m)}</p>" for m in get_flashed_messages())
    return f'<!doctype html><meta name=viewport content="width=device-width,initial-scale=1"><title>OrderAudit</title><style>{CSS}</style><nav>{nav}<a href=/lang/{"en" if session.get("lang") == "ta" else "ta"}>{"English" if session.get("lang") == "ta" else "தமிழ்"}</a>{"<a href=/logout>" + T("Logout") + " (%s)</a>" % e(session["user"]) if role else ""}</nav><main>{msgs}{body}</main>'


def need(*roles):
    def d(f):
        @wraps(f)
        def w(*a, **k):
            if session.get("role") not in roles:
                return redirect("/login")
            c = core.connect()
            try:
                return f(c, *a, **k)
            except (core.Short, ValueError, KeyError, ArithmeticError, TypeError, sqlite3.Error) as x:
                c.rollback()  # nothing from a failed request may stay half-written or hold the DB lock
                m = (
                    str(x)
                    if isinstance(x, core.Short)
                    or (isinstance(x, ValueError) and "invalid literal" not in str(x))
                    else (
                        "Number too large"
                        if isinstance(x, OverflowError)
                        else "Please check the values entered (numbers expected)"
                    )
                )
                flash(f"Not done: {m}")
                return redirect(request.referrer or "/")
            finally:
                c.close()

        return w

    return d


def table(h, rows):
    return (
        "<table><tr>"
        + "".join(f"<th>{e(x)}</th>" for x in h)
        + "</tr>"
        + "".join("<tr>" + "".join(f"<td>{e(x)}</td>" for x in r) + "</tr>" for r in rows)
        + "</table>"
    )


def opts(rows, sel=None):
    return "".join(
        f'<option value="{r[0]}"{" selected" if str(r[0]) == str(sel) else ""}>{e(r[1])}</option>'
        for r in rows
    )


def unit_sel(n, unit):
    return (
        f"<select name={n}>" + "".join(f"<option>{u}</option>" for u in core.compat_units(unit)) + "</select>"
    )


def form(action, inner, btn, title=""):
    return (
        f'<form method=post action="{action}" class=card>'
        + (f"<h3>{title}</h3>" if title else "")
        + inner
        + f"<button>{btn}</button></form>"
    )


@app.route("/")
def index():
    return redirect(HOME.get(session.get("role"), "/login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = core.connect().execute("select * from users where username=?", (request.form["u"],)).fetchone()
        if u and check_password_hash(u["pw"], request.form["p"]):
            session.update(user=u["username"], role=u["role"])
            return redirect("/")
        flash("Wrong login")
    return page(
        "<form method=post class=card><h2>"
        + T("Login")
        + "</h2><input name=u placeholder=Username><input name=p type=password placeholder=Password><button>"
        + T("Login")
        + "</button></form>"
    )


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.route("/sw.js")
def sw():
    return Response(
        "self.addEventListener('fetch',e=>{if(e.request.method!=='GET')return;e.respondWith(fetch(e.request).then(r=>{const c=r.clone();caches.open('v1').then(x=>x.put(e.request,c));return r}).catch(()=>caches.match(e.request)))})",
        mimetype="application/javascript",
    )


# ---------------- salesman ----------------
OFFLINE_JS = """<script>if('serviceWorker'in navigator)navigator.serviceWorker.register('/sw.js');
const K='orderq',F=document.getElementById('of');
async function send(fd){const r=await fetch('/order/new',{method:'POST',body:fd,headers:{'X-JS':1}});if(!r.ok||r.redirected)throw 0}
async function flush(){let q=JSON.parse(localStorage.getItem(K)||'[]'),keep=[];for(const o of q){try{const fd=new FormData();o.forEach(([k,v])=>fd.append(k,v));await send(fd)}catch(x){keep.push(o)}}localStorage.setItem(K,JSON.stringify(keep));document.getElementById('qn').textContent=keep.length?keep.length+' order(s) waiting to sync':''}
F.onsubmit=async ev=>{ev.preventDefault();const fd=new FormData(F);try{await send(fd);location='/orders'}catch(x){const q=JSON.parse(localStorage.getItem(K)||'[]');q.push([...fd.entries()]);localStorage.setItem(K,JSON.stringify(q));F.reset();flush();alert('No network: order saved on this phone and will be sent automatically.')}};
addEventListener('online',flush);flush();</script>"""


@app.route("/order/new", methods=["GET", "POST"])
@need("salesman")
def order_new(c):
    prods = c.execute(
        "select i.id,i.name,p.price,p.packs_per_carton ppc from products p join items i on i.id=p.item_id"
    ).fetchall()
    if request.method == "POST":
        f = request.form
        lines = [
            (p["id"], int(f.get(f"q{p['id']}") or 0) + int(f.get(f"c{p['id']}") or 0) * p["ppc"])
            for p in prods
        ]  # cartons converted to packets
        core.new_order(c, session["user"], int(f["cust"]), lines)
        if request.headers.get("X-JS"):
            return "ok"
        flash("Order submitted to the factory")
        return redirect("/orders")
    ps = "".join(
        f'<label><b>{e(p["name"])}</b> Rs {rupees(p["price"])}/packet</label><div class=row><input type=number min=0 name=q{p["id"]} placeholder="Packets"><input type=number min=0 name=c{p["id"]} placeholder="Cartons of {p["ppc"]}"></div>'
        for p in prods
    )
    return page(
        f'<form id=of method=post class=card><h2>{T("New order")}</h2><select name=cust>{opts(c.execute("select id,name from customers"))}</select>{ps}<button>{T("Submit order")}</button></form><p id=qn class=m></p>{OFFLINE_JS}'
    )


@app.route("/orders")
@need("salesman")
def my_orders(c):
    rows = [
        [r["id"], r["name"], r["status"], rupees(r["amt"] or 0)]
        for r in c.execute(
            "select o.id,c.name,o.status,(select sum(qty*price) from order_lines where order_id=o.id) amt from orders o join customers c on c.id=o.customer_id where salesman=? order by o.id desc",
            (session["user"],),
        )
    ]
    cw = [
        [r[0], rupees(r[1])]
        for r in c.execute(
            "select c.name,sum(l.qty*l.price) from orders o join customers c on c.id=o.customer_id join order_lines l on l.order_id=o.id where salesman=? and o.status not in('rejected','cancelled') group by c.name",
            (session["user"],),
        )
    ]
    return page(
        "<h2>My orders</h2>"
        + table(["#", "Customer", "Status", "Value (pre-tax)"], rows)
        + "<h3>Customer-wise sales</h3>"
        + table(["Customer", "Value"], cw)
    )


# ---------------- admin: orders, invoices, payments ----------------
def share(c, inv):
    u = f"{request.host_url}i/{tok.dumps(inv['id'])}.pdf"
    t = f"Invoice {inv['no']} for Rs {rupees(inv['total'])}: {u}"
    return f'<a href="https://wa.me/?text={quote(t)}">WhatsApp</a> | <a href="mailto:?subject={quote("Invoice " + inv["no"])}&body={quote(t)}">Email</a>'


def inv_actions(c, inv):
    ls = c.execute(
        "select l.product_id pid,i.name,l.qty,l.dispatched d,l.returned r from invoice_lines l join items i on i.id=l.product_id where invoice_id=?",
        (inv["id"],),
    ).fetchall()
    h = ""
    if inv["dispatched"] != 1:
        h += (
            f'<form method=post action=/admin/dispatch/{inv["id"]} class=card><b>Dispatch (lower a quantity for partial dispatch)</b>'
            + "".join(
                f'<div class=row><span>{e(l["name"])} (pending {l["qty"] - l["d"]})</span><input type=number min=0 max={l["qty"] - l["d"]} name=d{l["pid"]} value={l["qty"] - l["d"]}></div>'
                for l in ls
            )
            + "<button>Dispatch</button></form>"
        )
    if any(l["d"] - l["r"] > 0 for l in ls):
        h += (
            f'<form method=post action=/admin/return/{inv["id"]} class=card><b>Customer return (credit note)</b>'
            + "".join(
                f'<div class=row><span>{e(l["name"])} (returnable {l["d"] - l["r"]})</span><input type=number min=0 max={l["d"] - l["r"]} name=rr{l["pid"]} placeholder=0></div>'
                for l in ls
                if l["d"] - l["r"] > 0
            )
            + '<input name=why placeholder="Reason"><button>Issue credit note</button></form>'
        )
    h += f'<form class=i method=post action=/admin/cancel/{inv["id"]}><button>Cancel invoice (credit note)</button></form> '
    if inv["irn"]:
        h += f'<p>IRN (MOCK): {inv["irn"][:24]}... <a href=/einvoice/{inv["id"]}.json>e-invoice JSON</a></p>'
    else:
        h += f'<form class=i method=post action=/admin/irn/{inv["id"]}><button>Generate IRN (mock)</button></form>'
    return (
        h
        + f'<form class=card method=get action=/ewaybill/{inv["id"]}.json><b>e-Way Bill JSON (mock)</b><div class=row><input name=vehicle placeholder="Vehicle no"><input name=distance placeholder="Distance km"><input name=transporter placeholder="Transporter"></div><button>Download</button></form>'
    )


@app.route("/admin")
@need("admin")
def admin(c):
    out = ""
    for o in c.execute(
        "select o.*,c.name cn from orders o join customers c on c.id=o.customer_id order by o.id desc"
    ).fetchall():
        ls = c.execute(
            "select l.rowid rid,i.name,l.qty,l.price from order_lines l join items i on i.id=l.product_id where order_id=?",
            (o["id"],),
        ).fetchall()
        sh = core.shortage(c, o["id"]) if o["status"] in ("submitted", "approved") else {}
        warn = (
            (
                "<p class=f>Stock short: "
                + ", ".join(f"{core.name(c, k)} {v} packets" for k, v in sh.items())
                + "</p>"
            )
            if sh
            else (
                "<p class=ok>Finished-goods stock covers this order</p>"
                if o["status"] in ("submitted", "approved")
                else ""
            )
        )
        if o["status"] == "submitted":
            body = "".join(
                f'<div class=row><span>{e(l["name"])}</span><input name=q{l["rid"]} type=number min=0 value={l["qty"]}><input name=p{l["rid"]} value="{rupees(l["price"]).replace(",", "")}"></div>'
                for l in ls
            )
            act = f'<form method=post class=card id=f{o["id"]}>{body}<div class=row><button formaction=/admin/edit/{o["id"]}>Save edits</button><button formaction=/admin/approve/{o["id"]}>Approve</button><button formaction=/admin/reject/{o["id"]}>Reject</button></div></form>'
        else:
            body = "; ".join(f"{l['name']} x{l['qty']} @ {rupees(l['price'])}" for l in ls)
            act = ""
        inv = c.execute("select * from invoices where order_id=? order by id desc", (o["id"],)).fetchone()
        if o["status"] == "approved":
            act = f'<form class=i method=post action=/admin/invoice/{o["id"]}><button>Raise GST invoice</button></form>'
        if inv:
            act = f'<a href=/invoice/{inv["id"]}.pdf>{inv["no"]} PDF</a> | {share(c, inv)} '
            if inv["status"] == "posted":
                act += inv_actions(c, inv)
        out += f'<div class=card><b>#{o["id"]} {e(o["cn"])}</b> [{o["status"]}] by {e(o["salesman"])} {"" if o["status"] == "submitted" else "<br>" + e(body)}{warn}{act}</div>'
    cu = opts(
        [
            (r["id"], f'{r["name"]} (due {rupees(core.outstanding(c, r["id"]))})')
            for r in c.execute("select * from customers")
        ]
    )
    iv = '<option value="">(on account)</option>' + opts(
        [
            (r["id"], f'{r["no"]} {r["name"]}')
            for r in c.execute(
                "select i.id,no,name from invoices i join customers c on c.id=i.customer_id where i.status='posted'"
            )
        ]
    )
    pl = (
        "".join(
            f"<li>{e(a)}: demand {b}, short {s} -> make {n} batch(es)</li>" for a, b, s, n in core.plan(c)
        )
        or "<li>Nothing to plan: stock covers pending orders</li>"
    )
    return page(
        f'<h2>Orders</h2>{out}{form("/admin/pay", f"<select name=cust>{cu}</select><select name=inv>{iv}</select><input name=amt placeholder=\'Amount Rs\'>", "Save payment", "Record payment")}<div class=card><h3>Production plan from pending orders</h3><ul>{pl}</ul></div>'
    )


@app.route("/admin/edit/<int:i>", methods=["POST"])
@need("admin")
def a_edit(c, i):
    f = request.form
    rids = [r[0] for r in c.execute("select rowid from order_lines where order_id=?", (i,))]
    core.edit_order(c, session["user"], i, {r: (int(f[f"q{r}"]), core.paise(f[f"p{r}"])) for r in rids})
    flash("Order updated")
    return redirect("/admin")


@app.route("/admin/approve/<int:i>", methods=["POST"])
@need("admin")
def a_app(c, i):
    a_edit.__wrapped__(c, i)
    core.approve(c, session["user"], i)
    flash("Order approved")
    return redirect("/admin")


@app.route("/admin/reject/<int:i>", methods=["POST"])
@need("admin")
def a_rej(c, i):
    core.reject(c, session["user"], i)
    return redirect("/admin")


@app.route("/admin/invoice/<int:i>", methods=["POST"])
@need("admin")
def a_inv(c, i):
    core.invoice(c, session["user"], i)
    flash("GST invoice raised")
    return redirect("/admin")


@app.route("/admin/dispatch/<int:i>", methods=["POST"])
@need("admin")
def a_dis(c, i):
    q = {int(k[1:]): int(v or 0) for k, v in request.form.items() if k[0] == "d" and k[1:].isdigit()}
    core.dispatch(c, session["user"], i, q or None)
    flash("Dispatched (earliest-expiry batches first); finished-goods stock reduced")
    return redirect("/admin")


@app.route("/admin/return/<int:i>", methods=["POST"])
@need("admin")
def a_ret(c, i):
    q = {
        int(k[2:]): int(v)
        for k, v in request.form.items()
        if k.startswith("rr") and v.isdigit() and int(v) > 0
    }
    if not q:
        raise ValueError("Enter a return quantity")
    flash(
        "Credit note "
        + core.sales_return(c, session["user"], i, q, request.form.get("why") or "sales return")
        + " issued; stock returned"
    )
    return redirect("/admin")


@app.route("/admin/irn/<int:i>", methods=["POST"])
@need("admin")
def a_irn(c, i):
    core.mock_irp(c, session["user"], i)
    flash("IRN generated (MOCK IRP)")
    return redirect("/admin")


@app.route("/einvoice/<int:i>.json")
@need("admin", "auditor")
def einv(c, i):
    return Response(
        json.dumps(core.einvoice_json(c, i), indent=2),
        mimetype="application/json",
        headers={"Content-Disposition": f"attachment; filename=einvoice_{i}.json"},
    )


@app.route("/ewaybill/<int:i>.json")
@need("admin")
def ewb(c, i):
    return Response(
        json.dumps(
            core.ewaybill_json(
                c,
                i,
                request.args.get("vehicle", ""),
                request.args.get("distance") or 0,
                request.args.get("transporter", ""),
            ),
            indent=2,
        ),
        mimetype="application/json",
        headers={"Content-Disposition": f"attachment; filename=ewaybill_{i}.json"},
    )


@app.route("/admin/cancel/<int:i>", methods=["POST"])
@need("admin")
def a_can(c, i):
    flash("Credit note " + core.cancel_invoice(c, session["user"], i, "cancelled by admin"))
    return redirect("/admin")


@app.route("/admin/pay", methods=["POST"])
@need("admin")
def a_pay(c):
    core.pay(
        c,
        session["user"],
        int(request.form["cust"]),
        core.paise(request.form["amt"]),
        request.form.get("inv") or None,
    )
    flash("Payment recorded")
    return redirect("/admin")


def invoice_pdf(c, i):
    from reportlab.pdfgen import canvas

    v = c.execute(
        "select i.*,c.name,c.gstin,c.state from invoices i join customers c on c.id=i.customer_id where i.id=?",
        (i,),
    ).fetchone()
    b = io.BytesIO()
    p = canvas.Canvas(b)
    y = [800]
    S = core.SELLER

    def t(s, dy=16, f="Helvetica"):
        p.setFont(f, 10)
        p.drawString(40, y[0], s)
        y[0] -= dy

    t(S["name"], 18, "Helvetica-Bold")
    t(f"{S['addr']}   GSTIN: {S['gstin']}", 26)
    t("TAX INVOICE" + ("   (CANCELLED)" if v["status"] != "posted" else ""), 20, "Helvetica-Bold")
    t(f"Invoice No: {v['no']}    Date: {v['ts'][:10]}    Place of supply: {v['state']}")
    t(f"Bill to: {v['name']}    GSTIN: {v['gstin'] or 'Unregistered'}", 14)
    t(f"IRN (mock): {v['irn'][:40]}...  Ack {v['ack_no']}" if v["irn"] else "", 14)
    t(
        "Item (HSN)                       Qty    Rate      Taxable    GST%   CGST     SGST     IGST",
        16,
        "Helvetica-Bold",
    )
    for l in c.execute(
        "select l.*,i.name from invoice_lines l join items i on i.id=l.product_id where invoice_id=?", (i,)
    ):
        t(
            f"{l['name'][:22]} ({l['hsn']})   {l['qty']}   {rupees(l['price'])}   {rupees(l['taxable'])}   {l['rate_bp'] / 100:g}   {rupees(l['cgst'])}   {rupees(l['sgst'])}   {rupees(l['igst'])}"
        )
    y[0] -= 10
    t(f"Taxable value: Rs {rupees(v['taxable'])}")
    for k in ("cgst", "sgst", "igst"):
        if v[k]:
            t(f"{k.upper()}: Rs {rupees(v[k])}")
    t(f"INVOICE TOTAL: Rs {rupees(v['total'])}", 16, "Helvetica-Bold")
    p.save()
    b.seek(0)
    return b


@app.route("/invoice/<int:i>.pdf")
@need("admin", "auditor", "owner")
def inv_pdf(c, i):
    return send_file(invoice_pdf(c, i), mimetype="application/pdf")


@app.route("/i/<t>.pdf")
def inv_public(t):
    try:
        i = tok.loads(t)
    except Exception:
        abort(404)
    c = core.connect()
    try:
        return send_file(invoice_pdf(c, i), mimetype="application/pdf")
    finally:
        c.close()


# ---------------- masters ----------------
@app.route("/masters")
@need("admin")
def masters(c):
    pr = c.execute("select i.id,i.name from items i where kind='fg'").fetchall()
    raw = [(r["id"], r["name"]) for r in c.execute("select * from items where kind!='fg'")]
    bom = "".join(
        f'<p><b>{e(p["name"])}</b>: '
        + ", ".join(
            f"{e(core.name(c, b['item_id']))} {units(b['qty'])}"
            for b in c.execute("select * from bom where product_id=?", (p["id"],))
        )
        + "</p>"
        for p in pr
    )
    return page(
        "<h2>Masters</h2>"
        + form(
            "/masters/item",
            '<input name=n placeholder="Name"><div class=row><select name=k><option value=raw>Raw material</option><option value=pack>Packaging</option></select><select name=u><option>kg</option><option>l</option><option>piece</option></select><input name=ro placeholder="Reorder level"></div><label><input type=checkbox name=pp style="width:auto"> Primary pack (consumed per packet: good + damaged)</label>',
            "Add material",
            "Raw / packaging item",
        )
        + form(
            "/masters/product",
            '<input name=n placeholder="Product name e.g. Murukku 500 g"><div class=row><input name=price placeholder="Price Rs/packet"><input name=hsn placeholder="HSN" value=1905><input name=gst placeholder="GST %" value=5></div><div class=row><input name=y placeholder="Yield packets/batch"><input name=ppc placeholder="Packets per carton" value=20><input name=sh placeholder="Shelf life (days)" value=90></div><select name=src><option value="">No BOM copy</option>'
            + opts(pr)
            + '</select><input name=scale placeholder="BOM scale vs source e.g. 2.5" value=1>',
            "Add product",
            "Finished product (can share another product's BOM)",
        )
        + form(
            "/masters/bom",
            f'<select name=p>{opts(pr)}</select><textarea name=t rows=6 placeholder="Flour,40,kg&#10;Cooking oil,10,l&#10;200 g pouch,200,piece"></textarea>',
            "Save BOM",
            "Set BOM per batch (item,qty,unit; g/ml are converted)",
        )
        + form(
            "/masters/customer",
            '<input name=n placeholder="Name"><input name=g placeholder="GSTIN (blank = unregistered)"><input name=s placeholder="State" value="Tamil Nadu">',
            "Add customer",
            "Customer",
        )
        + form(
            "/masters/supplier",
            '<input name=n placeholder="Name"><input name=g placeholder="GSTIN"><input name=ph placeholder="Phone">',
            "Add supplier",
            "Supplier",
        )
        + f"<div class=card><h3>Current BOMs</h3>{bom}</div>"
    )


@app.route("/masters/<what>", methods=["POST"])
@need("admin")
def m_post(c, what):
    f = request.form
    if what == "item":
        core.add_item(c, f["n"], f["k"], f["u"], core.milli(f["ro"] or 0) // 1000, 1 if f.get("pp") else 0)
    elif what == "product":
        i = core.add_product(
            c,
            f["n"],
            "packet",
            core.paise(f["price"]),
            f["hsn"],
            int(D_(f["gst"]) * 100),
            int(f["y"]),
            int(f["ppc"]),
            int(f["sh"] or 90),
        )
        if f["src"]:
            core.copy_bom(c, int(f["src"]), i, f["scale"])
    elif what == "bom":
        core.set_bom_text(c, int(f["p"]), f["t"])
    elif what == "customer":
        c.execute("insert into customers values(null,?,?,?)", (f["n"], f["g"], f["s"]))
    elif what == "supplier":
        c.execute("insert into suppliers values(null,?,?,?)", (f["n"], f["g"], f["ph"]))
    core.log(c, session["user"], f"master {what} saved: {f.get('n', '')}")
    c.commit()
    flash("Saved")
    return redirect("/masters")


from decimal import Decimal as D_


# ---------------- production ----------------
@app.route("/prod")
@need("admin", "production")
def prod(c):
    items = c.execute("select * from items where kind!='fg'").fetchall()
    pr = c.execute("select id,name from items where kind='fg'").fetchall()
    pid = request.args.get("p") or (pr[0][0] if pr else None)
    runf = ""
    if pid:
        plan = core.planned(c, int(pid), 1)
        rows = ""
        for it in items:
            if it["id"] in plan:
                rows += f'<label>{e(it["name"])} per batch {units(plan[it["id"]])} {it["unit"]}{" (blank = good + damaged)" if it["primary_pack"] else ""}</label><div class=row><input name=a{it["id"]} value="{"" if it["primary_pack"] else units(plan[it["id"]])}">{unit_sel(f"u{it['id']}", it["unit"])}</div>'
        runf = form(
            "/prod/run",
            f'<input type=hidden name=p value={pid}><label>{T("Batches")}</label><input name=b value=1>{rows}<div class=row><input name=good placeholder="{T("Good packets")}"><input name=dmg placeholder="{T("Damaged pouches")}" value=0></div>',
            T("Save run"),
            T("Production run"),
        )
    runs = ""
    for r in c.execute("select id from runs order by id desc").fetchall():
        x = core.run_report(c, r["id"])
        fl = lambda b: "<span class=f>FLAG</span>" if b else ""
        runs += (
            f'<div class=card><b>{T("Run")} {x["id"]} {e(x["product"])}</b> [{x["status"]}]: {T("yield")} {x["good"]}/{x["expected"]} ({x["yield_var"]}%) {fl(x["yield_flag"])}, {T("wastage")} {x["wastage"]} {T("packets")}, damaged pouches {x["damaged"]}<br>'
            + "<br>".join(
                f'{e(l["item"])}: {T("planned")} {units(l["planned"])}, {T("actual")} {units(l["actual"])} ({l["var"]}%) {fl(l["flag"])}'
                for l in x["lines"]
            )
            + f'<br>{T("Cost/packet")} Rs {rupees(x["cost_per_packet"])} (materials {rupees(x["material"])} + overhead {rupees(x["overhead"])}); margin Rs {rupees(x["margin"])}'
            + (
                f' <form class=i method=post action=/prod/void/{x["id"]}><button>{T("Void run")}</button></form>'
                if x["status"] == "posted"
                else ""
            )
            + "</div>"
        )
    ic = [(i["id"], f'{i["name"]} ({i["unit"]})') for i in items]
    return page(
        "<h2>"
        + T("Production")
        + "</h2>"
        + form(
            "/prod/buy",
            f'<select name=i>{opts(ic)}</select><select name=s>{opts(c.execute("select id,name from suppliers"))}</select><div class=row><input name=q placeholder="Qty"><select name=u><option>kg</option><option>g</option><option>l</option><option>ml</option><option>piece</option></select><input name=r placeholder="Rate Rs per item unit"></div><div class=row><input name=bt placeholder="Batch no (optional)"><input type=date name=ex title="Expiry date"></div>',
            T("Record purchase"),
            T("Purchase (receipt)"),
        )
        + f"<form class=card method=get><label>Product for run</label><select name=p onchange=this.form.submit()>{opts(pr, pid)}</select></form>"
        + runf
        + form(
            "/prod/oh",
            f'<select name=run>{opts([(r[0], "Run " + str(r[0])) for r in c.execute("select id from runs where status=?", ("posted",))])}</select><div class=row><input name=lab placeholder="Labour Rs"><input name=pw placeholder="Gas/power Rs"></div>',
            T("Add overheads"),
            T("Overheads for a run"),
        )
        + form(
            "/prod/adj",
            f'<select name=i>{opts(ic + [(r[0], r[1]) for r in pr])}</select><div class=row><input name=q placeholder="Qty +/- (item unit)"><input name=why placeholder="Reason"></div>',
            T("Post adjustment"),
            T("Stock adjustment"),
        )
        + runs
    )


@app.route("/prod/buy", methods=["POST"])
@need("admin", "production")
def p_buy(c):
    f = request.form
    it = c.execute("select unit from items where id=?", (f["i"],)).fetchone()[0]
    core.purchase(
        c,
        session["user"],
        int(f["i"]),
        core.to_milli(f["q"], f["u"], it),
        core.paise(f["r"]),
        int(f["s"]),
        f.get("bt", ""),
        f.get("ex", ""),
    )
    flash("Purchase recorded")
    return redirect("/prod")


@app.route("/prod/run", methods=["POST"])
@need("admin", "production")
def p_run(c):
    f = request.form
    pid, b, good, dmg = int(f["p"]), int(f["b"]), int(f["good"]), int(f["dmg"] or 0)
    act = {}
    for it in c.execute(
        "select * from items where id in (select item_id from bom where product_id=?)", (pid,)
    ).fetchall():
        v = f.get(f"a{it['id']}", "").strip()
        act[it["id"]] = (
            (good + dmg) * 1000
            if (not v and it["primary_pack"])
            else core.to_milli(v, f[f"u{it['id']}"], it["unit"])
        )
    core.produce(c, session["user"], pid, b, act, good, dmg)
    flash("Run saved; raw, packaging and finished-goods stock updated")
    return redirect("/prod")


@app.route("/prod/oh", methods=["POST"])
@need("admin", "production")
def p_oh(c):
    f = request.form
    core.add_overhead(c, session["user"], int(f["run"]), core.paise(f["lab"]), core.paise(f["pw"]))
    flash("Overheads added")
    return redirect("/prod")


@app.route("/prod/void/<int:i>", methods=["POST"])
@need("admin", "production")
def p_void(c, i):
    core.void_run(c, session["user"], i)
    flash("Run voided with reversing entries")
    return redirect("/prod")


@app.route("/prod/adj", methods=["POST"])
@need("admin", "production")
def p_adj(c):
    f = request.form
    core.adjust(c, session["user"], int(f["i"]), core.milli(f["q"]), f["why"] or "adjustment")
    flash("Adjustment posted")
    return redirect("/prod")


# ---------------- dashboard & reports ----------------
@app.route("/dashboard")
@need("admin", "owner")
def dash(c):
    d = core.dashboard(c)
    al = "".join(f"<li class=f>{e(a)}</li>" for a in d["alerts"]) or "<li class=ok>No variance alerts</li>"
    ex = "".join(f"<li class=f>{e(a)}</li>" for a in d["expiry"]) or "<li class=ok>No batch near expiry</li>"
    return page(
        f'<h2>Owner dashboard</h2><div class=card>Orders today: <b>{d["today"]}</b> | Pending orders: <b>{d["pending"]}</b> | Outstanding dues: <b>Rs {rupees(d["due"])}</b></div><div class=card><h3>Variance alerts</h3><ul>{al}</ul></div><div class=card><h3>Expiry watch (30 days)</h3><ul>{ex}</ul></div><h3>Raw & packaging stock</h3>{table(["Item", "Balance", "Reorder"], d["stock"])}<h3>Finished goods (packets)</h3>{table(["Product", "Stock"], d["fg"])}<h3>Cost per packet (latest run)</h3>{table(["Product", "Cost/packet Rs", "Margin Rs"], d["cost"])}'
    )


@app.route("/reports")
@need("admin", "production", "auditor", "owner")
def reports(c):
    return page(
        "<h2>Reports</h2><div class=card>"
        + "".join(f'<p><a href="/report/{r}">{r.replace("_", " ").title()}</a></p>' for r in core.REPORTS)
        + '</div><div class=card><h3>Tally export</h3><p><a href="/export/tally-masters.xml">Ledger masters XML</a> | <a href="/export/tally-vouchers.xml">Vouchers XML (sales, receipts, credit notes)</a></p><p>Import in Tally Prime: Import Data, masters first, then vouchers.</p></div>'
    )


@app.route("/report/<nm>")
@need("admin", "production", "auditor", "owner")
def rep(c, nm):
    frm, to, fmt = request.args.get("frm") or None, request.args.get("to") or None, request.args.get("fmt")
    h, rows = core.report(c, nm, frm, to)
    if fmt == "csv":
        s = io.StringIO()
        w = csv.writer(s)
        w.writerow(h)
        w.writerows(rows)
        return Response(
            s.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={nm}.csv"},
        )
    if fmt == "xlsx":
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.title = nm[:30]
        ws.append(h)
        [ws.append(r) for r in rows]
        b = io.BytesIO()
        wb.save(b)
        b.seek(0)
        return send_file(
            b,
            as_attachment=True,
            download_name=f"{nm}.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    if fmt == "pdf":
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
        from reportlab.lib import colors
        from reportlab.lib.styles import getSampleStyleSheet

        b = io.BytesIO()
        t = Table([h] + [[str(x) for x in r] for r in rows], repeatRows=1)
        t.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                    ("FONTSIZE", (0, 0), (-1, -1), 7),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ]
            )
        )
        SimpleDocTemplate(b, pagesize=landscape(A4)).build(
            [
                Paragraph(
                    f"{core.SELLER['name']} - {nm.replace('_', ' ').title()} ({frm or 'start'} to {to or 'today'})",
                    getSampleStyleSheet()["Heading3"],
                ),
                t,
            ]
        )
        b.seek(0)
        return send_file(b, mimetype="application/pdf")
    q = f"frm={frm or ''}&to={to or ''}"
    return page(
        f'<h2>{nm.replace("_", " ").title()}</h2><form class="card row" method=get><input type=date name=frm value="{frm or ""}"><input type=date name=to value="{to or ""}"><button>Filter</button></form><p><a href="?{q}&fmt=csv">CSV</a> | <a href="?{q}&fmt=xlsx">Excel</a> | <a href="?{q}&fmt=pdf">PDF</a></p>'
        + table(h, rows)
    )


@app.route("/visit", methods=["GET", "POST"])
@need("salesman")
def visit_page(c):
    if request.method == "POST":
        f = request.form
        core.visit(
            c, session["user"], int(f["cust"]), f.get("lat") or None, f.get("lon") or None, f.get("note", "")
        )
        flash("Visit checked in" + (" with GPS" if f.get("lat") else " (no GPS fix)"))
        return redirect("/visit")
    rows = [
        [r[0], r[1], f"{r[2]}, {r[3]}" if r[2] else "no GPS"]
        for r in c.execute(
            "select v.ts,c.name,v.lat,v.lon from visits v join customers c on c.id=v.customer_id where salesman=? order by v.id desc limit 15",
            (session["user"],),
        )
    ]
    return page(
        f'<form method=post class=card><h2>{T("Visit")}: GPS check-in</h2><select name=cust>{opts(c.execute("select id,name from customers"))}</select><input type=hidden name=lat id=lat><input type=hidden name=lon id=lon><input name=note placeholder="Note (optional)"><button>Check in</button><p id=g>Getting location...</p></form>{table(["Time", "Customer", "Location"], rows)}<script>navigator.geolocation?navigator.geolocation.getCurrentPosition(p=>{{lat.value=p.coords.latitude;lon.value=p.coords.longitude;g.textContent="GPS captured"}},()=>{{g.textContent="No GPS: check-in will be saved without location"}}):g.textContent="GPS not supported"</script>'
    )


@app.route("/export/tally-masters.xml")
@need("admin", "auditor")
def tally_m(c):
    return Response(
        core.tally_masters(c),
        mimetype="application/xml",
        headers={"Content-Disposition": "attachment; filename=tally_masters.xml"},
    )


@app.route("/export/tally-vouchers.xml")
@need("admin", "auditor")
def tally_v(c):
    return Response(
        core.tally_vouchers(c, request.args.get("frm") or None, request.args.get("to") or None),
        mimetype="application/xml",
        headers={"Content-Disposition": "attachment; filename=tally_vouchers.xml"},
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
