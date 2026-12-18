# System architecture

## Goal

Every day the system downloads the public price lists published by Croatian retail chains,
converts them to a common format and stores them in a database, building a price history over
time. On top of that data the user can search products, compare prices across stores, follow
price changes and check whether a promotion is a real discount.

The downloader, parsers and data cleaning are our own code (no reliance on existing projects
such as cijene-api).

## Scope by checkpoint

| Checkpoint | Content |
|---|---|
| 1 | Konzum: download, parsing, cleaning, SQLite database, CLI commands (`search`, `history`, `compare`, `stats`), Croatian/English interface |
| 2 | Promotion check, second chain (Plodine), handling the new Konzum format |
| 3 | Product matching without barcodes |
| 4 | Web interface (Flask + Chart.js), notifications, cheapest basket, statistics |

Out of scope: downloading all ~570 Konzum stores (too much data, ~1.4 GB per day). Stores are
selected in the settings by city. The initial selection is Rijeka: 5 stores (Osječka 71 SUPER,
Nikole Tesle 9, Riva 16, Vatroslava Lisinskog 2 and the online shop), all available days (~14).

## Data source: Konzum

- The page `https://www.konzum.hr/cjenici?date=YYYY-MM-DD&page=N` links to CSV files, one per
  store, for the last ~14 days.
- The file name contains the store type, address, store code and date, e.g.
  `20261126-SUPER,ŽITNA 1A 10310 IVANIĆ GRAD,0204,113241,26.11.2026, 05-24.CSV`.
- The CSV is UTF-8, ~26,000 rows and ~2.4 MB per store. Columns: name, code, brand, net
  quantity, unit, retail price, special sale (DA/NE), special sale name, unit price, barcode,
  base price.
- The "base price" (BAZNA CIJENA) is the anchor price required by the Government decisions on
  price lists (NN 101/26, NN 110/26): the regular price on 2025-05-02 for food, drinks,
  cosmetics and household goods, 2026-09-10 for categories added later, or the first day a new
  product was sold. In 99.7 % of products it equals the old "anchor price on 2025-05-02" column.
  A promotion priced above it is therefore not a fake discount, only a sign the price has risen
  since the anchor date.
- Konzum changed the format on 2026-11-17. The old format (until 2026-11-16) had separate
  columns for the promo price, the lowest price in the last 30 days and the anchor price on
  2025-05-02. The new format has a promo flag (DA/NE) and a "base price" instead. The parser
  detects the format from the header and maps both to the same record. When a chain does not
  publish the lowest 30-day price, it is computed from our own history.
- On 2026-12-09 Konzum changed format again: file names now look like
  `20261217-<OIB>,HIPERMARKET,OSJEČKA 71 51000 RIJEKA,SUPER-3271,ROBA,...` (addresses may contain
  commas) and the CSV uses `;` as the delimiter with an extra `EAN BARKOD` column. Both file name
  formats map to the same store code, so the price history continues.

## Data source: Plodine

- The page `https://www.plodine.hr/info-o-cijenama` links to one ZIP per day
  (`cjenici_DD_MM_YYYY_HH_MM_SS.zip`, ~200 MB) holding the price lists of all ~160 stores.
- Only the members whose store is in the configured city are kept (11 stores in Rijeka); the
  rest of the archive is discarded, and a `<zip>.done` marker stops it from being downloaded
  again.
- Member names look like
  `92510683607_SUPERMARKET_OSJECKA_50_51000_RIJEKA_007_ROBA_582_20261218_0330.csv`
  (OIB, type, address, postcode, city, store code, ...). Until 2026-12-17 they had no OIB and
  no `ROBA` (`HIPERMARKET_ZVONIMIROVA_3_51000_RIJEKA_061_581_17122026033004.csv`) and the
  columns were in a different order; both are read by column name and keep the same store code.
- The CSV is UTF-8 with `;` as the delimiter and prices like `,75`. The barcode is in the
  `EAN barkod` column; `Barkod` is usually empty.
- Products with the same barcode in Konzum and Plodine are linked to the same product, so
  `compare` shows both chains. The names often differ a lot, e.g. Konzum's
  "NAPITAK NES XPRESS BLACK 250ml" is Plodine's
  "NESCAFE BARISTA STYLE AMERICANO 250 ML NESTLE".

## Data flow

```
source ──► fetch ──► data/raw/<chain>/<date>/*.csv.gz
                         │
                         ▼
                      parse  (one parser per chain → PriceRecord)
                         │
                         ▼
                      clean  (numbers, units, names, brand/quantity from name)
                         │
                         ▼
                      load ──► data/tracker.db (SQLite)
                         │
                ┌────────┴────────┐
                ▼                 ▼
          CLI commands       web (checkpoint 3)
```

- Raw files are stored compressed and never modified, so processing can be re-run without
  downloading again (important because chains delete price lists older than 30 days).
- Each step can be run on its own (`fetch`, `import`) or together (`run`).
- Import is idempotent: the `import_log` table records imported files.
- If the listing for one day or a single file fails, the rest is still downloaded.

## Chains

Each chain is a class derived from a common base class:

- `available_dates()` — dates for which price lists are published
- `discover(date)` — list of files (URL, store, date) for a given day
- `parse(path)` — reads a file and yields records in the common `PriceRecord` format
- `parse_store(filename)` — store details from the file name
- `raw_marker(ref, day_dir)` and `save_raw(content, ref, day_dir, city)` — where a downloaded
  file is kept; the default stores it gzipped as is, Plodine unpacks the stores of one city
  from its daily ZIP

A new chain = one new module + an entry in the chain registry + a section in `config.toml`.
The date of a price list is the name of its day folder (`data/raw/<chain>/<date>/`), so file
names do not need to carry a date in a fixed place.

## Database

```
chains ─< stores ─< prices >─ chain_products >─ products
                                     │
                              product_matches
```

- `chains` — retail chains
- `stores` — stores (code, type, address, city)
- `chain_products` — a product as listed by one chain (code, name, brand, net quantity, unit,
  barcode, normalized name, parsed quantity)
- `products` — the shared (canonical) product; currently linked by barcode
- `product_matches` — candidate matches without a barcode, with a score and a status
  (`pending` / `confirmed` / `rejected`); used from checkpoint 2
- `prices` — one row per day, store and product: price, unit price, promo flag and name, base
  price, lowest 30-day price and anchor price (when the chain publishes them)
- `import_log` — imported files, row count, time

## Cleaning

- decimal comma/point → `float`, empty values → `NULL`
- net quantity (`0.25 l`, `1.00 kg`, `500ml`) → amount + base unit (l, kg, kom)
- names: lowercase, collapsed whitespace, diacritics removed for comparison
- brand and quantity extracted from the name (groundwork for matching without barcodes)

## Promotion check

`tracker/promotions.py` judges every product on promotion on a given day against our own
history for the same store in the previous 30 days:

- `raised_before` — the last regular price before the promotion was higher than the promo
  price, and an earlier regular price was not higher than the promo price (price raised, then
  "discounted" back)
- `not_lower` — the promo price is not below the lowest regular price in the window
- `repeated_promo` — the promo price equals a price from an earlier promotion in the window
- `published_mismatch` — the chain's published lowest 30-day price is higher than the lowest
  price we recorded
- `always_promo` — no regular price in the window at all

Since 2026-11-17 Konzum no longer publishes the lowest 30-day price, so our own history is the
only reliable source.

`stats` compares the first and last day only for the same store and only for regular
(non-promo) prices, so a promotion ending is not reported as a price rise.

## Interface language

All user-facing text lives in `tracker/i18n.py` in Croatian and English. The default is set
with `language` in `config.toml` (`hr`) and can be overridden per command with `--lang en`.
Prices and percentages follow the language convention (`1,79 €` / `€1.79`). Product names are
data and are shown as published.

## Technologies

| Purpose | Tool |
|---|---|
| language | Python 3.12 |
| HTTP | requests |
| HTML | BeautifulSoup |
| CSV | `csv` (standard library) |
| database | SQLite (`sqlite3`), plain SQL, no ORM |
| CLI | `argparse` |
| settings | `config.toml` (`tomllib`) |
| parallel downloads | `concurrent.futures.ThreadPoolExecutor` |
| tests | pytest |
| scheduling | cron |
| web (checkpoint 3) | Flask, Chart.js |

Considered and rejected: pandas (unnecessarily heavy for row-by-row reading), Scrapy (too big
for a single page of links), PostgreSQL (needs a separate server), storing only price changes
instead of daily rows (only worth it with a large number of stores).

## Project structure

```
hr-price-tracker/
├── tracker/
│   ├── __main__.py      CLI
│   ├── config.py
│   ├── i18n.py          Croatian/English texts
│   ├── fetch.py         downloading
│   ├── chains/
│   │   ├── base.py      base class, PriceRecord
│   │   ├── konzum.py
│   │   └── plodine.py
│   ├── clean.py
│   ├── db.py            schema
│   ├── load.py          import into the database
│   ├── queries.py       search, history, comparison, statistics
│   └── promotions.py    promotion check
├── tests/
│   └── fixtures/
├── scripts/daily.sh
├── docs/
├── config.toml
├── requirements.txt
└── data/                (not in git)
```
