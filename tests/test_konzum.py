import gzip
from datetime import date
from pathlib import Path

from tracker.chains.base import Store
from tracker.chains.konzum import KonzumChain, parse_dates, parse_links, parse_store

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE = FIXTURES / "konzum_sample.csv"
FILENAME = "20261126-SUPER,OSJEČKA 71 51000 RIJEKA,3271,113704,26.11.2026, 05-26.CSV"


def test_parse_store():
    assert parse_store(FILENAME) == Store(
        code="3271", type="SUPER", address="OSJEČKA 71", postcode="51000", city="RIJEKA"
    )


def test_parse_links_from_fixture():
    links = parse_links((FIXTURES / "konzum_page.html").read_text(encoding="utf-8"))
    assert len(links) == 3
    assert all(l.startswith("https://") and l.endswith(".CSV") for l in links)


def test_parse_links_empty_page():
    assert parse_links("<html></html>") == []


def test_parse_dates():
    html = (FIXTURES / "konzum_page.html").read_text(encoding="utf-8")
    assert parse_dates(html) == [date(2026, 11, 25), date(2026, 11, 26)]


def _records(path):
    return list(KonzumChain().parse(path))


def test_parse_sample_csv():
    records = _records(SAMPLE)
    lines = SAMPLE.read_text(encoding="utf-8").splitlines()
    assert len(records) == len(lines) - 1

    pom = next(r for r in records if "POMSTICKS" in r.name)
    assert pom.is_promo is True
    assert pom.price == 2.09
    assert pom.base_price == 1.99
    assert pom.lowest_30d is None

    assert next(r for r in records if r.name.startswith("VANILIN")).barcode is None
    assert next(r for r in records if r.name.startswith("ŽEMLJA")).price is None


def test_parse_gzip(tmp_path):
    gz = tmp_path / "sample.csv.gz"
    gz.write_bytes(gzip.compress(SAMPLE.read_bytes()))
    assert len(_records(gz)) == len(_records(SAMPLE))


class FakeResponse:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


class FakeSession:
    def __init__(self, pages):
        self.pages = pages
        self.urls = []

    def get(self, url, params=None, timeout=None):
        self.urls.append(params)
        return FakeResponse(self.pages[params["page"] - 1] if params["page"] <= len(self.pages) else "")


def test_discover_walks_pages_until_no_new_links():
    page = (FIXTURES / "konzum_page.html").read_text(encoding="utf-8")
    session = FakeSession([page, page])
    refs = KonzumChain(session=session).discover(date(2026, 11, 26))
    assert len(refs) == 3
    assert {r.store.city for r in refs} == {"IVANIĆ GRAD", "RIJEKA"}
    assert refs[0].date == date(2026, 11, 26)
    assert len(session.urls) == 2


def test_parse_old_format():
    records = _records(FIXTURES / "konzum_sample_old.csv")
    assert len(records) == 12
    keks = next(r for r in records if r.name.startswith("KEKS DOMAĆICA MEDENJACI"))
    assert keks.is_promo is True
    assert keks.price == 2.49
    assert keks.lowest_30d == 3.49
    assert keks.anchor_price == 3.49
    regular = records[0]
    assert regular.is_promo is False
    assert regular.price == 0.99
    assert regular.lowest_30d is None


NEW_FILENAME = ("20261217-62226620908,HIPERMARKET,OSJEČKA 71 51000 RIJEKA,SUPER-3271,"
                "ROBA,125710,20261217_0525.CSV")


def test_parse_store_new_filename_format():
    assert parse_store(NEW_FILENAME) == Store(
        code="3271", type="SUPER", address="OSJEČKA 71", postcode="51000", city="RIJEKA"
    )


def test_parse_semicolon_format():
    path = FIXTURES / "konzum_sample_2026_12.csv"
    records = _records(path)
    assert len(records) == len(path.read_text(encoding="utf-8").splitlines()) - 1
    first = records[0]
    assert first.name == "NEG PIĆE FRUC MULTI 1.5L PET"
    assert first.price == 1.75
    assert first.barcode == "3838945501231"
    assert first.base_price == 1.75
    assert any(r.is_promo for r in records)


def test_parse_store_new_format_address_with_comma():
    name = ("20261217-62226620908,MINIMARKET,OBALA 3, 13 20270 VELA LUKA,MALI-0799,"
            "ROBA,125453,20261217_0527.CSV")
    assert parse_store(name) == Store(
        code="0799", type="MALI", address="OBALA 3, 13", postcode="20270", city="VELA LUKA"
    )
