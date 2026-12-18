import gzip
import io
import re
import zipfile
from datetime import date

import requests

from tracker.chains.base import Chain, FileRef, PriceRecord, Store, read_rows
from tracker.clean import clean_barcode, parse_price

PAGE_URL = "https://www.plodine.hr/info-o-cijenama"
USER_AGENT = "Mozilla/5.0 (hr-price-tracker)"
ZIP_RE = re.compile(r'href="([^"]*cjenici_(\d{2})_(\d{2})_(\d{4})_[\d_]+\.zip)"')


def parse_links(html):
    links = {}
    for url, d, m, y in ZIP_RE.findall(html):
        links[date(int(y), int(m), int(d))] = url
    return sorted(links.items())


def parse_store(filename):
    parts = filename.rsplit(".", 1)[0].split("_")
    if parts[0].isdigit():
        # since 2026-12-18 names start with the OIB and have ROBA before the count
        parts = parts[1:]
    code_at = parts.index("ROBA") - 1 if "ROBA" in parts else len(parts) - 3
    code, middle = parts[code_at], parts[1:code_at]
    i = next((i for i, p in enumerate(middle) if re.fullmatch(r"\d{5}", p)), None)
    if i is None:
        return Store(code=code, type=parts[0], address=" ".join(middle), postcode="", city="")
    return Store(code=code, type=parts[0], address=" ".join(middle[:i]), postcode=middle[i],
                 city=" ".join(middle[i + 1:]))


class PlodineChain(Chain):
    name = "plodine"

    def __init__(self, session=None):
        if session is None:
            session = requests.Session()
            session.headers["User-Agent"] = USER_AGENT
        self.session = session
        self._links = None

    def _zip_links(self):
        if self._links is None:
            r = self.session.get(PAGE_URL, timeout=30)
            r.raise_for_status()
            self._links = dict(parse_links(r.text))
        return self._links

    def available_dates(self):
        return sorted(self._zip_links())

    def discover(self, day):
        url = self._zip_links().get(day)
        if not url:
            return []
        return [FileRef(url=url, filename=url.rsplit("/", 1)[-1], date=day, store=None)]

    def raw_marker(self, ref, day_dir):
        return day_dir / (ref.filename + ".done")

    def save_raw(self, content, ref, day_dir, city):
        day_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            for name in z.namelist():
                if city and parse_store(name).city != city:
                    continue
                (day_dir / (name + ".gz")).write_bytes(gzip.compress(z.read(name)))
        self.raw_marker(ref, day_dir).touch()

    def parse_store(self, filename):
        return parse_store(filename)

    def parse(self, path):
        for row in read_rows(path):
            get = lambda key: (row.get(key) or "").strip()
            yield PriceRecord(
                product_code=get("Sifra proizvoda"),
                name=get("Naziv proizvoda"),
                brand=get("Marka proizvoda") or None,
                net_quantity=get("Neto kolicina") or None,
                unit=get("Jedinica mjere") or None,
                price=parse_price(get("MPC")),
                unit_price=parse_price(get("Cijena po JM")),
                is_promo=get("Poseban oblik prodaje").upper() == "DA",
                promo_name=get("Naziv posebnog oblika prodaje") or None,
                base_price=parse_price(get("Bazna cijena")),
                lowest_30d=None,
                barcode=clean_barcode(get("Barkod")) or clean_barcode(get("EAN barkod")),
            )
