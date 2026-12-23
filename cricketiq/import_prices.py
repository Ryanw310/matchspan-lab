import argparse
import csv
import hashlib
import io
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from mysql.connector import Error, IntegrityError, errorcode

from cricketiq.db import connect_db


HEADER = ["player_id", "price_cents", "positions"]
POSITIONS = {"BAT", "BWL", "WKP"}
MAX_PRICE_CENTS = 4_294_967_295


def parse_price_row(fields, seen):
    if len(fields) != len(HEADER):
        raise ValueError("expected exactly three columns.")

    player_id, price_text, position_text = (field.strip() for field in fields)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", player_id):
        raise ValueError("invalid player_id.")
    if player_id in seen:
        raise ValueError(f"duplicate player_id {player_id}.")
    seen.add(player_id)

    if (not re.fullmatch(r"\d{1,10}", price_text, flags=re.ASCII)
            or not 0 < int(price_text) <= MAX_PRICE_CENTS):
        raise ValueError(f"price_cents must be a positive whole number up to {MAX_PRICE_CENTS}.")

    positions = [position.strip().upper() for position in position_text.split("|")]
    unique_positions = set(positions)
    if not unique_positions <= POSITIONS or len(positions) != len(unique_positions):
        raise ValueError("use unique BAT, BWL or WKP positions separated by |.")

    return player_id, int(price_text), positions


def parse_prices(raw):
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    rows = []
    errors = []
    seen = set()
    line = 1
    try:
        if next(reader, None) != HEADER:
            raise ValueError("Row 1: expected player_id,price_cents,positions.")
        line = reader.line_num + 1
        for fields in reader:
            if fields:
                try:
                    rows.append((line, *parse_price_row(fields, seen)))
                except ValueError as exc:
                    errors.append(f"Row {line}: {exc}")
            line = reader.line_num + 1
    except csv.Error as exc:
        raise ValueError(f"Row {line}: malformed CSV ({exc}).") from exc

    if not rows and not errors:
        errors.append("Row 2: include at least one player.")
    return rows, errors


def parse_effective_at(value):
    try:
        if "T" not in value:
            raise ValueError
        timestamp = datetime.fromisoformat(value)
        if timestamp.tzinfo is None or timestamp.microsecond:
            raise ValueError
        return timestamp.astimezone(UTC).replace(tzinfo=None)
    except (ValueError, OverflowError) as exc:
        raise ValueError("Use an ISO timestamp with a timezone offset and whole seconds.") from exc


def snapshot_metadata(season, source, effective_at, source_reference):
    source = source.strip()
    if not re.fullmatch(r"\d{4}-\d{2}", season, flags=re.ASCII):
        raise ValueError("Season must use YYYY-YY, for example 2026-27.")
    if not 1 <= len(source) <= 100:
        raise ValueError("Source name must contain 1 to 100 characters.")
    if source_reference and len(source_reference.encode("utf-8")) > 65535:
        raise ValueError("Source reference is too long.")
    return source, parse_effective_at(effective_at)


def unmatched_player_errors(cursor, rows):
    errors = []
    for line, player_id, _, _ in rows:
        cursor.execute("SELECT player_id FROM players WHERE player_id = %s", (player_id,))
        player = cursor.fetchone()
        if player is None or player[0] != player_id:
            errors.append(f"Row {line}: unmatched player_id {player_id}.")
    return errors


def import_prices(connection, raw, season, source, effective_at, source_reference=None):
    """Validate and insert one snapshot. The caller commits or rolls back."""
    source, effective = snapshot_metadata(season, source, effective_at, source_reference)
    rows, errors = parse_prices(raw)
    checksum = hashlib.sha256(raw).hexdigest()

    with connection.cursor() as cursor:
        errors.extend(unmatched_player_errors(cursor, rows))
        if errors:
            raise ValueError("\n".join(errors))

        try:
            cursor.execute(
                """
                INSERT INTO price_snapshots (
                    season, source_name, source_reference, effective_at, file_checksum
                ) VALUES (%s, %s, %s, %s, %s)
                """,
                (season, source, source_reference, effective, checksum),
            )
        except IntegrityError as exc:
            if exc.errno != errorcode.ER_DUP_ENTRY:
                raise
            cursor.execute(
                """
                SELECT snapshot_id, source_name, source_reference
                FROM price_snapshots
                WHERE season = %s AND effective_at = %s AND file_checksum = %s
                FOR UPDATE
                """,
                (season, effective, checksum),
            )
            existing = cursor.fetchone()
            if existing is None:
                raise
            snapshot_id, saved_source, saved_reference = existing
            if (saved_source, saved_reference) != (source, source_reference):
                raise ValueError(
                    f"Snapshot {snapshot_id} already has different source metadata."
                ) from exc
            return snapshot_id, False

        snapshot_id = cursor.lastrowid
        cursor.executemany(
            "INSERT INTO fantasy_prices (snapshot_id, player_id, price_cents) VALUES (%s, %s, %s)",
            [(snapshot_id, player_id, price) for _, player_id, price, _ in rows],
        )
        cursor.executemany(
            "INSERT INTO position_eligibility (snapshot_id, player_id, position) VALUES (%s, %s, %s)",
            [
                (snapshot_id, player_id, position)
                for _, player_id, _, positions in rows
                for position in positions
            ],
        )
        return snapshot_id, True


def latest_snapshot(connection, season):
    with connection.cursor(dictionary=True) as cursor:
        cursor.execute(
            """
            SELECT s.snapshot_id, s.source_name, s.source_reference, s.effective_at,
                   (SELECT COUNT(*) FROM fantasy_prices p
                    WHERE p.snapshot_id = s.snapshot_id) AS player_count
            FROM price_snapshots s
            WHERE s.season = %s
            ORDER BY s.effective_at DESC, s.snapshot_id DESC
            LIMIT 1
            """,
            (season,),
        )
        return cursor.fetchone()


def main():
    parser = argparse.ArgumentParser(description="Import or inspect fantasy price snapshots.")
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("import")
    ingest.add_argument("csv_path", type=Path)
    ingest.add_argument("--season", required=True)
    ingest.add_argument("--source", required=True)
    ingest.add_argument("--effective-at", required=True)
    ingest.add_argument("--source-reference")
    latest = commands.add_parser("latest")
    latest.add_argument("--season", required=True)
    args = parser.parse_args()

    try:
        with connect_db() as connection:
            if args.command == "import":
                try:
                    snapshot_id, created = import_prices(
                        connection, args.csv_path.read_bytes(), args.season, args.source,
                        args.effective_at, args.source_reference,
                    )
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise
                message = "Imported" if created else "Already imported"
                print(f"{message}: snapshot {snapshot_id}.")
            else:
                snapshot = latest_snapshot(connection, args.season)
                if snapshot is None:
                    print(f"No price snapshots for {args.season}.")
                else:
                    effective = snapshot["effective_at"].replace(tzinfo=UTC).isoformat()
                    print(f"Snapshot {snapshot['snapshot_id']} · {args.season}")
                    print(f"Effective (UTC): {effective}")
                    print(f"Source: {snapshot['source_name']}")
                    if snapshot["source_reference"]:
                        print(f"Reference: {snapshot['source_reference']}")
                    print(f"Players: {snapshot['player_count']}")
    except (Error, OSError, ValueError, KeyError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())