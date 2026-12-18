# hr-price-tracker

A system for collecting, analysing and comparing product prices in Croatian retail chains.
Every day it downloads the publicly published price lists, converts them to a common format
and stores them in an SQLite database, building a price history. On top of that data you can
search products, compare prices across stores and follow price changes over time.

Project for the Scripting Languages course. The architecture is described in
[docs/architecture.md](docs/architecture.md).

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Settings (language, chains, city, number of days, paths) are in `config.toml`. Each chain
has its own section; a chain without a section is skipped. Konzum and Plodine stores in
Rijeka are currently tracked.

## Usage

```bash
python -m tracker fetch            # download price lists (data/raw/)
python -m tracker import           # import downloaded price lists (data/tracker.db)
python -m tracker run              # fetch + import

python -m tracker search trajno mlijeko dukat
python -m tracker history 3850102019526     # product code or barcode
python -m tracker compare 8445290619167     # the same barcode in both chains
python -m tracker stats
python -m tracker promos                    # check whether promotions are real discounts
```

The interface is available in Croatian (default) and English. The default is set with
`language` in `config.toml`; a single command can be run in English with `--lang en`:

```
$ python -m tracker --lang en history 3850102019526
Date        Min    Max    Promo
----------  -----  -----  -----
2026-11-12  €2.49  €2.49  yes
...
2026-11-17  €3.49  €3.49
...
2026-11-24  €2.49  €3.49  yes
2026-11-25  €2.49  €2.49  yes
```

Running `fetch` and `import` again does not duplicate data: files already downloaded are
skipped and imported files are recorded in the `import_log` table.

## Promotion check

`promos` looks at every product on promotion on a given day (default: the last day in the
database) and compares it with our own price history for the same store over the previous
30 days. A promotion is flagged when:

- the regular price was raised shortly before the promotion and the promo price only returns
  it to an earlier regular level (e.g. 2.49 € for weeks, 2.99 € the week before, then "on
  sale" for 2.49 €),
- the promo price is not lower than the lowest regular price in the last 30 days,
- the same price was already charged in an earlier promotion within the last 30 days,
- the chain publishes a lowest 30-day price that is higher than the lowest price we recorded,
- the product has been "on promotion" for the whole period with no regular price at all.

Products with no earlier history are counted but not judged.

## Scheduling

Price lists are published every morning by 8 am. To download them daily, add to `crontab -e`:

```
0 9 * * * /path/to/hr-price-tracker/scripts/daily.sh
```

Output is written to `data/daily.log`.

## Tests

```bash
pytest
```
