from __future__ import annotations

import asyncio
import datetime as dt
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.db import Base, DownloadClient, ImportList, Indexer, MetadataSource, Show, Tag
from app.services.import_list_runtime import _kinorium_adapter, definition_from_row, enqueue_due_import_lists, run_import_list
from app.services.import_lists import ImportListItem, ImportListSource
from app.services.kinorium_import import KinoriumError


class FakeAdapter:
    def __init__(self, items):
        self.items = items

    async def fetch(self, _definition):
        return list(self.items), 0


class ImportListRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.engine = create_engine(f"sqlite:///{self.temp.name}/db.sqlite")
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()
        self.temp.cleanup()

    def make_row(self, **values):
        defaults = {
            "name": "Watchlist",
            "source": "tmdb_list",
            "source_id": "42",
            "api_key": "secret",
            "root_folder": f"{self.temp.name}/library",
        }
        defaults.update(values)
        row = ImportList(**defaults)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def test_definition_does_not_expose_or_drop_options(self):
        row = self.make_row(tag_ids=[3, 4], quality_profile_id=7, search_on_add=True)
        definition = definition_from_row(row)
        self.assertEqual(definition.source, ImportListSource.TMDB_LIST)
        self.assertEqual(definition.add_options.tags, (3, 4))
        self.assertEqual(definition.add_options.quality_profile_id, 7)
        self.assertTrue(definition.add_options.search_on_add)

    def test_preview_is_read_only_and_sync_adds_tagged_show(self):
        tag = Tag(name="kids")
        self.db.add(tag)
        self.db.commit()
        row = self.make_row(tag_ids=[tag.id])
        item = ImportListItem(
            media_type="movie",
            title="Arrival",
            year=2016,
            tmdb_id=329865,
            source=ImportListSource.TMDB_LIST,
            source_item_id="tmdb:329865",
        )
        adapters = {ImportListSource.TMDB_LIST: FakeAdapter([item])}

        preview = asyncio.run(run_import_list(self.db, row, dry_run=True, adapters=adapters))
        self.assertEqual(preview["add_count"], 1)
        self.assertEqual(self.db.query(Show).count(), 0)
        self.assertIsNone(row.last_synced_at)

        result = asyncio.run(run_import_list(self.db, row, adapters=adapters))
        self.assertEqual(result["added"], 1)
        show = self.db.query(Show).one()
        self.assertEqual(show.tmdb_id, 329865)
        self.assertEqual([value.name for value in show.tags], ["kids"])
        self.assertIn("Arrival (2016)", show.path)
        self.db.refresh(row)
        self.assertIsNotNone(row.last_synced_at)

    def test_existing_external_id_is_not_duplicated(self):
        self.db.add(Show(title="Localized", content_type="movie", tmdb_id=329865))
        self.db.commit()
        row = self.make_row()
        item = ImportListItem(
            media_type="movie",
            title="Arrival",
            year=2016,
            tmdb_id=329865,
            source=ImportListSource.TMDB_LIST,
            source_item_id="tmdb:329865",
        )

        result = asyncio.run(
            run_import_list(
                self.db,
                row,
                adapters={ImportListSource.TMDB_LIST: FakeAdapter([item])},
            )
        )

        self.assertEqual(result["existing_count"], 1)
        self.assertEqual(result["added"], 0)
        self.assertEqual(self.db.query(Show).count(), 1)

    def test_post_import_search_failure_does_not_mark_committed_show_failed(self):
        row = self.make_row(search_on_add=True)
        item = ImportListItem(
            media_type="movie",
            title="Arrival",
            year=2016,
            tmdb_id=329865,
            source=ImportListSource.TMDB_LIST,
            source_item_id="tmdb:329865",
        )

        with patch(
            "app.services.metadata.refresh_show_metadata",
            new=AsyncMock(side_effect=RuntimeError("metadata unavailable")),
        ):
            result = asyncio.run(
                run_import_list(
                    self.db,
                    row,
                    adapters={ImportListSource.TMDB_LIST: FakeAdapter([item])},
                )
            )

        self.assertEqual(result["added"], 1)
        self.assertEqual(result["failures"], [])
        self.assertEqual(self.db.query(Show).count(), 1)

    def test_trakt_only_item_does_not_store_unsupported_metadata_provider_id(self):
        row = self.make_row(source="trakt_list", source_id="watchlist", username="alice")
        item = ImportListItem(
            media_type="series",
            title="A Trakt-only Show",
            year=2025,
            trakt_id=12345,
            source=ImportListSource.TRAKT_LIST,
            source_item_id="trakt:12345",
        )

        result = asyncio.run(
            run_import_list(
                self.db,
                row,
                adapters={ImportListSource.TRAKT_LIST: FakeAdapter([item])},
            )
        )

        show = self.db.query(Show).one()
        self.assertEqual(result["added"], 1)
        self.assertEqual(show.metadata_source, "skyhook")
        self.assertIsNone(show.metadata_id)

    def test_kinorium_preview_and_repeated_sync_with_typed_ids(self):
        row = self.make_row(source="kinorium", source_id="https://ru.kinorium.com/user/1/collection/2/", enabled=False)
        items = [
            ImportListItem("movie", "Arrival", 2016, tmdb_id=7, source=ImportListSource.KINORIUM),
            ImportListItem("series", "Severance", 2022, tmdb_id=7, source=ImportListSource.KINORIUM),
            ImportListItem("movie", "Arrival", 2016, tmdb_id=8, source=ImportListSource.KINORIUM),
            ImportListItem("movie", "Unknown", 2020, source=ImportListSource.KINORIUM, skip_reason="No match"),
        ]
        adapters = {ImportListSource.KINORIUM: FakeAdapter(items)}
        with patch("app.services.auto_search.search_and_grab_show", new=AsyncMock()) as search:
            data = asyncio.run(run_import_list(self.db, row, dry_run=True, adapters=adapters))
            self.assertEqual(data["add_count"], 3)
            self.assertEqual(data["skip_count"], 1)
            self.assertEqual(data["entries"][-1]["reason"], "No match")
            self.assertEqual(self.db.query(Show).count(), 0)
            self.assertIsNone(row.last_synced_at)
            with self.assertRaises(KinoriumError):
                asyncio.run(run_import_list(self.db, row, adapters=adapters))
            row.enabled = True
            self.db.commit()
            self.assertEqual(asyncio.run(run_import_list(self.db, row, adapters=adapters))["added"], 3)
            self.assertEqual(asyncio.run(run_import_list(self.db, row, adapters=adapters))["added"], 0)
            search.assert_not_awaited()
        self.assertEqual(self.db.query(Show).filter(Show.monitored.is_(True)).count(), 0)
        self.assertEqual(self.db.query(Show).filter_by(tmdb_id=7).count(), 2)
        self.assertEqual(len({show.path for show in self.db.query(Show)}), 3)

    def test_kinorium_rate_limit_stops_due_lists_and_repeated_requests(self):
        row = self.make_row(source="kinorium", source_id="https://ru.kinorium.com/user/1/collection/2/")
        deadline = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=5)
        adapter = AsyncMock()
        adapter.fetch.side_effect = KinoriumError("HTTP 429", retry_at=deadline)
        adapters = {ImportListSource.KINORIUM: adapter}
        with patch("app.services.import_list_runtime._preview_retry_at", None):
            for _ in range(2):
                with self.assertRaises(KinoriumError) as failure:
                    asyncio.run(run_import_list(self.db, row, adapters=adapters))
                self.assertEqual(failure.exception.retry_at, deadline)
            self.assertEqual(enqueue_due_import_lists(self.db), 0)
        adapter.fetch.assert_awaited_once()
        self.assertEqual(row.last_result["retry_at"], deadline.isoformat())

    def test_kinorium_api_requires_activation_and_valid_url(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.api.import_lists_routes import router
        from app.database import get_db

        app = FastAPI()
        app.include_router(router)

        def database():
            with sessionmaker(bind=self.engine)() as session:
                yield session

        app.dependency_overrides[get_db] = database
        for route in router.routes:
            for dependency in route.dependant.dependencies:
                if dependency.name == "current_user":
                    app.dependency_overrides[dependency.call] = lambda: None

        base = "/api/v1/import-lists"
        data = {"name": "Watch", "source": "kinorium", "source_id": "https://example.com/"}
        with TestClient(app) as client:
            self.assertEqual(client.post(base, json=data).status_code, 422)
            data["source_id"] = "https://ru.kinorium.com/user/1/collection/2/"
            created = client.post(base, json=data)
            self.assertEqual(created.status_code, 201)
            self.assertFalse(created.json()["enabled"])
            self.assertFalse(created.json()["monitored"])
            url = f"{base}/{created.json()['id']}"
            self.assertEqual(client.post(f"{url}/sync").status_code, 409)
            with patch("app.services.import_list_runtime._kinorium_adapter", return_value=FakeAdapter([])):
                preview = client.post(f"{url}/preview")
                self.assertEqual(preview.status_code, 200)
                self.assertEqual(preview.json()["add_count"], 0)
            configured = client.patch(url, json={"search_on_add": True})
            self.assertEqual(configured.status_code, 200)
            self.assertTrue(configured.json()["monitored"])
            self.assertFalse(configured.json()["enabled"])
            configured = client.patch(url, json={"enabled": True})
            self.assertTrue(configured.json()["enabled"])
            self.assertTrue(configured.json()["search_on_add"])
            self.assertEqual(configured.json()["source_id"], "https://ru.kinorium.com/user/1/collection/movie/2/")

    def test_kinorium_uses_configured_metadata_sources_returned_as_strings(self):
        self.db.add_all([MetadataSource(name="TVDb", type="thetvdb"), MetadataSource(name="Local", type="radarr")])
        self.db.commit()
        sources = _kinorium_adapter(self.db).sources
        self.assertEqual([source for source, _ in sources["movie"]], ["thetvdb", "radarr", "tmdb"])
        self.assertEqual([source for source, _ in sources["series"]], ["thetvdb", "tmdb"])

    def test_kinorium_search_hands_release_to_download_client(self):
        from app.services.torznab import TorznabRelease

        row = self.make_row(source="kinorium", source_id="https://ru.kinorium.com/user/1/collection/2/", search_on_add=True)
        self.db.add(Indexer(name="Test", type="torznab", base_url="http://testserver"))
        self.db.add(DownloadClient(name="QB", type="qbittorrent", host="localhost", port=8080, is_default=True))
        self.db.commit()
        item = ImportListItem("movie", "Arrival", 2016, tmdb_id=329865, source=ImportListSource.KINORIUM)
        adapters = {ImportListSource.KINORIUM: FakeAdapter([item])}
        release = TorznabRelease(
            title="Arrival.2016.1080p.WEBDL", guid="arrival",
            download_url="http://testserver/arrival.torrent", page_url="http://testserver/arrival", seeders=20,
        )
        downloads = AsyncMock()
        downloads.add_torrent.return_value = "test-hash"
        downloads.get_torrent.return_value = None
        with patch("app.services.metadata.refresh_show_metadata", new=AsyncMock()), patch(
            "app.services.indexer_service.TorznabIndexerClient.search", new=AsyncMock(return_value=[release])
        ), patch("app.services.auto_search.get_client", return_value=downloads):
            result = asyncio.run(run_import_list(self.db, row, adapters=adapters))
        self.assertEqual(result["added"], 1)
        downloads.add_torrent.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
