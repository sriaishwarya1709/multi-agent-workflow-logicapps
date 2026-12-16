import json
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path


class Conflict(Exception):
    pass


class NotFound(Exception):
    pass


class SqliteStore:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self._connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, body TEXT NOT NULL)")

    def _connect(self):
        return sqlite3.connect(self.path, timeout=15)

    def create(self, case: dict):
        with self._connect() as db:
            db.execute("INSERT INTO cases VALUES (?, ?)", (case["id"], json.dumps(case)))

    def get(self, case_id: str) -> dict:
        with self._connect() as db:
            row = db.execute("SELECT body FROM cases WHERE id = ?", (case_id,)).fetchone()
        if row is None:
            raise NotFound(case_id)
        return json.loads(row[0])

    def mutate(self, case_id: str, change: Callable[[dict], None]) -> dict:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT body FROM cases WHERE id = ?", (case_id,)).fetchone()
            if row is None:
                raise NotFound(case_id)
            case = json.loads(row[0])
            change(case)
            db.execute("UPDATE cases SET body = ? WHERE id = ?", (json.dumps(case), case_id))
        return case


class BlobStore:
    """One blob per case; ETag compare-and-swap prevents lost parallel stage updates."""

    def __init__(self, url: str, credential):
        from azure.storage.blob import BlobServiceClient

        self.container = BlobServiceClient(url, credential=credential).get_container_client("cases")

    def _blob(self, case_id):
        return self.container.get_blob_client(f"{case_id}.json")

    def create(self, case: dict):
        self._blob(case["id"]).upload_blob(json.dumps(case), overwrite=False)

    def get(self, case_id: str) -> dict:
        from azure.core.exceptions import ResourceNotFoundError

        try:
            return json.loads(self._blob(case_id).download_blob().readall())
        except ResourceNotFoundError as exc:
            raise NotFound(case_id) from exc

    def mutate(self, case_id: str, change: Callable[[dict], None]) -> dict:
        from azure.core import MatchConditions
        from azure.core.exceptions import ResourceModifiedError, ResourceNotFoundError

        blob = self._blob(case_id)
        for attempt in range(8):
            try:
                download = blob.download_blob()
                case = json.loads(download.readall())
                change(case)
                blob.upload_blob(
                    json.dumps(case),
                    overwrite=True,
                    etag=download.properties.etag,
                    match_condition=MatchConditions.IfNotModified,
                )
                return case
            except ResourceNotFoundError as exc:
                raise NotFound(case_id) from exc
            except ResourceModifiedError:
                time.sleep(0.025 * (attempt + 1))
        raise Conflict("Concurrent update contention; retry the request")
