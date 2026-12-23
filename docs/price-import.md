Import fantasy player prices

Apply migration 002 and import the BBL sample match first. The importer matches each player ID to a record in MySQL. In MySQL, the app account needs SELECT on players and SELECT and INSERT on the three snapshot tables.

## CSV format

Start with [the template](../examples/price_snapshot_template.csv). Use UTF-8, one row per player, and keep this header in order.

```csv
player_id,price_cents,positions
```

| Field       | Format                                                                |
| ----------- | --------------------------------------------------------------------- |
| player_id   | Exact Cricsheet person ID already present in MySQL                    |
| price_cents | Positive whole Australian cents. A$125,000 is 12500000 cents.         |
| positions   | One or more of BAT, BWL and WKP separated by a pipe, such as WKP\|BAT |

The [example CSV](../examples/price_snapshot_fictional.csv) uses real IDs from sample match 524920 and fictional prices and positions. For real snapshots use data you have permission to import.

## Import a snapshot

Run from the project root in Windows Command Prompt. The effective time requires a timezone offset and is stored in UTC.

```cmd
.venv\Scripts\python.exe -m cricketiq.import_prices import examples\price_snapshot_fictional.csv --season 2026-27 --source "Fictional demo" --effective-at "2026-12-20T09:00:00+11:00"
```

The command prints the snapshot ID. Invalid rows are reported by CSV line number and the transaction rolls back. An identical file with the same season, effective timestamp and source metadata returns the original snapshot ID. A different file at the same effective time is a new snapshot. The optional --source-reference records where the snapshot came from.

## Inspect the latest snapshot

```cmd
.venv\Scripts\python.exe -m cricketiq.import_prices latest --season 2026-27
```

The latest snapshot is selected by effective time and then by insertion order for ties. The command shows the source, effective time in UTC and player count. These same records can feed the comparison page in Issue #17.

## Run the tests

```cmd
set "CRICKETIQ_TEST_MYSQL=1"
.venv\Scripts\python.exe -m pytest -q tests\test_import_prices.py
set "CRICKETIQ_TEST_MYSQL="
```

The MySQL test requires migration 002 on cricketiq_test. It uses fictional records and rolls back its changes.
