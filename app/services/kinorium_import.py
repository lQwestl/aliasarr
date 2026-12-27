"""Read a public Kinorium collection and resolve its titles for Aliasarr."""

from __future__ import annotations

import asyncio
import datetime as dt
from dataclasses import dataclass, replace
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
import json
import re
from urllib.parse import urlsplit

import httpx

from app.services.import_lists import ImportListDefinition, ImportListItem
from app.services.metadata import BaseMetadataClient, MetadataResult, MetadataShowDetails, TMDBClient


HOST = "https://ru.kinorium.com"
LIST_PATH = r"/user/([1-9][0-9]*)/collection/(?:movie/)?([1-9][0-9]*|future)/?"
HTML_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.7",
}
PAGE_SIZE = 50
MAX_ITEMS = 500
MAX_PAGE_BYTES = 2_000_000


class KinoriumError(RuntimeError):
    def __init__(self, message: str, *, retry_at: dt.datetime | None = None):
        super().__init__(message)
        self.retry_at = retry_at


def kinorium_list_url(value: str) -> str:
    url = urlsplit(value.strip())
    path = re.fullmatch(LIST_PATH, url.path)
    if url.scheme != "https" or url.netloc != "ru.kinorium.com" or not path or url.query or url.fragment:
        raise ValueError("Укажите HTTPS-ссылку на публичный список ru.kinorium.com")
    user_id, list_id = path.groups()
    return f"{HOST}/user/{user_id}/collection/movie/{list_id}/"


@dataclass
class Card:
    id: str
    title: str = ""
    subtitle: str = ""
    media_type: str = ""


@dataclass(frozen=True)
class Candidate:
    result: MetadataResult
    original_matches: bool
    details: MetadataShowDetails | None = None


def _detail_year(details: MetadataShowDetails) -> int | None:
    if details.year is not None:
        return details.year
    match = re.match(r"^([12][0-9]{3})-", details.premiere_date or "")
    return int(match[1]) if match else None


class CollectionPage(HTMLParser):
    def __init__(self, url: str, html: str):
        super().__init__()
        self.path = urlsplit(url).path
        self.total: int | None = None
        self.cards: list[Card] = []
        self.has_list = False
        self._divs = 0
        self._root: int | None = None
        self._card_depth: int | None = None
        self._active_link = False
        self._in_small = False
        self._capture = ""
        self._spans = 0
        self._text: list[str] = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set((attrs.get("class") or "").split())
        if tag == "a" and "active" in classes:
            self._active_link = attrs.get("href") == self.path
        if tag == "div":
            self._divs += 1
            if {"collectionList", "filmList"} <= classes:
                self._root = self._divs
            card_id = re.fullmatch(r"movie_([1-9][0-9]*)", attrs.get("rel") or "")
            if self._root is not None and self._divs == self._root + 1 and "item" in classes and card_id:
                self._card_depth = self._divs
                self.cards.append(Card(card_id[1]))
        if self._card_depth is not None:
            if tag == "small":
                self._in_small = True
            if "status-list__serial_text" in classes or attrs.get("data-isserial") == "1":
                self.cards[-1].media_type = "series"
            if tag == "img" and "movie-list-poster" in classes and not self.cards[-1].media_type:
                alt = (attrs.get("alt") or "").casefold()
                if alt.startswith(("фильм", "мультфильм")):
                    self.cards[-1].media_type = "movie"
                elif alt.startswith("сериал"):
                    self.cards[-1].media_type = "series"
        if tag == "span":
            if self._capture:
                self._spans += 1
            else:
                if self._active_link and "counter" in classes:
                    self._capture = "total"
                elif self._card_depth is not None:
                    if "title" in classes and not self.cards[-1].title:
                        self._capture = "title"
                    elif (self._in_small or "filmList__small-text" in classes) and not self.cards[-1].subtitle:
                        self._capture = "subtitle"
                if self._capture:
                    self._spans = 1
                    self._text = []

    def handle_data(self, data):
        if self._capture:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "span" and self._capture:
            self._spans -= 1
            if self._spans == 0:
                value = " ".join("".join(self._text).split())
                if self._capture == "total":
                    count = value.replace(" ", "")
                    if re.fullmatch(r"[0-9]{1,7}", count):
                        self.total = int(count)
                else:
                    setattr(self.cards[-1], self._capture, value)
                self._capture = ""
        if tag == "a":
            self._active_link = False
        if tag == "small":
            self._in_small = False
        if tag == "div":
            if self._divs == self._card_depth:
                self._card_depth = None
            if self._divs == self._root:
                self._root = None
                self.has_list = True
            self._divs -= 1


def _normalize(value: str | None) -> str:
    return " ".join((value or "").casefold().replace("ё", "е").split())


def _retry_at(value: str) -> dt.datetime:
    now = dt.datetime.now(dt.timezone.utc)
    try:
        if value.isascii() and value.isdigit():
            return now + dt.timedelta(seconds=max(1, int(value)))
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=dt.timezone.utc)
        return max(retry_at.astimezone(dt.timezone.utc), now + dt.timedelta(seconds=1))
    except (ValueError, OverflowError, TypeError):
        return now + dt.timedelta(minutes=15)


class KinoriumAdapter:
    def __init__(
        self,
        sources: dict[str, list[tuple[str, BaseMetadataClient]]],
        tmdb: TMDBClient,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.sources = sources
        self.tmdb = tmdb
        self.transport = transport

    async def fetch(self, definition: ImportListDefinition) -> tuple[list[ImportListItem], int]:
        url = kinorium_list_url(definition.source_id)
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=False, transport=self.transport) as http:
                cards = await asyncio.wait_for(self._collection(http, url), timeout=150)
                return await asyncio.wait_for(
                    self._resolve_cards(http, cards, definition), timeout=max(240, len(cards) * 6),
                )
        except (asyncio.TimeoutError, httpx.RequestError) as exc:
            raise KinoriumError("Кинориум или источник метаданных не ответил вовремя") from exc

    async def _resolve_cards(
        self, http: httpx.AsyncClient, cards: list[Card], definition: ImportListDefinition,
    ) -> tuple[list[ImportListItem], int]:
        selected = [
            card for card in cards
            if not ((card.media_type == "movie" and not definition.include_movies)
                    or (card.media_type == "series" and not definition.include_series))
        ]
        pending = iter(enumerate(selected))
        items = [None] * len(selected)

        async def worker():
            for index, card in pending:
                items[index] = await self._resolve(http, card, definition)

        workers = [asyncio.create_task(worker()) for _ in range(min(4, len(selected)))]
        try:
            await asyncio.gather(*workers)
        finally:
            for task in workers:
                task.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
        return items, len(cards) - len(selected)

    async def _html(self, http: httpx.AsyncClient, url: str, *, params=None) -> str:
        async with http.stream("GET", url, params=params, headers=HTML_HEADERS) as response:
            if response.status_code not in (200, 429):
                raise KinoriumError(f"Кинориум вернул HTTP {response.status_code}. Проверьте доступность списка")
            body = bytearray()
            if response.status_code == 200:
                async for chunk in response.aiter_bytes(chunk_size=65_536):
                    if len(body) + len(chunk) > MAX_PAGE_BYTES:
                        raise KinoriumError("Страница Кинориума превысила допустимый размер")
                    body.extend(chunk)
            # Kinorium also serves its rate-limit page with a successful HTTP status.
            if response.status_code == 429 or body[:256].lstrip().lower().startswith(b"<h1>error 429</h1>"):
                raise KinoriumError(
                    "Кинориум временно ограничил запросы",
                    retry_at=_retry_at(response.headers.get("Retry-After", "")),
                )
            return body.decode("utf-8", errors="replace")

    async def _collection(self, http: httpx.AsyncClient, url: str) -> list[Card]:
        cards: dict[str, Card] = {}
        read_count = 0
        total = None
        for number in range(1, MAX_ITEMS // PAGE_SIZE + 1):
            params = None if number == 1 else {"page": number}
            page = CollectionPage(url, await self._html(http, url, params=params))
            if not page.has_list or page.total is None:
                raise KinoriumError("Страница не похожа на публичный список Кинориума")
            if total is None:
                total = page.total
                if total > MAX_ITEMS:
                    raise KinoriumError(f"Список содержит {total} позиций. Предел импорта — {MAX_ITEMS}")
            if page.total != total or len(page.cards) != min(PAGE_SIZE, total - read_count):
                raise KinoriumError("Список Кинориума изменился или страница загрузилась не полностью")
            if any(card.id in cards for card in page.cards):
                raise KinoriumError("Карточки Кинориума повторились на разных страницах")
            for card in page.cards:
                cards.setdefault(card.id, card)
            read_count += len(page.cards)
            if read_count == total:
                return list(cards.values())
        raise KinoriumError("Не удалось прочитать список Кинориума целиком")

    async def _resolve(
        self, http: httpx.AsyncClient, card: Card, definition: ImportListDefinition,
    ) -> ImportListItem:
        date = re.fullmatch(r"(?:(.*?),\s*)?([12][0-9]{3})(?:\s.*)?", card.subtitle)
        original = (date[1] or "").strip() if date else ""
        item = ImportListItem(
            source=definition.source, source_item_id=card.id, title=card.title,
            media_type=card.media_type, year=int(date[2]) if date else None,
        )
        if not item.title or not item.year or not item.media_type:
            return replace(item, skip_reason="Кинориум не указал название, год или тип")

        skip_reason = "В источниках метаданных нет точного совпадения по названию, году и типу"
        errors = []
        for source, client in self.sources.get(item.media_type, []):
            try:
                candidates = await self._candidates(client, item, original)
                if not candidates:
                    continue
                if len(candidates) == 1 and candidates[0].original_matches:
                    selected = candidates[0].result
                    details = candidates[0].details or await client.get_details(selected.external_id)
                else:
                    match = await self._match_credits(http, client, card.id, item.media_type, candidates)
                    if match is None:
                        skip_reason = "Для совпадения нужно подтвердить режиссёра или актёров"
                        continue
                    selected, details = match
                if _detail_year(details) not in (None, item.year) or (
                    details.content_type and details.content_type != item.media_type
                ):
                    continue
                return replace(
                    item, title=details.title or selected.title or item.title,
                    tmdb_id=details.tmdb_id, tvdb_id=details.tvdb_id, imdb_id=details.imdb_id,
                    metadata_source=source, metadata_id=details.external_id or selected.external_id,
                    overview=details.overview or selected.overview,
                )
            except KinoriumError:
                raise
            except (ValueError, RuntimeError, httpx.HTTPError) as exc:
                errors.append(exc)
        if errors:
            deadlines = [
                _retry_at(error.response.headers.get("Retry-After", ""))
                for error in errors
                if isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 429
            ]
            raise KinoriumError(
                "Не удалось получить данные из источников метаданных",
                retry_at=max(deadlines, default=None),
            ) from errors[-1]
        return replace(item, skip_reason=skip_reason)

    async def _candidates(
        self, client: BaseMetadataClient, item: ImportListItem, original: str,
    ) -> list[Candidate]:
        matches: dict[str, Candidate] = {}
        original_name = _normalize(original)
        local_name = _normalize(item.title)
        for title in dict.fromkeys((original or item.title, item.title)):
            for match in await client.search(title):
                if match.year not in (None, item.year) or match.content_type != item.media_type or not match.external_id:
                    continue
                names = {_normalize(name) for name in (match.title, match.original_title, *match.titles_by_lang.values())}
                strong = (
                    original_name == _normalize(match.original_title or match.title) if original_name
                    else local_name == _normalize(match.original_title)
                )
                if strong or local_name in names or (original_name and original_name in names):
                    known = matches.get(match.external_id)
                    details = known.details if known else None
                    if match.year is None and details is None:
                        details = await client.get_details(match.external_id)
                        if _detail_year(details) != item.year:
                            continue
                    if known is None or strong:
                        matches[match.external_id] = Candidate(match, strong, details)
            if any(candidate.original_matches for candidate in matches.values()):
                break
        return list(matches.values())

    async def _match_credits(self, http, client, card_id, media_type, candidates):
        # shortcut: up to five candidate details, leave broader matches for manual selection
        if len(candidates) > 5:
            return None
        html = await self._html(http, f"{HOST}/{card_id}/")
        directors, actors = _credit_names(html)
        if not directors and len(actors) < 2:
            return None
        verified = []
        for candidate in candidates:
            details = candidate.details or await client.get_details(candidate.result.external_id)
            if not details.tmdb_id:
                continue
            names = await self.tmdb.get_credit_names(http, media_type, details.tmdb_id)
            matched_directors = directors & {_normalize(name) for name in names[0]}
            matched_actors = actors & {_normalize(name) for name in names[1]}
            if matched_directors or len(matched_actors) >= 2:
                verified.append((candidate.result, details))
        return verified[0] if len(verified) == 1 else None


def _credit_names(html: str) -> tuple[set[str], set[str]]:
    for value in re.findall(r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.I | re.S):
        try:
            data = json.loads(value)
        except ValueError:
            continue
        if not isinstance(data, dict) or not (data.get("director") or data.get("actor")):
            continue

        def names(key):
            people = data.get(key)
            if not isinstance(people, list):
                people = [people]
            return {
                _normalize(person.get(field))
                for person in people if isinstance(person, dict)
                for field in ("name", "additionalName") if isinstance(person.get(field), str) and person[field].strip()
            }

        return names("director"), names("actor")
    return set(), set()
