"""SQLAlchemy integration for import-list adapters and durable commands."""

from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import and_, func, or_, text
from sqlalchemy.orm import Session

from app.models.db import AppSettings, Episode, EpisodeStatus, ImportList, MetadataSource, Show, Tag
from app.services.import_lists import (
    ImportListAddOptions,
    ImportListDefinition,
    ImportListItem,
    ImportListSyncCancelled,
    ImportListService,
    ImportListSource,
    MediaIdentity,
    build_default_adapters,
    same_kinorium_title,
)
from app.services.kinorium_import import KinoriumAdapter, KinoriumError
from app.services.postprocess import get_show_default_path, sanitize_filename
from app.services.settings_service import get_or_create_settings


logger = logging.getLogger(__name__)
_preview_retry_at: dt.datetime | None = None


def kinorium_retry_at(db: Session) -> dt.datetime | None:
    now = dt.datetime.now(dt.timezone.utc)
    deadlines = [_preview_retry_at] if _preview_retry_at and _preview_retry_at > now else []
    for (result,) in db.query(ImportList.last_result).filter(ImportList.source == ImportListSource.KINORIUM.value):
        if isinstance(result, dict) and result.get("retry_at"):
            value = dt.datetime.fromisoformat(result["retry_at"])
            if value > now:
                deadlines.append(value)
    return max(deadlines, default=None)


def _kinorium_adapter(db: Session) -> KinoriumAdapter:
    from app.services.metadata import RadarrClient, SkyHookClient, TMDBClient, get_metadata_client

    settings = db.get(AppSettings, 1)
    language = {
        "overview_language": getattr(settings, "metadata_overview_language", None) or "ru",
        "title_language": getattr(settings, "metadata_title_language", None) or "ru",
    }
    rows = db.query(MetadataSource).filter(MetadataSource.enabled.is_(True)).order_by(MetadataSource.id).all()
    sources = {"movie": [], "series": []}
    tmdb = None
    for row in rows:
        source_type = row.type
        if source_type in ("radarr", "tmdb", "skyhook", "thetvdb", "tvmaze"):
            client = get_metadata_client(row, **language)
            if source_type in ("radarr", "tmdb", "thetvdb"):
                sources["movie"].append((source_type, client))
            if source_type != "radarr":
                sources["series"].append((source_type, client))
            if source_type == "tmdb" and tmdb is None:
                tmdb = client
    tmdb = tmdb or TMDBClient(**language)
    for media_type, fallback in (("movie", ("radarr", RadarrClient)), ("series", ("skyhook", SkyHookClient))):
        if not sources[media_type]:
            sources[media_type].append((fallback[0], fallback[1](**language)))
        if not any(source == "tmdb" for source, _ in sources[media_type]):
            sources[media_type].append(("tmdb", tmdb))
    return KinoriumAdapter(sources, tmdb)


def definition_from_row(row: ImportList) -> ImportListDefinition:
    return ImportListDefinition(
        id=row.id,
        name=row.name,
        source=ImportListSource(row.source),
        source_id=row.source_id,
        api_key=row.api_key or "",
        username=row.username,
        access_token=row.access_token,
        enabled=row.enabled,
        interval_minutes=row.interval_minutes,
        last_synced_at=row.last_synced_at,
        include_movies=row.include_movies,
        include_series=row.include_series,
        include_crew=row.include_crew,
        language=row.language,
        add_options=ImportListAddOptions(
            monitored=row.monitored if row.source != ImportListSource.KINORIUM.value else row.search_on_add,
            search_on_add=row.search_on_add,
            quality_profile_id=row.quality_profile_id,
            root_folder=row.root_folder,
            tags=tuple(int(tag_id) for tag_id in (row.tag_ids or [])),
        ),
    )


def _identity(show: Show) -> MediaIdentity:
    return MediaIdentity(
        media_type="series" if show.content_type == "anime" else show.content_type,
        title=show.title,
        year=show.year,
        tmdb_id=show.tmdb_id,
        tvdb_id=show.tvdb_id,
        imdb_id=show.imdb_id,
        metadata_source=show.metadata_source,
        metadata_id=show.metadata_id,
    )


class DatabaseImportTarget:
    def __init__(self, db: Session) -> None:
        self.db = db

    async def list_identities(self) -> list[MediaIdentity]:
        return [_identity(show) for show in self.db.query(Show).all()]

    async def add(self, item: ImportListItem, options: ImportListAddOptions) -> bool:
        try:
            return await self._add(item, options)
        except Exception:
            self.db.rollback()
            raise

    async def _add(self, item: ImportListItem, options: ImportListAddOptions) -> bool:
        is_kinorium = item.source == ImportListSource.KINORIUM
        settings = None
        if is_kinorium:
            # The settings helper may commit when it initializes or migrates settings.
            settings = get_or_create_settings(self.db)
            # Serialize the duplicate check and insert with other database writers.
            self.db.rollback()
            dialect = self.db.get_bind().dialect.name
            if dialect == "sqlite":
                self.db.execute(text("BEGIN IMMEDIATE"))
            elif dialect == "postgresql":
                self.db.execute(text("LOCK TABLE shows IN SHARE ROW EXCLUSIVE MODE"))
        filters = []
        if item.tmdb_id is not None:
            filters.append(Show.tmdb_id == item.tmdb_id)
        if item.imdb_id:
            filters.append(Show.imdb_id == item.imdb_id)
        if item.tvdb_id is not None:
            filters.append(Show.tvdb_id == item.tvdb_id)
        if item.metadata_source and item.metadata_id:
            filters.append(and_(Show.metadata_source == item.metadata_source, Show.metadata_id == item.metadata_id))
        filters.append(
            (func.lower(Show.title) == item.title.strip().lower())
            & (Show.year == item.year if item.year is not None else Show.year.is_(None))
        )
        content_types = ("series", "anime") if item.media_type == "series" else (item.media_type,)
        matches = self.db.query(Show).filter(Show.content_type.in_(content_types), or_(*filters))
        existing = any(same_kinorium_title(item, _identity(show)) for show in matches) if is_kinorium else matches.first() is not None
        if existing:
            if is_kinorium:
                self.db.rollback()
            return False

        if settings is None:
            settings = get_or_create_settings(self.db)
        quality_profile_id = options.quality_profile_id
        if quality_profile_id is None:
            attr = "default_quality_profile_movie_id" if item.media_type == "movie" else "default_quality_profile_series_id"
            quality_profile_id = getattr(settings, attr, None)
        # Aliasarr has no Trakt metadata provider.  Keep TMDb IDs when Trakt
        # supplies them; otherwise select Aliasarr's normal content provider
        # without storing an invalid ``trakt:...`` ID for that provider.
        metadata_id = item.metadata_id or (f"tmdb:{item.tmdb_id}" if item.tmdb_id else None)
        metadata_source = item.metadata_source or ("tmdb" if item.tmdb_id else (
            "radarr" if item.media_type == "movie" else "skyhook"
        ))
        show = Show(
            title=item.title.strip(),
            year=item.year,
            overview=item.overview,
            metadata_source=metadata_source,
            metadata_id=metadata_id,
            tmdb_id=item.tmdb_id,
            tvdb_id=item.tvdb_id,
            imdb_id=item.imdb_id,
            content_type=item.media_type,
            monitored=options.monitored,
            quality_profile_id=quality_profile_id,
        )
        if options.root_folder:
            folder = sanitize_filename(show.title)
            if show.content_type == "movie" and show.year:
                folder = f"{folder} ({show.year})"
            show.path = str(Path(options.root_folder).expanduser() / folder)
        else:
            show.path = get_show_default_path(show, settings)
        if is_kinorium and show.path and self.db.query(Show.id).filter_by(path=show.path).first():
            path = Path(show.path)
            suffix = sanitize_filename(f"Кинориум {item.source_item_id or item.tmdb_id}")
            show.path = str(path.with_name(f"{path.name} [{suffix}]"))
            if self.db.query(Show.id).filter_by(path=show.path).first():
                raise ValueError("Папка тайтла уже используется")
        if options.tags:
            show.tags = self.db.query(Tag).filter(Tag.id.in_(options.tags)).all()
        self.db.add(show)
        self.db.flush()
        if show.content_type == "movie":
            self.db.add(
                Episode(
                    show_id=show.id,
                    season_number=1,
                    episode_number=1,
                    title=show.title,
                    status=EpisodeStatus.WANTED if options.monitored else EpisodeStatus.IGNORED,
                    monitored=options.monitored,
                )
            )
        self.db.commit()
        self.db.refresh(show)

        if options.search_on_add:
            try:
                from app.services.metadata import refresh_show_metadata

                await refresh_show_metadata(self.db, show)
                self.db.refresh(show)
                from app.services.auto_search import search_and_grab_show

                await search_and_grab_show(self.db, show, wanted_only=True)
            except Exception:
                # The show is already committed at this point.  A transient
                # metadata/indexer error must not turn a successful import into
                # a failed item that will be retried and reported incorrectly.
                logger.exception("Post-import refresh/search failed for show id=%s", show.id)
        return True


def serialize_result(result) -> dict[str, Any]:
    preview = result.preview
    return {
        "dry_run": result.dry_run,
        "fetched_count": preview.fetched_count,
        "duplicate_count": preview.duplicate_count,
        "invalid_count": preview.invalid_count,
        "add_count": preview.add_count,
        "existing_count": preview.existing_count,
        "skip_count": sum(entry.item.skip_reason is not None for entry in preview.entries),
        "entries": [
            {
                "action": entry.action.value,
                "media_type": entry.item.media_type,
                "title": entry.item.title,
                "year": entry.item.year,
                "tmdb_id": entry.item.tmdb_id,
                "imdb_id": entry.item.imdb_id,
                "trakt_id": entry.item.trakt_id,
                **({"reason": entry.item.skip_reason} if entry.item.skip_reason else {}),
            }
            for entry in preview.entries
        ],
        "added": len(result.added),
        "became_existing": len(result.became_existing),
        "failures": [
            {"title": failure.item.title, "error": failure.error}
            for failure in result.failures
        ],
    }


async def run_import_list(
    db: Session,
    row: ImportList,
    *,
    dry_run: bool = False,
    adapters=None,
    should_cancel=None,
) -> dict[str, Any]:
    global _preview_retry_at
    definition = definition_from_row(row)
    if definition.source == ImportListSource.KINORIUM:
        if not dry_run and not definition.enabled:
            raise KinoriumError("Список Кинориума отключён")
        retry_at = kinorium_retry_at(db)
        if retry_at:
            raise KinoriumError("Кинориум временно ограничил запросы", retry_at=retry_at)
    if adapters is None:
        adapters = build_default_adapters()
        if definition.source == ImportListSource.KINORIUM:
            adapters[definition.source] = _kinorium_adapter(db)
    service = ImportListService(adapters, DatabaseImportTarget(db))
    try:
        result = await service.sync(
            definition,
            dry_run=dry_run,
            should_cancel=should_cancel,
        )
    except ImportListSyncCancelled:
        raise
    except Exception as exc:
        retry_at = exc.retry_at if isinstance(exc, KinoriumError) else None
        if retry_at:
            _preview_retry_at = retry_at
        if not dry_run:
            row.last_error = str(exc)
            row.last_result = {"retry_at": retry_at.isoformat()} if retry_at else None
            db.commit()
        raise
    payload = serialize_result(result)
    if not dry_run:
        row.last_synced_at = dt.datetime.utcnow()
        row.last_error = None if not result.failures else f"Ошибок элементов: {len(result.failures)}"
        row.last_result = payload
        db.commit()
    return payload


def enqueue_due_import_lists(db: Session) -> int:
    from app.services.task_manager import task_manager

    now = dt.datetime.now(dt.timezone.utc)
    retry_at = kinorium_retry_at(db)
    queued = 0
    for row in db.query(ImportList).filter(ImportList.enabled == True).order_by(ImportList.id).all():  # noqa: E712
        if retry_at and row.source == ImportListSource.KINORIUM.value:
            continue
        if not definition_from_row(row).is_due(now):
            continue
        task_manager.enqueue(
            "import_list_sync",
            f"Синхронизация списка «{row.name}»",
            {"list_id": row.id},
            active_key=f"import_list:{row.id}",
            max_attempts=3,
            resumable=True,
        )
        queued += 1
    return queued
