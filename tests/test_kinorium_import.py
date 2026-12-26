from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from html import escape
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from app.services.import_lists import ImportListDefinition, ImportListSource
from app.services.kinorium_import import KinoriumAdapter, KinoriumError, kinorium_list_url
from app.services.metadata import MetadataResult, MetadataShowDetails


LIST_URL = "https://ru.kinorium.com/user/1/collection/movie/2/"


def card(id_, title, original, year, kind="Фильм"):
    serial = '<span class="status-list__serial_text">Сериал</span>' if kind == "Сериал" else ""
    return (
        f'<div class="item" rel="movie_{id_}">'
        f'<img class="movie-list-poster" alt="{kind} «{escape(title)}»">'
        f'<span class="title">{escape(title)}</span>{serial}'
        f'<span class="filmList__small-text">{escape(original)}, {year}</span></div>'
    )


def page(total, *cards):
    return (
        '<a href="/user/1/collection/movie/2/" class="clearfix active nolink">'
        f'<span class="counter">{total}</span></a>'
        f'<div class="collectionList filmList">{"".join(cards)}</div>'
    )


class KinoriumImportTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.definition = ImportListDefinition(1, "Watch", ImportListSource.KINORIUM, LIST_URL)
        self.metadata = AsyncMock()
        self.metadata.search.side_effect = self.search
        self.metadata.get_details.side_effect = self.details

    async def search(self, query):
        data = {
            "Arrival": ("movie:7", "Прибытие", 2016, "movie"),
            "Severance": ("tv:7", "Разделение", 2022, "series"),
        }
        if query not in data:
            return []
        id_, title, year, kind = data[query]
        return [MetadataResult(id_, title, year, content_type=kind, original_title=query)]

    async def details(self, id_):
        return MetadataShowDetails(id_, id_, tmdb_id=7)

    def adapter(self, pages):
        def respond(request):
            self.assertIn("Mozilla/", request.headers["User-Agent"])
            self.assertIn("ru-RU", request.headers["Accept-Language"])
            self.assertIn("text/html", request.headers["Accept"])
            return pages.pop(0)

        transport = httpx.MockTransport(respond)
        return KinoriumAdapter(
            {"movie": [("tmdb", self.metadata)], "series": [("tmdb", self.metadata)]},
            self.metadata, transport=transport,
        )

    def test_url_normalized_and_other_hosts_rejected(self):
        self.assertEqual(kinorium_list_url("https://ru.kinorium.com/user/1/collection/2"), LIST_URL)
        for url in ("http://ru.kinorium.com/user/1/collection/2/", "https://example.com/user/1/collection/2/",
                    LIST_URL + "?page=2", "https://name@ru.kinorium.com/user/1/collection/2/"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                kinorium_list_url(url)

    async def test_mixed_page_and_unmatched_entry(self):
        response = httpx.Response(200, text=page(3,
            card(10, "Прибытие", "Arrival", 2016),
            card(11, "Разделение", "Severance", 2022, "Сериал"),
            card(12, "Неизвестный", "Unknown Title", 2020),
        ))
        items, invalid = await self.adapter([response]).fetch(self.definition)
        self.assertEqual(invalid, 0)
        self.assertEqual([(item.media_type, item.tmdb_id) for item in items], [
            ("movie", 7), ("series", 7), ("movie", None),
        ])
        self.assertTrue(items[-1].skip_reason)

    async def test_ambiguous_candidates_do_not_import(self):
        self.metadata.search.side_effect = None
        self.metadata.search.return_value = [
            MetadataResult("movie:7", "Arrival", 2016, content_type="movie"),
            MetadataResult("movie:8", "Arrival", 2016, content_type="movie"),
        ]
        # Without credits on both sides, neither candidate can be confirmed.
        response = httpx.Response(200, text=page(1, card(10, "Прибытие", "Arrival", 2016)))
        items, _ = await self.adapter([response, httpx.Response(200, text="<html></html>")]).fetch(self.definition)
        self.assertTrue(items[0].skip_reason)

    async def test_ambiguous_source_falls_back_to_confirmed_match(self):
        first = AsyncMock()
        first.search.return_value = [
            MetadataResult(key, "Arrival", 2016, content_type="movie") for key in ("a", "b")
        ]
        adapter = self.adapter([
            httpx.Response(200, text=page(1, card(10, "Прибытие", "Arrival", 2016))),
            httpx.Response(200, text="<html></html>"),
        ])
        adapter.sources["movie"].insert(0, ("radarr", first))
        items, _ = await adapter.fetch(self.definition)
        self.assertEqual(items[0].metadata_source, "tmdb")
        self.assertIsNone(items[0].skip_reason)

    async def test_bounded_parallel_resolution_preserves_order(self):
        active = peak = 0

        async def resolve(http, entry, definition):
            nonlocal active, peak
            active += 1
            peak = max(active, peak)
            await asyncio.sleep(0.01 if entry.id == "1" else 0)
            active -= 1
            return entry.id

        body = page(10, *(card(i, "Прибытие", "Arrival", 2016) for i in range(1, 11)))
        adapter = self.adapter([httpx.Response(200, text=body)])
        with patch.object(adapter, "_resolve", side_effect=resolve):
            items, _ = await adapter.fetch(self.definition)
        self.assertEqual(peak, 4)
        self.assertEqual(items, [str(i) for i in range(1, 11)])

    async def test_resolution_error_cancels_pending_requests(self):
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def resolve(http, entry, definition):
            if entry.id == "1":
                await started.wait()
                raise KinoriumError("rate limit")
            started.set()
            try:
                await asyncio.Future()
            finally:
                stopped.set()

        body = page(2, *(card(i, "Прибытие", "Arrival", 2016) for i in (1, 2)))
        adapter = self.adapter([httpx.Response(200, text=body)])
        with patch.object(adapter, "_resolve", side_effect=resolve), self.assertRaisesRegex(KinoriumError, "rate limit"):
            await asyncio.wait_for(adapter.fetch(self.definition), timeout=2)
        self.assertTrue(stopped.is_set())

    async def test_missing_page_does_not_resolve_or_import_anything(self):
        first = page(51, *(card(i, "Прибытие", "Arrival", 2016) for i in range(1, 51)))
        with self.assertRaises(KinoriumError):
            await self.adapter([httpx.Response(200, text=first), httpx.Response(404)]).fetch(self.definition)
        self.metadata.search.assert_not_awaited()

    async def test_truncated_collection_does_not_resolve_anything(self):
        html = page(2, card(10, "Прибытие", "Arrival", 2016), card(11, "Разделение", "Severance", 2022))
        truncated = html.rsplit('<span class="title">', 1)[0]
        with self.assertRaises(KinoriumError):
            await self.adapter([httpx.Response(200, text=truncated)]).fetch(self.definition)
        self.metadata.search.assert_not_awaited()

    async def test_empty_list_and_login_page_are_distinct(self):
        self.assertEqual(await self.adapter([httpx.Response(200, text=page(0))]).fetch(self.definition), ([], 0))
        with self.assertRaises(KinoriumError):
            await self.adapter([httpx.Response(200, text="<html>Login</html>")]).fetch(self.definition)

    async def test_second_page_is_read_when_counter_exceeds_page_size(self):
        first = page(51, *(card(i, "Прибытие", "Arrival", 2016) for i in range(1, 51)))
        last = page(51, card(51, "Разделение", "Severance", 2022, "Сериал"))
        with patch("app.services.kinorium_import.asyncio.wait_for", wraps=asyncio.wait_for) as wait:
            items, _ = await self.adapter([
                httpx.Response(200, text=first), httpx.Response(200, text=last),
            ]).fetch(self.definition)
        self.assertGreater(wait.await_args_list[-1].kwargs["timeout"], 240)
        self.assertEqual(len(items), 51)
        self.assertEqual(items[-1].media_type, "series")

    async def test_duplicate_cards_are_returned_once(self):
        repeated = card(10, "Прибытие", "Arrival", 2016)
        html = page(3, repeated, repeated, card(11, "Разделение", "Severance", 2022, "Сериал"))
        items, _ = await self.adapter([httpx.Response(200, text=html)]).fetch(self.definition)
        self.assertEqual([item.source_item_id for item in items], ["10", "11"])

    async def test_repeated_full_page_is_rejected(self):
        first = page(100, *(card(i, "Прибытие", "Arrival", 2016) for i in range(1, 51)))
        with self.assertRaises(KinoriumError):
            await self.adapter([
                httpx.Response(200, text=first), httpx.Response(200, text=first),
            ]).fetch(self.definition)
        self.metadata.search.assert_not_awaited()

    async def test_overlapping_pages_are_rejected(self):
        first = page(51, *(card(i, "Прибытие", "Arrival", 2016) for i in range(1, 51)))
        last = page(51, card(50, "Прибытие", "Arrival", 2016))
        with self.assertRaises(KinoriumError):
            await self.adapter([
                httpx.Response(200, text=first), httpx.Response(200, text=last),
            ]).fetch(self.definition)
        self.metadata.search.assert_not_awaited()

    async def test_film_director_disambiguates_same_title_and_year(self):
        self.metadata.search.side_effect = None
        self.metadata.search.return_value = [
            MetadataResult("movie:7", "Arrival", 2016, content_type="movie"),
            MetadataResult("movie:8", "Arrival", 2016, content_type="movie"),
        ]
        self.metadata.get_details.side_effect = [
            MetadataShowDetails("movie:7", "Arrival", tmdb_id=7),
            MetadataShowDetails("movie:8", "Arrival", tmdb_id=8),
        ]
        self.metadata.get_credit_names.side_effect = [
            (["A Director"], []), (["Denis Villeneuve"], []),
        ]
        credits = '<script type="application/ld+json">{"director":[{"additionalName":"Denis Villeneuve"}]}</script>'
        response = httpx.Response(200, text=page(1, card(10, "Прибытие", "Arrival", 2016)))
        items, _ = await self.adapter([response, httpx.Response(200, text=credits)]).fetch(self.definition)
        calls = self.metadata.get_credit_names.await_args_list
        self.assertIs(calls[0].args[0], calls[1].args[0])
        self.assertEqual(items[0].tmdb_id, 8)
        self.assertIsNone(items[0].skip_reason)

    async def test_rate_limit_exposes_retry_after(self):
        start = datetime.now(timezone.utc)
        with self.assertRaises(KinoriumError) as failure:
            await self.adapter([httpx.Response(429, headers={"Retry-After": "600"})]).fetch(self.definition)
        self.assertGreaterEqual((failure.exception.retry_at - start).total_seconds(), 600)

    async def test_metadata_rate_limit_defers_import(self):
        request = httpx.Request("GET", "https://metadata.example/")
        response = httpx.Response(429, request=request, headers={"Retry-After": "600"})
        self.metadata.search.side_effect = httpx.HTTPStatusError("Rate limited", request=request, response=response)
        html = page(1, card(10, "Прибытие", "Arrival", 2016))
        start = datetime.now(timezone.utc)
        with self.assertRaises(KinoriumError) as failure:
            await self.adapter([httpx.Response(200, text=html)]).fetch(self.definition)
        self.assertGreaterEqual((failure.exception.retry_at - start).total_seconds(), 600)

    async def test_empty_fallback_does_not_hide_metadata_rate_limit(self):
        request = httpx.Request("GET", "https://metadata.example/")
        response = httpx.Response(429, request=request, headers={"Retry-After": "600"})
        self.metadata.search.side_effect = httpx.HTTPStatusError("Rate limited", request=request, response=response)
        fallback = AsyncMock()
        fallback.search.return_value = []
        html = page(1, card(10, "Прибытие", "Arrival", 2016))
        adapter = KinoriumAdapter(
            {"movie": [("tmdb", self.metadata), ("radarr", fallback)]},
            self.metadata, transport=httpx.MockTransport(lambda request: httpx.Response(200, text=html)),
        )
        with self.assertRaises(KinoriumError) as failure:
            await adapter.fetch(self.definition)
        self.assertIsNotNone(failure.exception.retry_at)
        fallback.search.assert_awaited()

    async def test_rate_limit_in_successful_html_waits_before_retrying(self):
        body = "<h1>Error 429</h1> Too Many Requests<br />Contact us: hello@kinorium.com"
        start = datetime.now(timezone.utc)
        with self.assertRaises(KinoriumError) as failure:
            await self.adapter([httpx.Response(200, text=body)]).fetch(self.definition)
        self.assertGreaterEqual((failure.exception.retry_at - start).total_seconds(), 15 * 60)
        self.metadata.search.assert_not_awaited()

    async def test_series_with_missing_search_year_uses_premiere_date(self):
        self.metadata.search.side_effect = None
        self.metadata.search.return_value = [
            MetadataResult("tvdb:348443", "Gentleman Jack", None, content_type="series"),
        ]
        self.metadata.get_details.side_effect = None
        self.metadata.get_details.return_value = MetadataShowDetails(
            "tvdb:348443", "Gentleman Jack", premiere_date="2019-04-22", tvdb_id=348443,
        )
        response = httpx.Response(200, text=page(1, card(1, "Джентльмен Джек", "Gentleman Jack", 2019, "Сериал")))
        items, _ = await self.adapter([response]).fetch(self.definition)
        self.assertEqual(items[0].tvdb_id, 348443)
        self.metadata.get_details.assert_awaited_once_with("tvdb:348443")

    async def test_translated_title_without_original_requires_corroboration(self):
        self.metadata.search.side_effect = None
        self.metadata.search.return_value = [
            MetadataResult("movie:7", "Прибытие", 2016, content_type="movie", original_title="Arrival"),
        ]
        html = page(1, card(10, "Прибытие", "Arrival", 2016).replace("Arrival, 2016", "2016"))
        items, _ = await self.adapter([
            httpx.Response(200, text=html), httpx.Response(200, text="<html>Unknown director</html>"),
        ]).fetch(self.definition)
        self.assertIsNone(items[0].tmdb_id)
        self.assertTrue(items[0].skip_reason)

    async def test_original_title_matched_only_as_translation_requires_corroboration(self):
        self.metadata.search.side_effect = None
        self.metadata.search.return_value = [
            MetadataResult(
                "movie:7", "Прибытие", 2016, content_type="movie", original_title="Unrelated Title",
                titles_by_lang={"en": "Arrival"},
            ),
        ]
        html = page(1, card(10, "Прибытие", "Arrival", 2016))
        items, _ = await self.adapter([
            httpx.Response(200, text=html), httpx.Response(200, text="<html>Unknown director</html>"),
        ]).fetch(self.definition)
        self.assertIsNone(items[0].tmdb_id)
        self.assertTrue(items[0].skip_reason)
