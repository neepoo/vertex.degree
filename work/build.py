"""Build the portable bilingual reader from the captured and translated pages."""

import argparse
import base64
from functools import cache
from html import escape
import io
import json
import mimetypes
from pathlib import Path
import posixpath
from urllib.parse import quote, unquote, urljoin, urlsplit

from bs4 import Tag
from PIL import Image

from units import SOURCE, WORK, ZH, parse_page, render_page

BASE = "https://vertex.degree/"
ROMAN = ("I", "II", "III", "IV", "V", "VI", "VII")
EXTRAS = {"book.html": "关于本书", "author.html": "关于作者", "history.html": "版本历史"}
LANGUAGE_KEY = (
    '<p class="language-key"><span lang="en">English</span>'
    '<span>简体中文</span></p>'
)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def page_id(path):
    if path == "index.html":
        return "top"
    if path == "contents.html":
        return "contents"
    return path.removesuffix(".html").removesuffix("/index").replace("/", "--")


def anchor_id(path, fragment):
    return f"{page_id(path)}--{fragment}" if fragment else page_id(path)


def source_url(path):
    return BASE + path.removesuffix("index.html").removesuffix(".html")


def page_path(path):
    path = unquote(path).lstrip("/")
    if not path or path.endswith("/"):
        return path + "index.html"
    if (SOURCE / f"{path}/index.html").is_file():
        return f"{path}/index.html"
    if not posixpath.splitext(path)[1]:
        return path + ".html"
    return path


def fragment_url(path, fragment):
    return "#" + quote(anchor_id(path, fragment), safe=":-._~")


@cache
def embed_image(path):
    source = SOURCE / path
    if not source.is_file():
        raise FileNotFoundError(f"Missing book figure {source}")
    mime, _ = mimetypes.guess_type(source.name)
    raw = source.read_bytes()
    # The figures are line art: lossless WebP keeps every pixel and is
    # roughly 40% smaller than the original PNG. Keep the PNG if it wins.
    if mime == "image/png":
        with Image.open(io.BytesIO(raw)) as image:
            if image.mode == "P":
                image = image.convert("RGBA" if "transparency" in image.info else "RGB")
            webp = io.BytesIO()
            image.save(webp, "WEBP", lossless=True, method=4, quality=80)
        if webp.tell() < len(raw):
            mime, raw = "image/webp", webp.getvalue()
    data = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{data}"


def translate_content(path, preview, proof):
    translation_file = ZH / f"{path}.json"
    if translation_file.exists():
        translations = read_json(translation_file)
        if all(isinstance(item, str) and item.strip() for item in translations):
            return render_page(path, translations, bilingual=True)
    if proof:
        return parse_page(path)[1]
    if preview:
        return None
    raise ValueError(f"Missing completed translation for {path}")


def language_text(element, language):
    if translated := element.select_one(f".parallel-{language}"):
        return translated.get_text(" ", strip=True)
    return element.get_text(" ", strip=True) if language == "zh" else ""


def title_from(blocks, default, language="zh"):
    for block in blocks or []:
        if title := block.find("h1"):
            return language_text(title, language) or default
    return default


def heading_text(chinese, english):
    if not english:
        return escape(chinese)
    return (f'<span class="parallel"><span class="parallel-en" lang="en">{escape(english)}</span>'
            f'<span class="parallel-zh" lang="zh-CN">{escape(chinese)}</span></span>')


def normalize(blocks, path, chapter_number, translated_paths):
    figure_number = 0
    section_number = 0
    sections = []
    for block in blocks:
        for element in block.find_all(True):
            for attr in list(element.attrs):
                if attr.startswith("on"):
                    del element[attr]
            if element.has_attr("id"):
                element["id"] = anchor_id(path, element["id"])
            if element.name == "a" and element.has_attr("href"):
                absolute = urljoin(BASE + path, element["href"])
                parts = urlsplit(absolute)
                linked = page_path(parts.path)
                if parts.netloc == "vertex.degree" and linked in translated_paths and not parts.query:
                    element["href"] = fragment_url(linked, unquote(parts.fragment))
                else:
                    element["href"] = absolute
            if element.name == "img":
                parts = urlsplit(urljoin(BASE + path, element["src"]))
                if parts.netloc != "vertex.degree":
                    raise ValueError(f"{path}: non-local figure {element['src']}")
                element["src"] = embed_image(unquote(parts.path).lstrip("/"))
                element["loading"] = "lazy"
                element["decoding"] = "async"
                if not element.has_attr("alt"):
                    parent = element.find_parent("figure")
                    caption = parent.find("figcaption", recursive=False) if parent else None
                    element["alt"] = language_text(caption, "zh") if caption else "原书插图"
            classes = element.get("class", [])
            if element.name == "h2" and element.has_attr("id"):
                if "chapter-section" in classes:
                    section_number += 1
                    element["data-num"] = f"{chapter_number}.{section_number}"
                sections.append(element)
            if element.name == "figcaption" and element.parent.name == "figure":
                parent_classes = element.parent.get("class", [])
                if set(parent_classes) & {"bookfig", "bonusfig"}:
                    figure_number += 1
                    prefix = f"{chapter_number}." if "bookfig" in parent_classes else ""
                    element["data-num"] = f"图 {prefix}{figure_number}"
    return sections


def chapter_link(entry, translated_paths, title=None):
    path, label, display = entry
    target = fragment_url(path, "") if path in translated_paths else source_url(path)
    number = f'<span class="nav-num">{label}</span>' if label else ""
    classes = ' class="pending"' if path not in translated_paths else ""
    return f'<a id="nav-{page_id(path)}" href="{target}"{classes}>{number}{escape(title or display)}</a>'


def render_chapter(entry, blocks, translated_paths, before=None, after=None):
    path, label, display = entry
    title = title_from(blocks, display)
    title_html = heading_text(title, title_from(blocks, "", "en"))
    heading = f"第 {label} 章" if label.isdigit() else f"附录 {label}" if label else "书目与版本"
    blocks = [block for block in blocks if not block.find("h1")]
    sections = normalize(blocks, path, label, translated_paths)
    links = []
    for section in sections:
        number = section.get("data-num", "")
        text = f"{number} {language_text(section, 'zh')}".strip()
        links.append(f'<li><a href="#{quote(section["id"], safe=":-._~")}">{escape(text)}</a></li>')
    outline = (
        f'<details class="section-list"><summary>本章目录</summary><ul>{"".join(links)}</ul></details>'
        if links else ""
    )
    neighbors = []
    for neighbor, arrow in [(before, "←"), (after, "→")]:
        if neighbor:
            link_path, _, link_title = neighbor
            href = fragment_url(link_path, "") if link_path in translated_paths else source_url(link_path)
            suffix = "" if link_path in translated_paths else "（原文）"
            neighbors.append(f'<a href="{href}">{arrow} {escape(link_title)}{suffix}</a>')
    navigation = f'<nav class="chapter-end" aria-label="相邻章节">{"".join(neighbors)}</nav>' if neighbors else ""
    return f"""
      <article class="book-page" id="{page_id(path)}">
        <header class="page-head">
          <span class="page-kicker">{heading}</span>
          <h2>{title_html}</h2>
          <a class="source-link" href="{source_url(path)}">本页原文 ↗</a>
        </header>
        {outline}
        {LANGUAGE_KEY}
        <div class="chapter-body">{"".join(map(str, blocks))}</div>
        {navigation}
      </article>"""


def page_template(html):
    """Wrap a rendered page in an inert template so the browser parses it
    without building layout, loading figures or typesetting formulas.

    The reader script mounts one page at a time on demand."""
    page = html.strip()
    start = page.index(' id="') + 5
    return f'<template data-page="{page[start:page.index(chr(34), start)]}">{page}</template>'


def glossary(chapters, translated_paths):
    terms = []
    for line in (WORK / "glossary.tsv").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        en, zh, label = line.split("\t")
        path, _, _ = chapters[label]
        href = fragment_url(path, "") if path in translated_paths else source_url(path)
        link_text = f"第 {label} 章" if label.isdigit() else f"附录 {label}"
        terms.append(
            f'<tr><td lang="en">{escape(en)}</td><td>{escape(zh)}</td>'
            f'<td><a href="{href}">{link_text}</a></td></tr>'
        )
    return """
      <section class="glossary" id="glossary">
        <h2>英中术语表</h2>
        <p>按原书首次介绍或集中讲解的章节排列。</p>
        <table>
          <thead><tr><th scope="col">英文</th><th scope="col">简体中文</th><th scope="col">参见</th></tr></thead>
          <tbody>""" + "\n".join(terms) + """
          </tbody>
        </table>
      </section>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--preview", action="store_true", help="Include only completed translations.")
    modes.add_argument("--proof", action="store_true", help="Use untranslated originals for renderer QA.")
    parser.add_argument("--output", type=Path, default=WORK.parent / "index.html")
    args = parser.parse_args()
    if args.proof and args.output == WORK.parent / "index.html":
        parser.error("Proof mode requires a separate output file.")

    manifest = read_json(SOURCE / "manifest.json")
    catalog = read_json(WORK / "catalog.json")
    parts = []
    chapters = []
    for index, (part, names) in enumerate(zip(manifest, catalog, strict=True)):
        roman = ROMAN[index] if index < len(ROMAN) else ""
        entries = []
        for offset, (chapter, title) in enumerate(zip(part["chapters"], names[1:], strict=True)):
            label = str(len(chapters) + 1) if roman else "ABC"[offset]
            entry = (chapter["path"], label, title)
            entries.append(entry)
            chapters.append(entry)
        parts.append((part["path"], roman, names[0], part["title"], entries))

    data = {}
    paths = [path for path, *_ in parts] + [path for path, *_ in chapters] + list(EXTRAS)
    for path in paths:
        blocks = translate_content(path, args.preview, args.proof)
        if blocks:
            data[path] = blocks
    internal_paths = set(data) | {"index.html", "contents.html"}
    completed = sum(path in data for path, *_ in chapters)
    chapters = [(path, label, title_from(data.get(path), title)) for path, label, title in chapters]

    nav = []
    body = []
    for part_index, (path, roman, title, english_title, entries) in enumerate(parts):
        label = f"第 {roman} 篇" if roman else "附录"
        nav.append(f'<details class="nav-part"{" open" if part_index == 0 else ""}>'
                   f'<summary>{escape(label + " · " + title if roman else title)}</summary><ol>')
        if path in data:
            nav.append(f'<li>{chapter_link((path, "", "本篇导读" if roman else "附录导读"), internal_paths)}</li>')
        for entry in entries:
            item_path, _, display = entry
            nav.append(f'<li>{chapter_link(entry, internal_paths, title_from(data.get(item_path), display))}</li>')
        nav.append("</ol></details>")

        if path in data or any(entry[0] in data for entry in entries):
            blocks = [block for block in data.get(path, []) if not block.find("h1")]
            normalize(blocks, path, "", internal_paths)
            first_entry = next((entry for entry in entries if entry[0] in data), None)
            onward = (
                f'<nav class="chapter-end" aria-label="相邻章节"><span></span>'
                f'<a href="{fragment_url(first_entry[0], "")}">→ '
                f'{escape(title_from(data[first_entry[0]], first_entry[2]))}</a></nav>'
                if first_entry else ""
            )
            body.append(f'<section class="part-head book-page" id="{page_id(path)}">'
                        f'<span class="part-kicker">{label}</span><h2>{heading_text(title, english_title)}</h2>'
                        f'{LANGUAGE_KEY}'
                        f'<div class="chapter-body">{"".join(map(str, blocks))}</div>{onward}</section>')
        for chapter in entries:
            chapter_path = chapter[0]
            if chapter_path not in data:
                continue
            position = next(i for i, entry in enumerate(chapters) if entry[0] == chapter_path)
            body.append(render_chapter(
                chapters[position], data[chapter_path], internal_paths,
                chapters[position - 1] if position else None,
                chapters[position + 1] if position + 1 < len(chapters) else None,
            ))

    nav.append('<a class="nav-extra" href="#glossary">英中术语表</a>')
    for path, title in EXTRAS.items():
        href = fragment_url(path, "") if path in data else source_url(path)
        nav.append(f'<a class="nav-extra" href="{href}">{title}</a>')
        if path in data:
            body.append(render_chapter((path, "", title), data[path], internal_paths))

    preview_status = ""
    if args.preview and completed < len(chapters):
        preview_status = (
            f'<p class="build-status">翻译工作版 · 已收录 {completed}/{len(chapters)} 个章节与附录条目。'
            '目录中其余章节通往原文。</p>'
        )
    if args.proof:
        preview_status = '<p class="build-status">渲染校验 · 此文件含英文原文。</p>'
    homepage = translate_content("index.html", False, False)
    normalize(homepage, "index.html", "", internal_paths)
    introduction = next(p for block in homepage if (p := block.find("p")))
    first = next((fragment_url(path, "") for path, *_ in chapters if path in data), source_url(chapters[0][0]))
    mathjax = (SOURCE / "tex-svg-full.js").read_text(encoding="utf-8")
    license_text = (SOURCE / "mathjax-LICENSE").read_text(encoding="utf-8")
    mathjax_script = f'<script>\n/* MathJax 3.2.2, Apache License 2.0\n{license_text}\n*/\n{mathjax}\n</script>'
    template = (WORK / "reader.html").read_text(encoding="utf-8")
    replacements = {
        "STYLE": (WORK / "reader.css").read_text(encoding="utf-8"),
        "COVER": embed_image("images/logo.png"),
        "INTRO": introduction.decode_contents(),
        "FIRST": first,
        "STATUS": preview_status,
        "NAV": "\n".join(nav),
        "BOOK": "\n".join(map(page_template, body)),
        "GLOSSARY": glossary({entry[1]: entry for entry in chapters}, internal_paths),
        "MATHJAX": mathjax_script,
    }
    for key, value in replacements.items():
        template = template.replace(f"@@{key}@@", value)
    args.output.write_text(template, encoding="utf-8")
    print(f"{args.output.resolve()} — {completed}/{len(chapters)} sections, {args.output.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
