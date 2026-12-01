from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlsplit
import json
import subprocess

from bs4 import BeautifulSoup

SOURCE_DIR = Path(__file__).parent / "source"
ORIGIN = "https://vertex.degree/"


def fetch(path):
    target = SOURCE_DIR / path
    if target.is_file() and target.stat().st_size > 0:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")
    try:
        subprocess.run([
            "curl.exe", "-fsSL", "--retry", "2", "--max-time", "45",
            urljoin(ORIGIN, path), "-o", str(temporary),
        ], check=True)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def html(path):
    return BeautifulSoup((SOURCE_DIR / path).read_text(encoding="utf-8"), "html.parser")


def download_sources():
    fetch("contents.html")
    toc = html("contents.html")
    parts = []
    for item in toc.select("li.part"):
        part_link = item.find("a", recursive=False)
        chapters = []
        for chapter in item.select("ol.toc-part > li"):
            link = chapter.find("a", recursive=False)
            sections = [
                {"id": urlsplit(section["href"]).fragment, "title": section.get_text(" ", strip=True)}
                for section in chapter.select("a.sectionlink")
            ]
            chapters.append({"path": link["href"], "title": link.get_text(" ", strip=True), "sections": sections})
        parts.append({"path": part_link["href"], "title": part_link.get_text(" ", strip=True), "chapters": chapters})
    (SOURCE_DIR / "manifest.json").write_text(json.dumps(parts, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    metadata = ["index.html", "book.html", "author.html", "history.html", "style.css"]
    pages = [page for part in parts for page in [part["path"]] + [c["path"] for c in part["chapters"]]]
    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(fetch, pages + metadata))
    assets = {"images/volcano.ico", "images/logo-2.png"}
    for path in pages + metadata[:-1]:
        for image in html(path).select("img[src], source[src]"):
            url = urlsplit(urljoin(urljoin(ORIGIN, path), image["src"]))
            if url.netloc == "vertex.degree":
                assets.add(url.path.lstrip("/"))
    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(fetch, sorted(assets)))
    print(f"{len(pages)} book pages, {len(assets)} image assets")


if __name__ == "__main__":
    download_sources()
