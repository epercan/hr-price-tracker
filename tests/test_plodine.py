import gzip
import io
import zipfile
from datetime import date
from pathlib import Path

from tracker.chains.base import FileRef, Store
from tracker.chains.plodine import PlodineChain, parse_links, parse_store

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE = FIXTURES / "plodine_sample.csv"
RIJEKA = "92510683607_SUPERMARKET_OSJECKA_50_51000_RIJEKA_007_ROBA_582_20261218_0330.csv"
ZAGREB = "92510683607_HIPERMARKET_AVENIJA_DUBROVNIK_15_10000_ZAGREB_098_ROBA_582_20261218_0330.csv"
KAFIC = "92510683607_KAFIC_RIJEKA_MARTINA_KONTUSA_KAFIC_RIJEKA_K108_ROBA_31_20261218_0336.csv"


def test_parse_store():
    assert parse_store(RIJEKA) == Store(
        code="007", type="SUPERMARKET", address="OSJECKA 50", postcode="51000", city="RIJEKA"
    )


def test_parse_store_without_postcode():
    assert parse_store(KAFIC).city == ""


def test_parse_links_and_dates():
    html = (FIXTURES / "plodine_page.html").read_text(encoding="utf-8")
    links = parse_links(html)
    assert [d for d, _ in links] == [date(2026, 12, 17), date(2026, 12, 18)]
    assert links[1][1].endswith("cjenici_18_12_2026_07_00_01.zip")


def test_parse_sample():
    records = list(PlodineChain().parse(SAMPLE))
    assert len(records) == len(SAMPLE.read_text(encoding="utf-8").splitlines()) - 1

    jamnica = next(r for r in records if r.name == "VODA JAMNICA 1 L BOCA")
    assert jamnica.price == 0.75
    assert jamnica.base_price == 0.69
    assert jamnica.barcode == "3859888152014"
    assert jamnica.net_quantity == "1 L"
    assert jamnica.is_promo is False

    cola = next(r for r in records if r.name == "COCA COLA 2 L PET")
    assert cola.is_promo is True
    assert cola.promo_name == "Akcija"

    pasteta = next(r for r in records if r.name.startswith("PASTETA JETRENA"))
    assert pasteta.price == 0.37
    assert pasteta.barcode is None


def make_zip(*names):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name in names:
            z.writestr(name, SAMPLE.read_bytes())
    return buf.getvalue()


def zip_ref():
    return FileRef(url="https://www.plodine.hr/cjenici/cjenici_18_12_2026_07_00_01.zip",
                   filename="cjenici_18_12_2026_07_00_01.zip", date=date(2026, 12, 18), store=None)


def test_save_raw_keeps_only_city(tmp_path):
    chain = PlodineChain()
    ref = zip_ref()
    chain.save_raw(make_zip(RIJEKA, ZAGREB, KAFIC), ref, tmp_path, "RIJEKA")
    saved = sorted(p.name for p in tmp_path.glob("*.gz"))
    assert saved == [RIJEKA + ".gz"]
    assert gzip.decompress((tmp_path / (RIJEKA + ".gz")).read_bytes()) == SAMPLE.read_bytes()
    assert chain.raw_marker(ref, tmp_path).exists()


def test_import_and_compare_across_chains(tmp_path):
    from tests.conftest import RIJEKA as KONZUM_RIJEKA, write_raw
    from tracker.chains.konzum import KonzumChain
    from tracker.db import connect
    from tracker.load import import_all
    from tracker.queries import compare

    write_raw(tmp_path, KONZUM_RIJEKA)
    day_dir = tmp_path / "raw" / "plodine" / "2026-11-26"
    day_dir.mkdir(parents=True)
    (day_dir / (RIJEKA + ".gz")).write_bytes(gzip.compress(SAMPLE.read_bytes()))

    conn = connect(tmp_path / "test.db")
    import_all(conn, KonzumChain(), tmp_path)
    import_all(conn, PlodineChain(), tmp_path)

    rows = compare(conn, "8445290619167")
    assert [(r["chain"], r["price"]) for r in rows] == [("konzum", 1.79), ("plodine", 1.79)]
    assert {r["name"] for r in rows} == {"NAPITAK NES XPRESS BLACK 250ml",
                                         "NESCAFE BARISTA STYLE AMERICANO 250 ML NESTLE"}


def test_parse_store_old_name_format():
    assert parse_store("HIPERMARKET_ZVONIMIROVA_3_51000_RIJEKA_061_581_17122026033004.csv") == Store(
        code="061", type="HIPERMARKET", address="ZVONIMIROVA 3", postcode="51000", city="RIJEKA"
    )
