from datetime import date, timedelta

import pytest

from tracker.db import connect
from tracker.promotions import check_promotions

START = date(2026, 12, 1)


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "test.db")
    conn.execute("INSERT INTO chains (id, name) VALUES (1, 'konzum')")
    conn.execute("INSERT INTO stores (id, chain_id, code, type, address, city) "
                 "VALUES (1, 1, '3271', 'SUPER', 'OSJEČKA 71', 'RIJEKA')")
    conn.execute("INSERT INTO chain_products (id, chain_id, code, name, name_norm) "
                 "VALUES (1, 1, '91033561', 'KEKS DOMAĆICA', 'keks domacica')")
    return conn


def add_prices(conn, prices, start=START, published_lowest=None):
    for i, (price, promo) in enumerate(prices):
        conn.execute(
            "INSERT INTO prices (store_id, chain_product_id, date, price, is_promo, lowest_30d) "
            "VALUES (1, 1, ?, ?, ?, ?)",
            ((start + timedelta(days=i)).isoformat(), price, int(promo),
             published_lowest if promo else None),
        )
    return (start + timedelta(days=len(prices) - 1)).isoformat()


def test_flags_price_raised_before_promo(conn):
    day = add_prices(conn, [(2.49, False)] * 5 + [(2.99, False)] * 5 + [(2.49, True)] * 2)
    result = check_promotions(conn, day)
    assert result["checked"] == 1
    [row] = result["flagged"]
    assert row["reason"] == "raised_before"
    assert row["price_before"] == 2.99
    assert row["lowest_30d"] == 2.49
    assert row["promo_price"] == 2.49


def test_real_discount_not_flagged(conn):
    day = add_prices(conn, [(2.99, False)] * 10 + [(1.99, True)])
    assert check_promotions(conn, day)["flagged"] == []


def test_not_lower_without_raise(conn):
    day = add_prices(conn, [(1.99, False)] * 5 + [(1.99, True)])
    [row] = check_promotions(conn, day)["flagged"]
    assert row["reason"] == "not_lower"


def test_no_history_counted(conn):
    day = add_prices(conn, [(1.99, True)])
    result = check_promotions(conn, day)
    assert result["no_history"] == 1
    assert result["flagged"] == []


def test_published_lowest_mismatch(conn):
    day = add_prices(conn, [(2.00, False)] * 5 + [(1.80, True)], published_lowest=2.50)
    [row] = check_promotions(conn, day)["flagged"]
    assert row["reason"] == "published_mismatch"
    assert row["published_lowest"] == 2.50


def test_window_ignores_old_prices(conn):
    add_prices(conn, [(1.00, False)], start=START - timedelta(days=40))
    day = add_prices(conn, [(2.99, False)] * 5 + [(1.99, True)])
    assert check_promotions(conn, day)["flagged"] == []


def test_defaults_to_last_date(conn):
    add_prices(conn, [(2.49, False)] * 3 + [(2.49, True)])
    assert check_promotions(conn)["day"] == "2026-12-04"


def test_always_on_promo(conn):
    day = add_prices(conn, [(1.99, True)] * 10)
    [row] = check_promotions(conn, day)["flagged"]
    assert row["reason"] == "always_promo"
    assert row["price_before"] is None


def test_flagged_sorted_by_reason(conn):
    conn.execute("INSERT INTO chain_products (id, chain_id, code, name, name_norm) "
                 "VALUES (2, 1, '2', 'B', 'b')")
    day = add_prices(conn, [(1.99, True)] * 3)
    for i, price in enumerate([2.49, 2.99, 2.49]):
        conn.execute("INSERT INTO prices (store_id, chain_product_id, date, price, is_promo) "
                     "VALUES (1, 2, ?, ?, ?)",
                     ((START + timedelta(days=i)).isoformat(), price, int(i == 2)))
    reasons = [r["reason"] for r in check_promotions(conn, day)["flagged"]]
    assert reasons == ["raised_before", "always_promo"]


def test_repeated_promo_is_not_raised_before(conn):
    day = add_prices(conn, [(1.84, True)] * 3 + [(3.69, False)] * 5 + [(1.84, True)])
    [row] = check_promotions(conn, day)["flagged"]
    assert row["reason"] == "repeated_promo"
    assert row["price_before"] == 3.69
