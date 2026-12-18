#!/usr/bin/env python3
"""Validate Markdown relative links/anchors/images and embedded JS in web/wiki.html."""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def gfm_slug(heading: str) -> str:
    slug = heading.strip().lower()
    slug = re.sub(r"[^\w\s-]", "", slug, flags=re.UNICODE)
    return slug.replace(" ", "-")


def check_markdown(errors: list[str]) -> int:
    md_files = [ROOT / "README.md", ROOT / "README.en.md", *sorted((ROOT / "docs").glob("*.md"))]
    for path in md_files:
        text = path.read_text(encoding="utf-8")
        headings = [gfm_slug(h) for h in re.findall(r"^#{1,6}\s+(.+)$", text, flags=re.MULTILINE)]
        for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", text):
            target = match.group(1).strip()
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            if target.startswith("#"):
                slug = target[1:]
                if slug not in headings:
                    errors.append(f"{path.relative_to(ROOT)}: broken anchor #{slug}")
                continue
            file_part = target.split("#", 1)[0]
            if not (path.parent / file_part).exists():
                errors.append(f"{path.relative_to(ROOT)}: missing target {file_part}")
        for match in re.finditer(r'<img\s+[^>]*src="([^"]+)"', text):
            src = match.group(1).strip()
            if src.startswith(("http://", "https://", "data:")):
                continue
            if not (path.parent / src).exists():
                errors.append(f"{path.relative_to(ROOT)}: missing image {src}")
    return len(md_files)


def check_wiki(errors: list[str]) -> int:
    wiki_path = ROOT / "web" / "wiki.html"
    wiki = wiki_path.read_text(encoding="utf-8")
    ids = set(re.findall(r'\bid="([^"]+)"', wiki))
    for href in re.findall(r'href="#([^"]+)"', wiki):
        if href not in ids:
            errors.append(f"web/wiki.html: broken internal anchor #{href}")

    scripts = re.findall(r"<script>([\s\S]*?)</script>", wiki)
    for idx, script in enumerate(scripts):
        proc = subprocess.run(["node", "--check"], input=script, text=True, capture_output=True)
        if proc.returncode != 0:
            errors.append(f"web/wiki.html inline script #{idx}: node --check failed:\n{proc.stderr}")
    return len(scripts)


def main() -> int:
    errors: list[str] = []
    md_count = check_markdown(errors)
    script_count = check_wiki(errors)
    print(f"Checked {md_count} markdown files and web/wiki.html ({script_count} inline scripts).")
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print("Documentation links, anchors, images, and Wiki JS are valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
