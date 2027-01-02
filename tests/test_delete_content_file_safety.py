"""Гранулярное удаление контента: что именно уходит с диска.

Проверяет два сценария потери данных: удаление соседних серий заодно с выбранной
и вынос корневой папки при чистке «пустой папки сезона».
"""

from __future__ import annotations

import asyncio
import errno
import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

try:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.api.shows import delete_content, delete_show
    from app.models.db import AppSettings, Base, Episode, EpisodeStatus, Show, User
    from app.schemas import DeleteContentPayload
    HAS_DEPS = True
except ImportError:
    HAS_DEPS = False


@unittest.skipUnless(HAS_DEPS, "SQLAlchemy / FastAPI dependencies not installed in host runner")
class TestDeleteContentFileSafety(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()

        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)

        self.db.add(AppSettings(id=1, api_key="test-key", root_folder=self.root, root_folder_anime=self.root))
        self.user = User(username="admin", password_hash="hash", is_admin=True, is_owner=True)
        self.db.add(self.user)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()
        self.tmp.cleanup()

    def _write(self, path: str) -> str:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("x")
        return path

    def _delete_seasons(self, show, seasons):
        return asyncio.run(
            delete_content(
                show.id,
                DeleteContentPayload(delete_mode="seasons", delete_files=True, season_numbers=seasons),
                db=self.db,
                current_user=self.user,
            )
        )

    def test_unpadded_numbering_does_not_take_neighbouring_episodes(self):
        show_dir = os.path.join(self.root, "Naruto")
        season_dir = os.path.join(show_dir, "Сезон 1")
        show = Show(title="Naruto", content_type="anime", path=show_dir)
        self.db.add(show)
        self.db.commit()

        ep1_file = self._write(os.path.join(season_dir, "Naruto - 1.mkv"))
        ep1_sub = self._write(os.path.join(season_dir, "Naruto - 1.rus.srt"))
        ep10_file = self._write(os.path.join(season_dir, "Naruto - 10.mkv"))
        ep10_sub = self._write(os.path.join(season_dir, "Naruto - 10.rus.srt"))

        self.db.add(Episode(show_id=show.id, season_number=1, episode_number=1,
                            title="1", file_path=ep1_file, status=EpisodeStatus.DOWNLOADED))
        self.db.add(Episode(show_id=show.id, season_number=2, episode_number=1,
                            title="10", file_path=ep10_file, status=EpisodeStatus.DOWNLOADED))
        self.db.commit()

        self._delete_seasons(show, [1])

        self.assertFalse(os.path.exists(ep1_file))
        self.assertFalse(os.path.exists(ep1_sub))
        self.assertTrue(os.path.exists(ep10_file), "десятая серия не должна удаляться вместе с первой")
        self.assertTrue(os.path.exists(ep10_sub), "субтитры десятой серии тоже должны остаться")

    def test_files_stored_in_the_library_root_do_not_wipe_it(self):
        # Файлы лежат прямо в корне медиатеки: родитель удалённого файла — сам корень.
        show = Show(title="Loose Movie", content_type="anime", path=self.root)
        self.db.add(show)
        self.db.commit()

        ep_file = self._write(os.path.join(self.root, "loose.mkv"))

        self.db.add(Episode(show_id=show.id, season_number=1, episode_number=1,
                            title="1", file_path=ep_file, status=EpisodeStatus.DOWNLOADED))
        self.db.commit()

        self._delete_seasons(show, [1])

        self.assertFalse(os.path.exists(ep_file))
        # Корень опустел — старая чистка «пустой папки сезона» снесла бы его целиком
        # вместе со всем, что появится в нём позже.
        self.assertTrue(os.path.isdir(self.root), "корень медиатеки удалять нельзя")

    def test_empty_season_folder_is_still_cleaned_up(self):
        show_dir = os.path.join(self.root, "Show")
        season_dir = os.path.join(show_dir, "Season 01")
        show = Show(title="Show", content_type="anime", path=show_dir)
        self.db.add(show)
        self.db.commit()

        ep_file = self._write(os.path.join(season_dir, "Show - S01E01.mkv"))
        self.db.add(Episode(show_id=show.id, season_number=1, episode_number=1,
                            title="1", file_path=ep_file, status=EpisodeStatus.DOWNLOADED))
        self.db.commit()

        self._delete_seasons(show, [1])

        self.assertFalse(os.path.isdir(season_dir), "опустевшая папка сезона убирается как и раньше")
        self.assertTrue(os.path.isdir(show_dir), "папка тайтла остаётся")

    def test_recycle_bin_keeps_deleted_episode_recoverable(self):
        settings = self.db.get(AppSettings, 1)
        settings.recycle_bin_enabled = True
        self.db.commit()
        show_dir = os.path.join(self.root, "Recoverable")
        show = Show(title="Recoverable", content_type="series", path=show_dir)
        self.db.add(show)
        self.db.commit()
        ep_file = self._write(os.path.join(show_dir, "Season 01", "episode.mkv"))
        self.db.add(
            Episode(
                show_id=show.id,
                season_number=1,
                episode_number=1,
                file_path=ep_file,
                status=EpisodeStatus.DOWNLOADED,
            )
        )
        self.db.commit()

        self._delete_seasons(show, [1])

        from app.services.recycle_bin import list_recycled_media, restore_recycled_media

        entries = list_recycled_media([self.root])
        self.assertEqual(len(entries), 1)
        restored = restore_recycled_media(entries[0].id, library_roots=[self.root])
        self.assertEqual(str(restored), os.path.realpath(ep_file))
        self.assertTrue(os.path.isfile(ep_file))

    def test_delete_show_permission_error_keeps_card_and_returns_structured_409(self):
        show_dir = os.path.join(self.root, "LockedShow")
        ep_file = self._write(os.path.join(show_dir, "Season 01", "LockedShow - S01E01.mkv"))
        show = Show(title="LockedShow", content_type="series", path=show_dir)
        self.db.add(show)
        self.db.commit()

        ep = Episode(
            show_id=show.id,
            season_number=1,
            episode_number=1,
            title="Ep 1",
            file_path=ep_file,
            status=EpisodeStatus.DOWNLOADED,
        )
        self.db.add(ep)
        self.db.commit()

        with patch("app.api.shows._remove_or_recycle_path", side_effect=PermissionError(errno.EACCES, "Permission denied")), \
             patch("app.services.notifications.notify_all", new=AsyncMock()) as mock_notify, \
             patch("app.api.shows.log_audit") as mock_audit:
            resp = asyncio.run(delete_show(show.id, delete_files=True, db=self.db, current_user=self.user))

        self.assertEqual(resp.status_code, 409)
        body = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(body["code"], "media_delete_failed")
        self.assertEqual(body["reason"], "permission_denied")
        self.assertFalse(body["card_deleted"])
        self.assertEqual(body["deleted_files_count"], 0)
        self.assertIn(show_dir, body["failed_paths"])
        self.assertIn(ep_file, body["failed_paths"])
        self.assertTrue(body["hint"])
        self.assertIn("PUID/PGID", body["hint"])
        self.assertIn("LockedShow", body["detail"])

        mock_notify.assert_not_awaited()
        mock_audit.assert_called_once()
        self.assertEqual(mock_audit.call_args.args[1], "show.delete_failed")

        self.db.expire_all()
        self.assertIsNotNone(self.db.get(Show, show.id))
        refreshed_ep = self.db.get(Episode, ep.id)
        self.assertEqual(refreshed_ep.file_path, ep_file)
        self.assertTrue(os.path.isfile(ep_file))

    def test_delete_show_dir_error_after_file_removed_keeps_card_and_syncs_episode(self):
        show_dir = os.path.join(self.root, "StickyDirShow")
        ep_file = self._write(os.path.join(show_dir, "Season 01", "Sticky - S01E01.mkv"))
        show = Show(title="StickyDirShow", content_type="series", path=show_dir)
        self.db.add(show)
        self.db.commit()

        ep = Episode(
            show_id=show.id,
            season_number=1,
            episode_number=1,
            title="Ep 1",
            file_path=ep_file,
            status=EpisodeStatus.DOWNLOADED,
        )
        self.db.add(ep)
        self.db.commit()

        def fail_only_dir(path, settings, *, operation):
            if os.path.abspath(path) == os.path.abspath(show_dir):
                raise PermissionError(errno.EACCES, "Cannot remove directory")
            os.remove(path)
            return True

        with patch("app.api.shows._remove_or_recycle_path", side_effect=fail_only_dir), \
             patch("app.services.notifications.notify_all", new=AsyncMock()) as mock_notify:
            resp = asyncio.run(delete_show(show.id, delete_files=True, db=self.db, current_user=self.user))

        self.assertEqual(resp.status_code, 409)
        body = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(body["failed_paths"], [show_dir])
        self.assertEqual(body["deleted_files_count"], 1)
        self.assertFalse(body["card_deleted"])
        mock_notify.assert_not_awaited()

        self.db.expire_all()
        self.assertIsNotNone(self.db.get(Show, show.id))
        refreshed_ep = self.db.get(Episode, ep.id)
        self.assertIsNone(refreshed_ep.file_path)
        self.assertFalse(os.path.exists(ep_file))

    def test_delete_content_show_mode_classifies_rofs_ebusy_and_recycle_errors(self):
        cases = [
            (OSError(errno.EROFS, "Read-only file system"), False, "read_only_fs"),
            (OSError(errno.EBUSY, "Device or resource busy"), False, "file_in_use"),
            (OSError(errno.EIO, "Recycle failed"), True, "recycle_bin_error"),
        ]
        for idx, (exc, recycle_enabled, expected_reason) in enumerate(cases):
            with self.subTest(reason=expected_reason):
                settings = self.db.get(AppSettings, 1)
                settings.recycle_bin_enabled = recycle_enabled
                self.db.commit()

                show_dir = os.path.join(self.root, f"ErrShow_{idx}")
                self._write(os.path.join(show_dir, "ep.mkv"))
                show = Show(title=f"ErrShow_{idx}", content_type="series", path=show_dir)
                self.db.add(show)
                self.db.commit()

                with patch("app.api.shows._remove_or_recycle_path", side_effect=exc), \
                     patch("app.services.notifications.notify_all", new=AsyncMock()) as mock_notify:
                    resp = asyncio.run(
                        delete_content(
                            show.id,
                            DeleteContentPayload(delete_mode="show", delete_files=True),
                            db=self.db,
                            current_user=self.user,
                        )
                    )
                self.assertEqual(resp.status_code, 409)
                body = json.loads(resp.body.decode("utf-8"))
                self.assertEqual(body["reason"], expected_reason)
                self.assertTrue(body["hint"])
                mock_notify.assert_not_awaited()
                self.assertIsNotNone(self.db.get(Show, show.id))

    def test_delete_content_seasons_and_episodes_keep_failed_files_in_db(self):
        show_dir = os.path.join(self.root, "PartialShow")
        ep1_file = self._write(os.path.join(show_dir, "Season 01", "Partial - S01E01.mkv"))
        ep2_file = self._write(os.path.join(show_dir, "Season 01", "Partial - S01E02.mkv"))
        show = Show(title="PartialShow", content_type="series", path=show_dir)
        self.db.add(show)
        self.db.commit()

        ep1 = Episode(show_id=show.id, season_number=1, episode_number=1, file_path=ep1_file, status=EpisodeStatus.DOWNLOADED)
        ep2 = Episode(show_id=show.id, season_number=1, episode_number=2, file_path=ep2_file, status=EpisodeStatus.DOWNLOADED)
        self.db.add_all([ep1, ep2])
        self.db.commit()

        def fail_ep2(path, settings, *, operation):
            if os.path.abspath(path) == os.path.abspath(ep2_file):
                raise PermissionError(errno.EACCES, "Locked episode")
            os.remove(path)
            return True

        with patch("app.api.shows._remove_or_recycle_path", side_effect=fail_ep2):
            resp = self._delete_seasons(show, [1])

        self.assertEqual(resp.status_code, 409)
        body = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(body["deleted_files_count"], 1)
        self.assertEqual(body["failed_paths"], [ep2_file])

        self.db.expire_all()
        ep1_after = self.db.get(Episode, ep1.id)
        ep2_after = self.db.get(Episode, ep2.id)
        self.assertIsNone(ep1_after.file_path)
        self.assertEqual(ep1_after.status, EpisodeStatus.WANTED)
        self.assertEqual(ep2_after.file_path, ep2_file)
        self.assertEqual(ep2_after.status, EpisodeStatus.DOWNLOADED)

        with patch("app.api.shows._remove_or_recycle_path", side_effect=fail_ep2):
            ep_resp = asyncio.run(
                delete_content(
                    show.id,
                    DeleteContentPayload(delete_mode="episodes", delete_files=True, episode_ids=[ep2.id]),
                    db=self.db,
                    current_user=self.user,
                )
            )
        self.assertEqual(ep_resp.status_code, 409)
        self.db.expire_all()
        ep2_final = self.db.get(Episode, ep2.id)
        self.assertEqual(ep2_final.file_path, ep2_file)
        self.assertEqual(ep2_final.status, EpisodeStatus.DOWNLOADED)


if __name__ == "__main__":
    unittest.main()
