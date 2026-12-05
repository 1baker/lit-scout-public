"""Search Europe PMC, save metadata locally, and fetch open-access article XML."""

import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest"
PMCID = re.compile(r"PMC[1-9][0-9]*")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _read(path, mime, limit):
    request = Request(BASE + path, headers={"Accept": mime, "User-Agent": "lit-scout-public/0.1"})
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        content_type = response.headers.get_content_type()
        if content_type not in ({mime, "text/xml"} if mime == "application/xml" else {mime}):
            raise ValueError("unexpected Europe PMC response format")
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Europe PMC response exceeds the size limit")
    return data


def search(query, limit=20):
    if not query.strip() or len(query.encode("utf-8")) > 500 or not 1 <= limit <= 100:
        raise ValueError("provide a nonempty query up to 500 bytes and a limit from 1 to 100")
    params = urlencode({"query": query, "format": "json", "resultType": "lite", "pageSize": limit})
    payload = json.loads(_read("/search?" + params, "application/json", 2_000_000))
    if not isinstance(payload, dict):
        raise ValueError("unexpected Europe PMC search result")
    results = payload.get("resultList")
    if not isinstance(results, dict) or not isinstance(results.get("result"), list):
        raise ValueError("unexpected Europe PMC search result")

    works = []
    for row in results["result"][:limit]:
        if not isinstance(row, dict) or any(
            not isinstance(row.get(field), str) or not row[field] for field in ("source", "id")
        ):
            continue
        work = {"source": row["source"], "id": row["id"]}
        for field in ("title", "authorString", "pubYear", "doi", "pmcid"):
            value = row.get(field)
            work[field] = value if isinstance(value, str) else None
        work["open_access"] = row.get("isOpenAccess") == "Y"
        works.append(work)
    return works


def save(db_path, works):
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS works (
                source TEXT NOT NULL, id TEXT NOT NULL, title TEXT, authorString TEXT,
                pubYear TEXT, doi TEXT, pmcid TEXT, open_access INTEGER NOT NULL,
                PRIMARY KEY (source, id)
            )
        """)
        db.executemany("""
            INSERT INTO works (source, id, title, authorString, pubYear, doi, pmcid, open_access)
            VALUES (:source, :id, :title, :authorString, :pubYear, :doi, :pmcid, :open_access)
            ON CONFLICT (source, id) DO UPDATE SET
                title=excluded.title, authorString=excluded.authorString, pubYear=excluded.pubYear,
                doi=excluded.doi, pmcid=excluded.pmcid, open_access=excluded.open_access
        """, works)


def fetch(db_path, pmcid, output):
    if not PMCID.fullmatch(pmcid):
        raise ValueError("provide a PMCID such as PMC123456")
    uri = Path(db_path).absolute().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        saved = db.execute(
            "SELECT 1 FROM works WHERE pmcid=? AND open_access=1 LIMIT 1", (pmcid,),
        ).fetchone()
    if saved is None:
        raise ValueError("save an open-access result for that PMCID before fetching")

    output = Path(output)
    if os.path.lexists(output):
        raise FileExistsError("output already exists")
    data = _read(f"/{pmcid}/fullTextXML", "application/xml", 20_000_000)
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as file:
        staged = Path(file.name)
        try:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
            os.link(staged, output)
        finally:
            staged.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    search_cmd = commands.add_parser("search", help="search and optionally save metadata")
    search_cmd.add_argument("query")
    search_cmd.add_argument("--limit", type=int, default=20)
    search_cmd.add_argument("--save", type=Path, metavar="DB")
    fetch_cmd = commands.add_parser("fetch", help="fetch XML for a saved open-access PMCID")
    fetch_cmd.add_argument("--db", type=Path, required=True)
    fetch_cmd.add_argument("pmcid")
    fetch_cmd.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "search":
            works = search(args.query, args.limit)
            if args.save is not None:
                save(args.save, works)
            print(json.dumps(works, indent=2))
        else:
            fetch(args.db, args.pmcid, args.output)
    except FileExistsError:
        parser.exit(1, "Output already exists. Choose a new file.\n")
    except (OSError, sqlite3.Error):
        parser.exit(1, "Europe PMC or local storage was unavailable.\n")
    except (ValueError, RecursionError):
        parser.exit(1, "Invalid input, unavailable open-access record, or unexpected provider response.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
