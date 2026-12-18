from collections import defaultdict
from datetime import date, timedelta

TOLERANCE = 0.005
REASONS = ["raised_before", "not_lower", "repeated_promo", "published_mismatch", "always_promo"]


def _reason(promo_price, lowest, regular_low, price_before, published):
    regular_was_low = regular_low is not None and regular_low <= promo_price + TOLERANCE
    if price_before is not None and price_before > promo_price and regular_was_low:
        return "raised_before"
    if promo_price >= lowest - TOLERANCE:
        if regular_low is None:
            return "always_promo"
        return "not_lower" if regular_was_low else "repeated_promo"
    if published is not None and published > lowest + TOLERANCE:
        return "published_mismatch"
    return None


def check_promotions(conn, day=None, window=30):
    if day is None:
        day = conn.execute("SELECT MAX(date) FROM prices").fetchone()[0]
    since = (date.fromisoformat(day) - timedelta(days=window)).isoformat()

    promos = conn.execute("""
        SELECT p.store_id, p.chain_product_id, p.price, p.lowest_30d,
               cp.code, cp.name, c.name AS chain, s.address AS store
        FROM prices p
        JOIN chain_products cp ON cp.id = p.chain_product_id
        JOIN chains c ON c.id = cp.chain_id
        JOIN stores s ON s.id = p.store_id
        WHERE p.date = ? AND p.is_promo = 1
    """, (day,)).fetchall()

    history = defaultdict(list)
    for h in conn.execute("""
        SELECT h.store_id, h.chain_product_id, h.date, h.price, h.is_promo
        FROM prices p
        JOIN prices h ON h.store_id = p.store_id AND h.chain_product_id = p.chain_product_id
        WHERE p.date = ? AND p.is_promo = 1 AND h.date >= ? AND h.date < ?
        ORDER BY h.date
    """, (day, since, day)):
        history[(h["store_id"], h["chain_product_id"])].append(h)

    result = {"day": day, "checked": len(promos), "no_history": 0, "flagged": []}
    for p in promos:
        rows = history[(p["store_id"], p["chain_product_id"])]
        if not rows:
            result["no_history"] += 1
            continue
        before = list(rows)
        while before and before[-1]["is_promo"]:
            before.pop()
        price_before = before[-1]["price"] if before else None
        lowest = min(r["price"] for r in rows)
        regular = [r["price"] for r in rows if not r["is_promo"]]
        regular_low = min(regular) if regular else None
        reason = _reason(p["price"], lowest, regular_low, price_before, p["lowest_30d"])
        if reason:
            result["flagged"].append({
                "code": p["code"], "name": p["name"], "chain": p["chain"], "store": p["store"],
                "promo_price": p["price"], "lowest_30d": lowest, "price_before": price_before,
                "published_lowest": p["lowest_30d"], "reason": reason,
            })
    result["flagged"].sort(key=lambda r: (REASONS.index(r["reason"]), r["name"]))
    return result
