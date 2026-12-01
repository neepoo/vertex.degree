"""Extract readable units from the textbook HTML and restore translated prose."""

import argparse
from collections import Counter
from copy import copy
from dataclasses import dataclass
import json
from pathlib import Path
import re

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

WORK = Path(__file__).parent
SOURCE = WORK / "source"
UNITS = WORK / "units"
ZH = WORK / "zh"
BLOCKS = {
    "article", "aside", "blockquote", "dd", "div", "dl", "dt", "figcaption",
    "figure", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "li", "ol", "p",
    "section", "table", "tbody", "td", "th", "thead", "tr", "ul", "caption",
    "details", "summary",
}
LITERALS = {"pre", "code", "svg", "img", "picture", "video", "audio", "input", "br"}
FIXED_CLASSES = {"math", "citation", "footnote-ref", "footnote-back"}
MARKER = re.compile(r"⟦(/?)([1-9][0-9]*)⟧")


def clean_text(text):
    return re.sub(r"\s+", " ", text)


def serialize(nodes, markers):
    fragments = []
    for node in nodes:
        if isinstance(node, Comment):
            continue
        if isinstance(node, NavigableString):
            fragments.append(clean_text(str(node)))
            continue
        idx = len(markers) + 1
        atomic = (node.name in LITERALS or FIXED_CLASSES.intersection(node.get("class", []))
                  or not re.search(r"[A-Za-z]", node.get_text()))
        markers[idx] = (atomic, node)
        fragments.append(f"⟦{idx}⟧")
        if not atomic:
            fragments.append(serialize(node.contents, markers))
            fragments.append(f"⟦/{idx}⟧")
    return "".join(fragments)


@dataclass
class Unit:
    nodes: list
    text: str
    markers: dict

    def replace(self, translation, bilingual=False):
        expected = Counter(match.group() for match in MARKER.finditer(self.text))
        actual = Counter(match.group() for match in MARKER.finditer(translation))
        if expected != actual:
            raise ValueError(f"marker mismatch, missing {dict(expected - actual)}, extra {dict(actual - expected)}")
        stack = []
        rendered = []

        def append(node):
            if stack:
                stack[-1][1].append(node)
            else:
                rendered.append(node)

        end = 0
        for match in MARKER.finditer(translation):
            prefix = translation[end:match.start()]
            if prefix:
                append(NavigableString(prefix))
            closing, number = match.groups()
            index = int(number)
            atomic, original = self.markers[index]
            if closing:
                if not stack or stack[-1][0] != index:
                    raise ValueError(f"incorrect marker nesting at {match.group()}")
                stack.pop()
            elif atomic:
                append(copy(original))
            else:
                wrapper = Tag(name=original.name, attrs=copy(original.attrs))
                append(wrapper)
                stack.append((index, wrapper))
            end = match.end()
        if stack:
            raise ValueError(f"unclosed marker {stack[-1][0]}")
        if translation[end:]:
            append(NavigableString(translation[end:]))
        first = self.nodes[0]
        leading = re.match(r"\s*", str(first))[0] if type(first) is NavigableString else ""
        last = self.nodes[-1]
        trailing = re.search(r"\s*$", str(last))[0] if type(last) is NavigableString else ""
        if bilingual and translation != self.text:
            pair = Tag(name="span", attrs={"class": "parallel"})
            english = Tag(name="span", attrs={"class": "parallel-en", "lang": "en"})
            chinese = Tag(name="span", attrs={"class": "parallel-zh", "lang": "zh-CN"})
            for node in self.nodes:
                english.append(copy(node))
            for element in english.select("[id]"):
                del element["id"]
            for node in rendered:
                chinese.append(node)
            pair.append(english)
            pair.append(chinese)
            rendered = [pair]
        if leading:
            first.insert_before(NavigableString(leading))
        for node in rendered:
            first.insert_before(node)
        if trailing:
            first.insert_before(NavigableString(trailing))
        for node in self.nodes:
            node.extract()


def prose_units(block):
    group = []

    def flush():
        if group:
            markers = {}
            text = serialize(group, markers).strip()
            if re.search(r"[A-Za-z]", text):
                return Unit(list(group), text, markers)
        return None

    for child in list(block.contents):
        if isinstance(child, Tag) and child.name in BLOCKS | {"pre", "script", "style"}:
            unit = flush()
            if unit:
                yield unit
            group.clear()
            if child.name in BLOCKS:
                yield from prose_units(child)
        else:
            group.append(child)
    unit = flush()
    if unit:
        yield unit


def parse_page(path):
    source = SOURCE / path
    document = BeautifulSoup(source.read_text(encoding="utf-8-sig"), "html.parser")
    for unwanted in document.select(".breadcrumb, .solidbg.footer, script"):
        unwanted.decompose()
    for heading in document.select('section[id="footnotes"] > h2[id="footnotes"]'):
        del heading["id"]
    blocks = []
    for block in document.body.find_all("div", recursive=False):
        classes = block.get("class", [])
        if "solidbg" in classes and block.get_text(strip=True):
            if path == "contents.html" and "list" in classes:
                continue
            if path == "index.html":
                # The reader provides its own homepage navigation.
                if "title" in classes and not block.find("h1"):
                    continue
                for image in block.select("img[onmouseover], img[onmouseout]"):
                    image.attrs.pop("onmouseover", None)
                    image.attrs.pop("onmouseout", None)
            blocks.append(block)
    if not blocks:
        raise ValueError(f"{path}: no textbook content")
    units = [unit for block in blocks for unit in prose_units(block)]
    return document, blocks, units


def render_page(path, translations, *, bilingual=False):
    """Return the original content blocks with the translated units applied."""
    _, blocks, units = parse_page(path)
    if not isinstance(translations, list) or len(translations) != len(units):
        count = len(translations) if isinstance(translations, list) else "invalid"
        raise ValueError(f"{path}: expected {len(units)} translated units, got {count}")
    for index, (unit, value) in enumerate(zip(units, translations), 1):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{path}: empty or invalid translation at unit {index}")
        try:
            unit.replace(value.strip(), bilingual)
        except ValueError as error:
            raise ValueError(f"{path}: unit {index}: {error}") from error
    for block in blocks:
        for element in block.select("a > .__cf_email__[data-cfemail]"):
            encoded = bytes.fromhex(element["data-cfemail"])
            address = bytes(char ^ encoded[0] for char in encoded[1:]).decode("utf-8")
            element.parent["href"] = f"mailto:{address}"
            element.replace_with(NavigableString(address))
    return blocks


def pages():
    manifest = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))
    yield from ("index.html", "contents.html", "book.html", "author.html", "history.html")
    for part in manifest:
        yield part["path"]
        yield from (chapter["path"] for chapter in part["chapters"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", help="Original relative HTML path(s)")
    parser.add_argument("--check", action="store_true", help="Validate translated files instead of extracting")
    args = parser.parse_args()
    for path in args.paths or pages():
        if args.check:
            translation = json.loads((ZH / (path + ".json")).read_text(encoding="utf-8-sig"))
            render_page(path, translation)
            print(f"{path}: {len(translation)} translated units validated")
        else:
            _, _, units = parse_page(path)
            target = UNITS / (path + ".json")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps([unit.text for unit in units], ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8")
            print(f"{path}: {len(units)} units")


if __name__ == "__main__":
    main()
