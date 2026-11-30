"""Loads section-5 master data and demo users. Run: python seed.py"""

import core
from datetime import date, timedelta
from werkzeug.security import generate_password_hash as h


def seed(c):
    for u, r in [
        ("sales_a", "salesman"),
        ("sales_b", "salesman"),
        ("admin", "admin"),
        ("prod", "production"),
        ("auditor", "auditor"),
        ("owner", "owner"),
    ]:
        c.execute("insert or ignore into users values(null,?,?,?)", (u, h("demo123"), r))
    ids = {}
    for n, k, u, q, rate, ro, pp in [
        ("Flour", "raw", "kg", 100, 42, 50, 0),
        ("Cooking oil", "raw", "l", 30, 140, 10, 0),
        ("Salt and spice mix", "raw", "kg", 5, 200, 2, 0),
        ("200 g pouch", "pack", "piece", 500, 2.5, 200, 1),
        ("Carton (20 packets)", "pack", "piece", 30, 15, 10, 0),
    ]:
        ids[n] = core.add_item(c, n, k, u, ro, pp)
        core.opening(c, ids[n], core.milli(q), core.paise(q * rate))
    m = ids["Murukku 200 g"] = core.add_product(
        c, "Murukku 200 g", "packet", core.paise(50), "1905", 500, 200, 20, 90
    )
    core.opening(
        c, m, core.milli(50), core.paise(50 * 30), "OPEN-FG", (date.today() + timedelta(days=45)).isoformat()
    )  # opening FG valued at assumed Rs30/packet
    core.set_bom_text(
        c,
        m,
        "Flour,40,kg\nCooking oil,10,l\nSalt and spice mix,1.2,kg\n200 g pouch,200,piece\nCarton (20 packets),10,piece",
    )
    c.execute("insert into customers values(null,'Retailer A','33AAAAA0000A1Z5','Tamil Nadu')")
    c.execute("insert into customers values(null,'Distributor B','29BBBBB0000B1Z5','Karnataka')")
    c.execute("insert into suppliers values(null,'Local Flour Mill','33CCCCC0000C1Z5','9000000000')")
    c.commit()
    return ids


if __name__ == "__main__":
    c = core.connect()
    if not c.execute("select count(*) from items").fetchone()[0]:
        seed(c)
        print("seeded; logins sales_a/sales_b/admin/prod/auditor/owner, password demo123")
