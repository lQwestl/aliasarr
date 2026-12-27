<div align="center">

# Aliasarr

### Next-Generation Autonomous PVR Suite for TV Series, Movies, and Anime

**Specialized media management system with native support for multilingual aliases, split-cours (+offset), hardlinks, lossless movie merging, movie collections, and diverse tracker ecosystems.**

---

[![CI](https://github.com/lQwestl/aliasarr/actions/workflows/ci.yml/badge.svg)](https://github.com/lQwestl/aliasarr/actions/workflows/ci.yml)
[![Release: v4.1.0](https://img.shields.io/badge/Release-v4.1.0-6838f7?style=for-the-badge&logo=github&logoColor=white)](https://github.com/lQwestl/aliasarr/releases/tag/v4.1.0)
[![Docker: amd64 | arm64](https://img.shields.io/badge/Docker-ghcr.io%2Flqwestl%2Faliasarr%20(amd64%20%7C%20arm64)-00F0FF?style=for-the-badge&logo=docker&logoColor=black)](https://github.com/lQwestl/aliasarr/pkgs/container/aliasarr)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-3b82f6?style=for-the-badge)](http://www.gnu.org/licenses/gpl.html)
[![Python: 3.11+](https://img.shields.io/badge/Python-3.11%2B-10b981?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100%2B-059669?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Design: Modern | Servarr | Studio](https://img.shields.io/badge/UI-Modern%20%7C%20Servarr%20%7C%20Design%20Studio-a855f7?style=for-the-badge)](https://github.com/lQwestl/aliasarr)
[![i18n: RU | EN](https://img.shields.io/badge/i18n-RU%20%7C%20EN-e11d48?style=for-the-badge)](README.md)

<p align="center">
  <a href="README.md">Русский</a> | <b>English</b>
</p>

</div>

---

## Table of Contents

1. [About the Project & Concept](#about-the-project--concept)
2. [Interactive UI Showcase](#interactive-ui-showcase)
3. [Key Advantages & Killer Features](#key-advantages--killer-features)
   - [Scoped Aliases, Offset (+Number Shifting) & Season Splitter](#1-scoped-aliases-offset-number-shifting--season-splitter)
   - [Lossless Movie Merger (Multi-Part Releases)](#2-lossless-movie-merger-multi-part-releases)
   - [Movie Editions & TMDb Franchises (Sagas)](#3-movie-editions--tmdb-franchises-sagas)
   - [Diverse Tracker Ecosystem & Naming Quirks](#4-diverse-tracker-ecosystem--naming-quirks)
   - [Hardlinks & Selective Seeding](#5-hardlinks--selective-seeding)
   - [3-Level Upgrade Hierarchy & Downgrade Protection](#6-3-level-upgrade-hierarchy--downgrade-protection)
   - [Companion Files (Subtitles, Audio) & Fonts](#7-companion-files-subtitles-audio--fonts)
   - [Changing a Title's Folder Without Losing Links](#8-changing-a-titles-folder-without-losing-links)
   - [Bulk Library Import From Folders](#9-bulk-library-import-from-folders)
   - [Automation: Import Lists, Delay Profiles, Tags & Recycle Bin](#10-automation-import-lists-delay-profiles-tags--recycle-bin)
   - [Filesystem Safety (255 Bytes) & Fake-IP Proxy Support](#11-filesystem-safety-255-bytes--fake-ip-proxy-support)
4. [Feature Comparison Matrix: Aliasarr vs Sonarr vs Radarr](#feature-comparison-matrix-aliasarr-vs-sonarr-vs-radarr)
5. [Quickstart (Docker & Docker Compose)](#quickstart-docker--docker-compose)
6. [Environment Variables and Volume Structure](#environment-variables-and-volume-structure)
7. [System Architecture](#system-architecture)
8. [Security, RBAC, and Audit](#security-rbac-and-audit)
   - [OIDC sign-in](#oidc-sign-in)
9. [REST API and Automation](#rest-api-and-automation)
10. [Documentation and Guides](#documentation-and-guides)
11. [License](#license)

---

## About the Project & Concept

Popular PVR tools (Sonarr and Radarr) were originally built around the Western release scene with rigid standards for English title matching and flat season numbering. When dealing with international, bilingual, and anime trackers, users inevitably hit fundamental limitations:
- **Inability to discover releases by localized, Japanese (Kanji/Romaji), or alternative titles**;
- **Split-cours and multi-part seasons (Part 1, Part 2, Cour 1, Cour 2, ONA/OVA)**: tracker releases often number files starting from episode 01 for each part, while TheTVDB / TMDB catalog them as a continuous single season. Without offset shifting, importing the second part overwrites the first batch of episodes;
- **Non-standard release structures**: patterns such as *«01-08 of 12»*, *«Seasons 1-3»*, Roman numerals (*«Season II»*), and local voiceover studios (*LostFilm*, *HDRezka*, *Red Head Sound*, *AniLibria*, etc.);
- **Multi-disc movie releases (CD1/CD2)**: require manual merging or separate file naming before import;
- **Workflow fragmentation**: separate instances for series (Sonarr) and movies (Radarr), requiring double the maintenance, resources, and configuration.

**Aliasarr** solves all of these challenges out of the box, uniting management for **movies, TV series, and anime in a single lightweight service** with a lightning-fast Vanilla JS web UI and three design systems (**Aliasarr Modern**, **Servarr Classic**, and **Design Studio v4.0**), requiring no Node.js build pipelines.

---

## Interactive UI Showcase

In **v4.0.0**, the Aliasarr UI unifies the ergonomics of **Aliasarr Modern**, the familiar layout of **Servarr Classic** (Sonarr/Radarr-inspired), and the customizable **Design Studio**: 5 calibrated eye-friendly themes (*Nordic Slate*, *OLED Void*, *Deep Midnight*, *Emerald Spruce*, *Daylight Paper*), 4 App Shells, and an optional GPU-safe glass blur mode (`backdrop-filter`).

> [!NOTE]
> The screenshots below showcase the core interface workflows. **v4.0.0** additionally introduces **Design Studio** (6 archetypes and 8 presets), 5 calibrated color themes, **Servarr Classic** mode, and 4 search progress indicators (including **Laser Strip**).

### 1. Main Dashboard & Media Monitoring
Comprehensive analytics across your entire library (TV shows, movies, anime), monitor statuses, disk usage, partition health, an interactive upcoming calendar graph, recent grabs, and active indexer health checks.

<div align="center">
  <img src="docs/screenshots/01_dashboard.jpg" alt="Aliasarr Dashboard" width="100%">
  <p><i>Main dashboard for library monitoring, system health, and active indexers</i></p>
</div>

---

### 2. Media Library: Display Modes for Every Workflow
Aliasarr supports three distinct library viewing modes:

#### A. Poster Grid
Rich posters featuring completion badges (e.g. `12 / 12`), micro-progress bars, quality profile badges, 5 grid sizes (`XS`–`XL`), filtering, and an alphabetical quick-jump bar.
<div align="center">
  <img src="docs/screenshots/02_library_grid.jpg" alt="Media Library — Poster Grid" width="100%">
  <p><i>Poster grid with completion badges and rapid filtering</i></p>
</div>

#### B. Card Style Customization & Modals
A real-time modal allows switching between card visual styles (**Modern / Floating Badges**, **Cinematic**, **Classic / Bottom Progress Bar**), selecting **poster sizes (`XS`–`XL`)**, and picking search progress indicators. The Show Modal supports **`←` / `→` gallery navigation** across the current filtered list and a **LIFO `Escape` closing stack** for nested modals and popups.
<div align="center">
  <img src="docs/screenshots/03_card_styles_modal.jpg" alt="Card Style Customization" width="75%">
  <p><i>Card style selection modal for fine-tuning library visuals</i></p>
</div>

#### C. Table View
A compact and dense view designed for rapid bulk library auditing: exact ratings, studios/networks, season counts, episode progress, air statuses, and immediate actions.
<div align="center">
  <img src="docs/screenshots/04_library_table.jpg" alt="Media Library — Table View" width="100%">
  <p><i>Dense table mode for swift navigation and large collection management</i></p>
</div>

#### D. Overview View
Expanded hero cards featuring full synopses, genres, premiere dates, and next episode air dates.
<div align="center">
  <img src="docs/screenshots/05_library_overview.jpg" alt="Media Library — Overview View" width="100%">
  <p><i>Detailed overview mode displaying expanded descriptions and metadata</i></p>
</div>

#### E. Spotlight Quick Search (`Ctrl+K` / `⌘K`), IMDb ID Lookup & Progress Indicators
Instant search modal triggered by keyboard shortcut (`⌘K` on macOS, `Ctrl+K` on Windows/Linux) with three layout options (**Spotlight Bar**, **Action Button**, **Classic Full**), **direct title lookup by IMDb ID or URL** (`tt0903747`, `imdb:tt0903747`, `https://www.imdb.com/title/...`, `m.imdb.com`, localized paths), and 4 live search progress indicators (**Vanguard HUD**, **Laser Strip**, **Micro-Pill**, **Smart Button**).

---

### 3. Movie Collections & Franchises (TMDb Movie Sagas)
A dedicated experience for cinema enthusiasts: automatic grouping of movies into official sagas and franchises (*«Avatar»*, *«Dune»*, *«Star Wars»*, *«Marvel Cinematic Universe»*, etc.).
In v4.0.0, collections feature an expanded `1180px` hero modal, quality badges, a monitored toggle filter, sorting controls, prev/next collection navigation, 3 collection card styles, and a **1-click «Add Missing Movies»** action. Official collection posters and high-resolution backdrops are fetched automatically.

<div align="center">
  <img src="docs/screenshots/06_collections_franchises.jpg" alt="Movie Collections and Franchises" width="100%">
  <p><i>Movie collections and sagas catalog with completion tracking</i></p>
</div>

<div align="center">
  <img src="docs/screenshots/07_collection_modal.jpg" alt="Interactive Franchise Modal" width="75%">
  <p><i>Franchise modal displaying chronological release order and bulk library addition</i></p>
</div>

---

### 4. Smart Blocklist with Detailed Rejection Reasons
Automatic isolation of corrupt releases, fakes, and releases missing intended audio tracks. Every blocked item preserves the exact reason: *«Release does not contain wanted episodes»*, *«No seeders»*, *«Missing requested audio»*, *«Poor video/audio quality»*, *«Import failed»*.
<div align="center">
  <img src="docs/screenshots/08_blocklist.jpg" alt="Release Blocklist" width="100%">
  <p><i>Blocklist manager with rejection reason filtering and manual unblocking</i></p>
</div>

---

### 5. Activity & Download Queue
Real-time progress monitoring across all connected download clients (Transmission, qBittorrent, etc.): client instance name, download/upload rates, remaining seeding time under tracker rules, exact progress, and manual controls.
<div align="center">
  <img src="docs/screenshots/09_activity_queue.jpg" alt="Activity and Download Queue" width="100%">
  <p><i>Interactive download queue with transfer rate telemetry and seeding timers</i></p>
</div>

---

### 6. Premieres & Releases Calendar
Interactive calendar with monthly and weekly viewports. Color-coded status markers (*Unaired*, *Airing*, *Downloading*, *Downloaded*, *Missing*), premiere and finale flags, and **iCalendar (`.ics`) export** for live synchronization with Apple, Google, and mobile calendar apps.
<div align="center">
  <img src="docs/screenshots/10_calendar.jpg" alt="Aliasarr Releases Calendar" width="100%">
  <p><i>Interactive episode air date and movie release calendar with iCal export</i></p>
</div>

---

### 7. Release Lifecycle History
Transparent audit for every processed release: visual pipeline stages **Search $\to$ Grab $\to$ Decision $\to$ Download $\to$ Import** indicating the trigger (automated search / manual grab) and origin indexer.
<div align="center">
  <img src="docs/screenshots/11_history.jpg" alt="Release History Log" width="100%">
  <p><i>Step-by-step history log recording every cycle of release processing</i></p>
</div>

---

### 8. Design Studio (v4.0) & Settings Center
Full in-app visual customization alongside granular API key, integration, automation, and interface language (`RU`/`EN`) management:
- **3 Design Systems**: **Aliasarr Modern** (default ergonomics), **Servarr Classic** (Sonarr/Radarr-inspired layout with classic card title buttons), and **Custom Studio** (deep customization).
- **5 Calibrated Themes**: *Nordic Slate* (`slate`), *OLED Void* (`oled`), *Deep Midnight* (`indigo`), *Emerald Spruce* (`pine`), and *Daylight Paper* (`paper`), plus 6 Studio archetypes and 8 ready-made presets.
- **4 App Shells**: `Sidebar Left`, `Mini-Sidebar` (`72px`), `Top-Nav` (`Compact + More` / `Grouped` / `Icons Pill` with HUD/Drawer tasks widget), and `Floating Dock`.
- **Typography, Badge & Geometry Studio**: selectable UI/Mono fonts (*Geist*, *Outfit*, *Inter*, *Roboto*, *Syne*, *JetBrains Mono*), badge shapes/styles, `Fluid` / `Boxed (1500px)` container width, scrollbar modes, background grain/solid texture, optional GPU-safe blur (`off` by default), and JSON preset export/import.
<div align="center">
  <img src="docs/screenshots/12_settings.jpg" alt="System and UI Settings" width="100%">
  <p><i>Settings control panel for system configuration, API access, themes, and UI layout</i></p>
</div>

---

### 9. Security: Administrative Audit Logs
Chronological audit trail of all administrative and background operations: metadata synchronization, episode removals, settings changes, authentication events with user origin (`admin` / `scheduler`), timestamps, and client IP addresses.
<div align="center">
  <img src="docs/screenshots/13_audit_logs.jpg" alt="Audit Activity Logs" width="100%">
  <p><i>Detailed audit logs ensuring transparency and administrative security</i></p>
</div>

---

### 10. Backups, Rotation, and Instant Rollback
Generate full and configuration snapshots as ZIP + SQLite dumps. Automated scheduling, flexible retention policy (keeping last N snapshots), and the **Safety Rollback Snapshot** mechanism — automatically saving a fallback point immediately before applying any backup.
<div align="center">
  <img src="docs/screenshots/14_backups.jpg" alt="Backup and Restore Center" width="100%">
  <p><i>Backup management hub for scheduling, retention policies, and database restoration</i></p>
</div>

---

### 11. Fully-Featured REST API (Swagger / OpenAPI 3.1)
Built-in interactive Swagger UI documentation (`/api/docs`), covering every endpoint for managing titles, seasons, episodes, aliases, split-cours, collections, import lists, indexers, and download clients, plus the bilingual built-in Wiki (`/wiki` or `/docs`).
<div align="center">
  <img src="docs/screenshots/15_api_swagger.jpg" alt="Swagger OpenAPI Documentation" width="100%">
  <p><i>Interactive Swagger / OpenAPI 3.1 console for external integrations and scripting</i></p>
</div>

---

## Key Advantages & Killer Features

### 1. Scoped Aliases, Offset (+Number Shifting) & Season Splitter
Many popular anime and television series are cataloged on TheTVDB / TMDB as a **single season with continuous numbering** (e.g., 24–26 episodes in Season 1). Release groups on trackers, however, routinely package them as split-cours or standalone OVA/ONA arcs:
- **Part 1**: `Space Dandy TV-1 [01-13]`
- **Part 2**: `Space Dandy TV-2 [01-13]` or `Space Dandy 2nd Season [01-13]`
- **ONA / OVA / Specials**: story arcs packaged separately by trackers from the main season (Season `0` or dedicated episode ranges)

The **Scoped Aliases & Offset** feature and built-in **Season Splitter** support configuring part types (`TV / Season`, `Part`, `Cour`, `ONA / OVA / Special`), linking a search alias to a specific season/episode range, and applying a mathematical offset formula:

$$\text{Episode Number in Library} = \text{Episode Number in Torrent} + \text{Offset}$$

$$\text{Offset} = \text{Starting Episode Number in Card} - \text{Starting Episode Number in Release}$$

| Title & Part | Episodes in Card | Numbering on Tracker | Card Season | Range (From–To) | Offset | Resulting Match |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Space Dandy (Part 1)** | 1–13 | 01–13 | `1` | `1 – 13` | **0** | File `01.mkv` $+ 0 \to$ **S01E01** |
| **Space Dandy (Part 2)** | 14–26 | 01–13 | `1` | `14 – 26` | **+13** | File `01.mkv` $+ 13 \to$ **S01E14** |
| **Mushoku Tensei (Part 2)** | 12–23 | 01–12 | `1` | `12 – 23` | **+11** | File `01.mkv` $+ 11 \to$ **S01E12** |
| **Bleach: TYBW (Part 2)** | 14–26 | 01–13 | `1` | `14 – 26` | **+13** | File `01.mkv` $+ 13 \to$ **S01E14** |
| **Spy x Family (Part 2)** | 13–25 | 01–13 | `1` | `13 – 25` | **+12** | File `01.mkv` $+ 12 \to$ **S01E13** |

> [!TIP]
> Learn more in the [Scoped Aliases and Offsets Guide](docs/scoped_aliases_and_offsets.en.md).

---

### 2. Lossless Movie Merger (Multi-Part Releases)
- **Automatic Part Detection**: Identifies `CD1/CD2`, `Part 1/Part 2`, `Disc 1/Disc 2`, `Pt 1/Pt 2` patterns seamlessly.
- **Lossless Concatenation**: Merges all video, audio tracks, subtitles, and chapters without re-encoding via `mkvmerge` (MKVToolNix) with fallback to `ffmpeg -f concat -c copy`.
- **100% Seeding-Safe**: Download directory files are opened **strictly in Read-Only mode**. Active torrent seeding in your client is never interrupted or corrupted.
- **Clean Fallback**: If system merge tools are absent, files are imported according to Plex/Jellyfin multi-part standards (`Movie - part1.mkv`, `Movie - part2.mkv`).

---

### 3. Movie Editions & TMDb Franchises (Sagas)
- **Edition Recognition**: Extracts cut editions: *Director's Cut*, *Extended Edition*, *Special Extended Edition (SEE)*, *Theatrical Cut*, *IMAX Enhanced*, *Unrated / Uncut*, *Remastered*, *Criterion Collection*, *Open Matte*, etc.
- **Naming Tokens**: The `{Movie Edition}` token cleanly strips empty parentheses when no specific edition is detected.
- **Movie Sagas**: Native TMDb franchise navigation directly in your library with 1-click batch discovery and addition of missing installments.

---

### 4. Diverse Tracker Ecosystem & Naming Quirks
- **Smart Episode Parser (1400+ lines regex)**:
  - Formats: `S01E05`, `1x05`, `01-12`, «01-08 of 12» (recording total aired episodes), Roman numerals (`Season II`), ordinal prefixes (`1st Season`, `2nd Season`).
  - Studio & Voiceover tagging: *LostFilm*, *HDRezka*, *Red Head Sound*, *Cube in Cube*, *AniLibria*, *AniMedia*, *Studio Band*, etc.
  - Multi-language identification: distinct badges for `RU`, `EN`, `JP`, `MULTI`, `DUAL`.
  - Ongoing thread monitoring on trackers by `topic_guid` and URL, downloading only newly added episodes.
- **Favorite Release per Season**:
  - Pin a preferred release topic or release group to a specific season. Background tracker monitoring sticks to the chosen release without oscillating between alternatives.
- **Absolute Anime Episode Numbering**:
  - Seamlessly handles continuous absolute episode numbers (e.g. `01–1000+`) mapped to the appropriate seasons on TheTVDB.
- **Global Non-Video Content Filtering**:
  - Strict pruning of light novels, manga, comics, artbooks, scans, audiobooks, soundtracks, and e-books (`.epub`, `.fb2`, `.pdf`, `.cbr`, `[vols 1-11]`).
  - Protection against false positive matches on spin-offs and live-action adaptations.

---

### 5. Hardlinks & Selective Seeding
- **0 Bytes Used & 0 ms Import**: Instant file linking regardless of size (even an 80 GB 4K Remux) without duplicating disk storage.
- **Per-Tracker Seeding Rules**: Custom Seed Ratio and Seed Time thresholds for each individual tracker.
- **Safe Cleanup**: When seeding quotas are satisfied, the torrent is removed from the client while the library file remains intact (Inode reference count decrements).
- **Atomic EXDEV Fallback & Seeding Retention**: When media and downloads reside across different disks or mount points, Aliasarr performs an atomic copy fallback while **maintaining the active seeding state** in the torrent client without interruption.

> [!NOTE]
> Learn more in the [Hardlinks, Indexers, and Download Clients Guide](docs/hardlinks_indexers_and_clients.en.md).

---

### 6. 3-Level Upgrade Hierarchy & Downgrade Protection
- **Three Tiers of Quality Upgrades**:
  1. *Global Quality Profile* (`QualityProfile.upgrade_allowed` + Cutoff Quality & Score thresholds).
  2. *Title Card* («Upgrading» toggle with auto-reset once cutoff target is reached).
  3. *Granular Episode/Season* (manual upgrade request for a specific episode).
- **Quality Score Pinning (`imported_cf_score`)**:
  - Aliasarr persists the exact custom format score of imported files in the database, preventing infinite upgrade loops on identical or inferior releases.
- **Downgrade Protection**:
  - Before replacing an existing file, Aliasarr inspects the downloaded video file using MediaProbe/ffprobe.
  - If the actual media quality is inferior to the existing file on disk (for instance, a torrent header claimed 1080p but contained 480p), the replacement is **blocked**, the current file is preserved, and the bogus torrent is removed from the client.

> [!TIP]
> Learn more in the [Quality Upgrades and Tracking Guide](docs/quality_upgrades_and_tracking.en.md).

---

### 7. Companion Files (Subtitles, Audio) & Fonts
- **Subtitles and Audio**: Automatically transfers external subtitles (`.srt`, `.ass`, `.ssa`, `.vtt`) and audio streams (`.mka`, `.ac3`, `.flac`).
- **Anime Font Kits**: Copies companion font directories (`.ttf`, `.otf`) while writing `.plexignore` / `.embyignore` markers to prevent media servers from indexing fonts as media.
- **Clutter Filtration**: Discards openings (OP), endings (ED), samples, promos, trailers, and PV/CM files.

### 8. Changing a Title's Folder Without Losing Links
- **Pick the folder in the interface**: the "Change Folder" button on a title card opens the filesystem browser — navigate to an existing folder, type a path by hand, or create a new one.
- **Two modes**: move the contents of the old folder into the new one (episode paths in the database follow, the emptied folder is removed), or only update the stored path when the files were already relocated on the NAS.
- **Preview before applying**: how many files and how much data would move, whether the target folder exists, and whether another title already claims it.
- **No silent overwrites**: entries whose names already exist in the target are left in place and reported as conflicts in the operation result.

---

### 9. Bulk Library Import From Folders

Moving a collection over from another solution, or pointing Aliasarr at a library that is already laid out on disk — the "Library Import" flow from Sonarr and Radarr, reproduced one to one.

- **Root folder scan**: the "Library Import" button in the Library header lists the subfolders of the chosen root. Service directories (`extras`, `Subs`, `@eaDir`, dotfolders and friends) are dropped, and folders already bound to a title are counted separately instead of being offered again.
- **Matching in real time**: every row queries the metadata sources through a bounded pool and fills in as answers arrive. The folder name is parsed the way a release name is: `1080p`, `WEB-DL`, `S01-S09` and bracketed release groups are stripped, the year is extracted.
- **Built for Russian libraries**: `Дюна (Dune) (2021)` yields two search terms — when the Cyrillic title returns nothing, the Latin one is tried automatically.
- **Match confidence**: each option carries a percentage showing how close it is to the folder name. A confident match is filled in on its own; a doubtful one is flagged "No match found" and waits for a human decision.
- **Manual picking with autocomplete**: a row expands into a panel with a search field and the list of alternatives (poster, year, type, score). Rewrite the query and matching refreshes as you type; titles already in the library cannot be picked.
- **Duplicate protection**: the same title chosen for two folders is highlighted and held back from the import until the conflict is resolved.
- **Bulk parameters**: category, quality profile and monitoring are set for the whole list and overridden per row.
- **Import without moving files**: the title is created pointing at the existing folder, then synced with disk so episodes already sitting there are marked Downloaded straight away. Nothing is moved and nothing is renamed.

---

### 10. Automation: Import Lists, Delay Profiles, Tags & Recycle Bin
- **Import Lists**: scheduled discovery and auto-addition of new releases from **TMDb Lists**, **TMDb Person** (actor/director filmographies), and **Trakt Lists**.
- **Delay Profiles**: configurable grace periods before grabbing releases (by protocol/preference), with automatic bypass once target quality is met.
- **Tags**: unified tagging across titles, quality profiles, indexers, and delay rules to scope automation rules cleanly.
- **Recycle Bin**: safe temporary quarantine for deleted or upgraded video files, allowing one-click restoration or manual purge from the UI.

---

### 11. Filesystem Safety (255 Bytes) & Fake-IP Proxy Support
- **`NAME_MAX` (255-Byte UTF-8) Guard**: preflight validation for title paths plus atomic truncation of long filenames and temporary staging files (protecting against `ENAMETOOLONG` on Linux ext4/ZFS/XFS with long Japanese/Russian titles), surfaced with UI warnings.
- **Local `MediaCover` Cache & Fake-IP Support**: posters and backdrops are cached locally (`/config/MediaCover`), while SSRF protection explicitly allows **`198.18.0.0/15` Fake-IP** ranges for transparent proxies (*Clash*, *Sing-box*, *Xray*, *Keenetic*, *SmartDNS*).

---

## Feature Comparison Matrix: Aliasarr vs Sonarr vs Radarr

| Capability | Aliasarr | Sonarr v4 | Radarr v5 |
| :--- | :---: | :---: | :---: |
| **All-in-One Suite (Movies + TV Series + Anime)** | **Yes (Unified Service)** | No (TV Series Only) | No (Movies Only) |
| **Multilingual Aliases (EN / RU / JP / Kanji)** | **Native (`/`, `\|` splitting)** | Limited | Limited |
| **Scoped Aliases (+Offset Shifting for Split-Cours)** | **Native with formulas** | No | Not Applicable |
| **Season Splitter (Split-Cour / ONA / OVA)** | **Built-in editor** | No | Not Applicable |
| **Lossless Movie Merger (CD1+CD2 Concatenation)** | **Automatic (mkvmerge/ffmpeg)** | No | Requires manual merge |
| **TMDb Sagas & Franchises (1-Click Collection Import)**| **Native with saga progress**| No | Basic Lists |
| **Import Lists (TMDb / Trakt), Delay Profiles, Tags** | **Native in unified UI** | Separate instances | Separate instances |
| **Title Lookup by IMDb ID & URL (`tt...`)** | **Native (`tt...` / URL)** | Yes | Yes |
| **Regional Tracker Parsing («01-08 of 12», dub groups)**| **100% Comprehensive** | Frequently fails | Frequently fails |
| **Ongoing Tracker Thread Sync (Selective Updates)** | **Yes (Incremental Grabs)** | No | No |
| **Downgrade Protection (MediaProbe Inspection)** | **Yes (Real File Inspection)**| Header-based only | Header-based only |
| **Per-Tracker Seeding Rules (Ratio / Time Limits)** | **Customized per Tracker** | Limited | Limited |
| **Built-in pure-Python Media Inspector** | **Yes (Zero Dependencies)** | Requires ffprobe | Requires ffprobe |
| **RBAC (6 Roles, 23 Permissions) & 2FA TOTP** | **Native in Web UI** | No | No |
| **Autonomous 100-Year Self-Signed SSL** | **Yes (Auto-Renewing)** | No | No |
| **3 Design Systems & Design Studio (0 ms Build)** | **Modern / Servarr / Studio + 5 Themes** | Fixed UI | Fixed UI |
| **Spotlight Quick Search (`Ctrl+K` / `⌘K`)** | **Yes (3 layouts, 4 indicators)** | No | No |
| **Multi-Arch Docker (`linux/amd64`, `linux/arm64`)** | **Yes (GHCR)** | Yes | Yes |
| **Torrent Isolation by Hash** | **Yes (never touches foreign torrents)** | Potential conflicts | Potential conflicts |

---

## Quickstart (Docker & Docker Compose)

The fastest and most reliable deployment method is using the pre-built **multi-arch** container from GitHub Container Registry (GHCR), supporting **`linux/amd64`** and **`linux/arm64`** (x86_64 servers, Raspberry Pi, ARM NAS, Apple Silicon).

### 1. Launch with Docker Compose (Recommended)

Create a `docker-compose.yml` file:

```yaml
services:
  aliasarr:
    image: ghcr.io/lqwestl/aliasarr:latest
    container_name: aliasarr
    restart: unless-stopped
    ports:
      - "8989:8989"   # HTTP Web UI and REST API
      - "9898:9898"   # HTTPS port (when SSL is enabled)
    environment:
      - PUID=1000
      - PGID=1000
      - TZ=UTC
      # - DATABASE_URL=sqlite:////config/aliasarr.db   # Default SQLite WAL
    volumes:
      - ./config:/config                  # Database, settings, MediaCover, certs, and backups
      - /mnt/storage:/data                # Shared root volume for instant Hardlinks:
                                          #   /mnt/storage/downloads -> /data/downloads
                                          #   /mnt/storage/media     -> /data/media
```

Start the container:

```bash
docker compose up -d
```

Access the web interface at `http://localhost:8989` (or `https://localhost:9898` when SSL is enabled).

---

### 2. Launch via Docker CLI

```bash
docker run -d \
  --name=aliasarr \
  --restart=unless-stopped \
  -p 8989:8989 \
  -p 9898:9898 \
  -e PUID=1000 \
  -e PGID=1000 \
  -e TZ=UTC \
  -v $(pwd)/config:/config \
  -v /mnt/storage:/data \
  ghcr.io/lqwestl/aliasarr:latest
```

---

### Import Kinorium lists

Under **Settings → Automation → Import lists**, choose **Kinorium** and paste a public collection or watchlist URL, such as `https://ru.kinorium.com/user/123/collection/movie/456/`. Remove any query string or fragment. Open **Preview** to review new titles, existing titles and skipped matches before enabling the list. Aliasarr checks enabled lists every six hours by default. Turn on **Search and download after adding** for automatic downloads.

A public list can contain up to 500 movies and series. Aliasarr checks directors or cast for ambiguous matches and tries the next configured provider if the match remains uncertain. Unconfirmed titles stay in the preview. Removing a title from Kinorium keeps it in your library.

## Environment Variables and Volume Structure

### Volume Mounting Strategy
For **Hardlinks** to operate with maximum speed and zero storage duplication, the downloads directory and media library must reside within the **same filesystem mount (`/data`)**:

```
/mnt/storage/             --> /data/
├── downloads/            <-- Inbound downloads directory for qBittorrent / Transmission
└── media/
    ├── serials/          <-- Root series directory
    ├── films/            <-- Root movies directory
    └── anime/            <-- Root anime directory
```

### Key Environment Variables

| Variable | Default Value | Description |
| :--- | :---: | :--- |
| `PUID` | `1000` | User ID the Aliasarr process runs as (in Docker); it also owns created files and `/config` |
| `PGID` | `1000` | Group ID of the process and created files |
| `ALIASARR_RUN_AS_ROOT` | empty | `true` runs the process as root, as it used to (when the library cannot be made accessible to PUID/PGID) |
| `TZ` | `UTC` | Server timezone for calendar and background scheduling |
| `DATABASE_URL` | `sqlite:////config/aliasarr.db` | Database URI (`sqlite://` and `postgresql+psycopg2://` supported) |
| `ALIASARR_PORT` | `8989` | HTTP server port |
| `ALIASARR_BACKUP_DIR` | `/config/backups` | Directory for storing automated backups |
| `ALIASARR_TRUSTED_PROXIES` | empty | Comma-separated trusted reverse proxy IPs/CIDRs for `X-Forwarded-For`, `X-Real-IP` and `X-Forwarded-Proto` (the rightmost `X-Forwarded-For` address that is not one of these proxies is the client) |
| `ALIASARR_TRUST_CF_CONNECTING_IP` | empty | `true` when Aliasarr sits behind Cloudflare: the client IP is then taken from `CF-Connecting-IP` (only from trusted proxies) |
| `ALIASARR_ALLOWED_HOSTS` | empty | Extra comma-separated host names on which password-less LAN access works. IP addresses, single-label names and internal domains (`.local`, `.lan`, `.home.arpa`, …) are always allowed |
| `ALIASARR_CORS_ORIGINS` | empty | Comma-separated origins of third-party dashboards allowed to call the API from a browser with `X-Api-Key` (cookies are not shared with them) |
| `ALIASARR_OIDC_ISSUER` | empty | HTTPS issuer URL that enables [OIDC sign-in](#oidc-sign-in) |

---

## System Architecture

```
                             ┌───────────────────────────────────────────┐
                             │            Web Browser / Clients          │
                             │  (Modern / Servarr Classic / Studio SPA)  │
                             └─────────────────────┬─────────────────────┘
                                                   │ REST API / WebSocket
                                                   ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                                   FastAPI Core                                    │
│                                                                                   │
│  ┌─────────────────┐    ┌──────────────────┐    ┌──────────────────────────────┐  │
│  │  Auth & RBAC    │    │  DecisionEngine  │    │      Metadata Provider       │  │
│  │(2FA, 23 perms)  │    │(Scores, Cutoff,  │    │(TMDB, IMDb ID, TVMaze,       │  │
│  │                 │    │ Delay Profiles)  │    │ SkyHook, TVDB, Sagas)        │  │
│  └─────────────────┘    └────────┬─────────┘    └──────────────────────────────┘  │
│                                  │                                                │
│  ┌───────────────────────────────────────────────┐   ┌─────────────────────────┐  │
│  │        Universal Parser & Release Matcher     │   │   APScheduler Workers   │  │
│  │ (Scoped Aliases, Season Splitter, ONA/OVA)    │   │(AutoSearch, ImportLists)│  │
│  └───────────────────────┬───────────────────────┘   └────────────┬────────────┘  │
└──────────────────────────┼────────────────────────────────────────┼───────────────┘
                           │                                        │
           ┌───────────────┴───────────────┐        ┌───────────────┴───────────────┐
           ▼                               ▼        ▼                               ▼
┌──────────────────────┐       ┌──────────────────────┐ ┌───────────────────────────┐
│   Torznab / Nyaa     │       │   Download Clients   │ │      Postprocess Hub      │
│     Indexers         │       │ (qBit, Transmission, │ │ (Hardlinks, Lossless Merge│
│(RateLimiter, Backoff)│       │  Deluge, rTorrent)   │ │  255B Guard, Recycle Bin) │
└──────────────────────┘       └──────────────────────┘ └─────────────┬─────────────┘
                                                                      │ Inode Link / Concat
                                                                      ▼
                                                        ┌───────────────────────────┐
                                                        │       Media Library       │
                                                        │  (Plex, Jellyfin, Emby)   │
                                                        └───────────────────────────┘
```

---

## Security, RBAC, and Audit

1. **Role-Based Access Control (RBAC — 6 Roles, 23 Permissions)**:
   - `Owner` — Primary instance owner (non-deletable superadmin).
   - `Admin` — Manages settings, users, backups, and the library. With OIDC enabled, some operations are reserved for the owner.
   - `Moderator` — Library management, quality profiles, indexers, downloaders, and bulk import.
   - `User` — Adding titles and manual release search/grab.
   - `Viewer` — Read-only access to library items, calendar schedules, and history.
   - `Custom` — Granular assignment of any subset of the 23 permission flags.
2. **Two-Factor Authentication (2FA TOTP)**:
   - Standard RFC 6238 TOTP compatible with Google Authenticator, Aegis, 1Password, Bitwarden, Apple Keychain, etc.
   - Supports per-account or enforced policies (`users_choice` / `enforce_all`). If a device is lost, 2FA can be reset by an Owner/Admin in User Management (`Settings → Users`) or credentials reset via CLI (`python -m app.cli reset-admin`).
3. **Autonomous Self-Signed SSL**:
   - Automated generation of RSA 2048 X.509 certificates with maximum validity (~100 years).
   - Automatic renewal 30 days prior to expiration.
4. **Transactional Safety Rollback Snapshot**:
   - Creates an automated database snapshot immediately before restoring any backup; any restore error triggers a full transaction rollback preventing partial state corruption.
5. **SSRF, Path Traversal & `ENAMETOOLONG` Guards**:
   - Poster fetching blocks private networks (RFC1918), loopback (`127.0.0.1`, `::1`), and cloud metadata services (`169.254.169.254`), while explicitly permitting **`198.18.0.0/15` Fake-IP** ranges for transparent proxies (Clash / Sing-box / Xray / Keenetic / SmartDNS).
   - Title paths and filenames are sanitized against directory traversal and checked against the Linux `NAME_MAX` 255-byte UTF-8 limit.
6. **Non-Root Docker Container (`PUID:PGID`)**:
   - Runs as an unprivileged user with automatic volume permission mapping via the bundled entrypoint script.

### OIDC sign-in

Create local accounts in Aliasarr and set a new owner password before enabling OIDC. Aliasarr rejects the factory owner password `admin` while OIDC is enabled. Register an Authorization Code client with PKCE (`S256`) and query response mode at your identity provider. Register this exact callback URL and set the corresponding container environment variables.

```dotenv
ALIASARR_OIDC_ISSUER=https://id.example.org
ALIASARR_OIDC_CLIENT_ID=aliasarr
ALIASARR_OIDC_CLIENT_SECRET=<client-secret>
ALIASARR_OIDC_REDIRECT_URI=https://aliasarr.example.org/api/v1/auth/oidc/callback
ALIASARR_OIDC_USERS='{"<sub-for-alex>":"alex","<sub-for-sam>":"sam"}'
ALIASARR_OIDC_GROUP_ROLES='{}'
```

Browsers need HTTPS access to Aliasarr and the provider. The container needs HTTPS access to the provider's discovery, signing keys, and token endpoints. Use the exact `issuer` from the discovery document.

`ALIASARR_OIDC_USERS` maps each verified ID-token `sub` to an existing non-owner username. Set `ALIASARR_OIDC_GROUP_ROLES='{}'` to use local roles, or set a map such as `{"aliasarr-staff":"moderator","aliasarr-users":"user"}`. With group mapping enabled, sign-in requires a matching group. Aliasarr saves the highest matching role to the local account in this order: `admin`, `moderator`, `user`, `viewer`.

To enable OIDC sign-in for the owner, set `ALIASARR_OIDC_OWNER_SUB` to the owner's exact `sub` from the configured issuer. This grants access to the existing owner account. Keep that subject out of `ALIASARR_OIDC_USERS`. You can omit `ALIASARR_OIDC_USERS` for an owner-only setup. When using group mapping, the owner must also match a group mapped to `admin`.

| Variable | Purpose |
|---|---|
| `ALIASARR_OIDC_BUTTON_TEXT` | Custom label for the sign-in button, which defaults to “Sign in with OIDC”. |
| `ALIASARR_OIDC_SCOPES` | Space-separated scopes. Defaults to `openid groups` with group mapping enabled and `openid` otherwise. Aliasarr always requests `openid`. |
| `ALIASARR_OIDC_GROUPS_CLAIM` | Top-level ID-token claim containing a list of group names. Defaults to `groups`. |
| `ALIASARR_OIDC_TOKEN_AUTH_METHOD` | Defaults to `client_secret_basic`. Also supports `client_secret_post` and `none`. Leave `ALIASARR_OIDC_CLIENT_SECRET` empty for `none`. |
| `ALIASARR_OIDC_SESSION_SECRET` | Secret for signing the temporary OIDC cookie. Generate it with `openssl rand -hex 32` and configure the same value in all workers or replicas. If omitted, each process generates its own key and an in-progress sign-in is lost on restart. |

Setting the issuer requires authentication even on local addresses. Mapped non-owner accounts sign in through OIDC and their per-user API keys are disabled. The owner can still sign in with a local password. Aliasarr rejects OIDC sign-in for accounts with Aliasarr TOTP enabled or when Aliasarr requires TOTP for all users.

OIDC sessions last up to an hour. A change to the issuer or subject requires a new sign-in. On the next OIDC sign-in, a role change or loss of access revokes prior OIDC sessions. Disable a local account to revoke its access immediately. When removing a non-owner binding or disabling OIDC, review the roles saved by group mapping and disable accounts that should remain unable to sign in locally. To revoke the owner's OIDC access, remove `ALIASARR_OIDC_OWNER_SUB` and apply the configuration. The next request rejects the old OIDC session. Local owner sessions remain valid.

With OIDC enabled, only the owner can manage other users' accounts, download or restore backups, and configure or test notification scripts. Backup notifications contain text only. Aliasarr records successful OIDC sign-ins in the audit log. It logs invalid configuration variable names at startup and returns `503` on affected requests.

If Aliasarr previously ran without a password, rotate the shared API key and update integrations when enabling OIDC. The old configuration may have exposed this key to browsers, and it still grants owner access.

---

## REST API and Automation

Aliasarr exposes an open RESTful API with integrated interactive Swagger documentation (`/api/docs`) alongside the built-in Wiki (`/wiki` or `/docs`):

```bash
# Get all titles in library
curl -X GET "http://localhost:8989/api/v1/shows" \
  -H "X-Api-Key: YOUR_API_KEY"

# Add a scoped search alias with offset (+Offset)
curl -X POST "http://localhost:8989/api/v1/shows/42/aliases" \
  -H "X-Api-Key: YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "text": "Space Dandy TV-2",
    "season_number": 1,
    "episode_start": 14,
    "episode_end": 26,
    "episode_offset": 13
  }'

# Trigger an immediate search for wanted episodes
curl -X POST "http://localhost:8989/api/v1/search/wanted" \
  -H "X-Api-Key: YOUR_API_KEY"
```

---

## Documentation and Guides

- [Hardlinks, Indexers, and Download Clients Guide](docs/hardlinks_indexers_and_clients.en.md)
- [Scoped Aliases, Split-Cours, and Episode Offsets Guide](docs/scoped_aliases_and_offsets.en.md)
- [3-Level Quality Upgrades and Release Tracking Guide](docs/quality_upgrades_and_tracking.en.md)
- [Interactive Built-in Wiki](web/wiki.html) (accessible directly in the application menu)

---

## License

This project is licensed under the **[GNU General Public License v3.0](LICENSE)**. You are free to use, modify, and distribute the code under the condition that derivative works remain open-source.

<div align="center">
  <sub>Engineered with care for cinema, television, and anime enthusiasts. Aliasarr Team.</sub>
</div>
