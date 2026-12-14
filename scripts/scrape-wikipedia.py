#!/usr/bin/env python3
"""Build a genre index from linked Wikipedia list and genre articles."""

import hashlib
import json
import math
import re
import sys
import time
from html.parser import HTMLParser
from urllib.parse import unquote
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://en.m.wikipedia.org/w/api.php"
USER_AGENT = "GenreIndexAtlas/1.0 (https://github.com/kajton/FINDMEAGENREPLEASE)"
ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "src" / "data" / "genres.json"
CACHE_DIR = ROOT / "scripts" / ".cache"

CLUSTERS = [
    ("JAZZ", "List of jazz genres", (-760, -280)),
    ("ELECTRONIC", "List of electronic music genres", (620, -420)),
    ("ROCK", "List of rock genres", (-80, 320)),
    ("HIP-HOP", "List of hip hop genres", (700, 420)),
    ("CLASSICAL", "List of classical music genres", (-740, 460)),
    ("FOLK", "List of folk music genres", (-240, 760)),
    ("METAL", "List of metal genres", (320, 80)),
    ("AVANT-GARDE", "List of avant-garde music genres", (180, -820)),
]

GENRE_DEFINITION = re.compile(
    r"\b(?:is|are|was|were|considered|described|classified)\b[^.!?]{0,120}"
    r"\b(?:music\s+)?(?:genre|subgenre|style)\b",
    re.I,
)
GENRE_CATEGORY = re.compile(r"(?:music genres|genres of|genres by|styles of music)", re.I)
ARTIST_CATEGORY = re.compile(
    r"musician|singer|vocalist|rapper|composer|songwriter|"
    r"music_groups|groups$|bands|band_members|record_producer|disc_jockey|"
    r"guitarist|bassist|drummer|pianist|keyboardist|musical_artist|"
    r"music_performer|music_duo|music_trio|performing_artist",
    re.I,
)
ARTIST_ROLE = re.compile(
    r"\b(musician|singer|vocalist|rapper|composer|songwriter|band|"
    r"musical group|performer|producer|disc jockey|guitarist|bassist|"
    r"drummer|pianist|keyboardist|instrumentalist|DJ)\b",
    re.I,
)
NON_ARTIST_PAGES = {"musical ensemble", "musical group", "music group", "band (music)"}
SKIP_CLASSES = {
    "ambox", "catlinks", "hatnote", "metadata", "mw-editsection",
    "mw-references-wrap", "navbox", "portal", "reference",
    "reflist", "sistersitebox",
}
SKIP_TAGS = {"script", "style", "sup"}
MAX_GENRES_PER_CLUSTER = 60
MAX_NODES_PER_CLUSTER = 35
ARTIST_LINK_LIMIT = 80
REQUEST_INTERVAL = 0.75
CLUSTER_TERMS = {
    "JAZZ": r"jazz",
    "ELECTRONIC": r"electronic|electronica|techno|house music|trance music|ambient music|"
                  r"dubstep|breakbeat|synth|drum and bass|garage music",
    "ROCK": r"rock|punk|emo|grunge|post-punk|new wave",
    "HIP-HOP": r"hip.hop|rap music",
    "CLASSICAL": r"classical|baroque|opera|orchestral|symphony|sonata|choral",
    "FOLK": r"folk|country|bluegrass|traditional|roots music",
    "METAL": r"metal",
    "AVANT-GARDE": r"avant.garde|experimental music|free improvisation",
}
TAG_RULES = [
    (r"improvis", "IMPROVISED"),
    (r"acoustic|unplugged", "ACOUSTIC"),
    (r"electronic|synth|computer music", "ELECTRONIC"),
    (r"dance|club", "DANCE"),
    (r"vocal|sing", "VOCAL"),
    (r"instrumental", "INSTRUMENTAL"),
    (r"traditional|folk", "TRADITIONAL"),
    (r"rhythm|beat|syncopat", "RHYTHMIC"),
    (r"experiment|avant.garde|innovative", "EXPERIMENTAL"),
    (r"distort|heavy|aggressive|hardcore", "DISTORTED"),
    (r"ambient|atmospher", "ATMOSPHERIC"),
    (r"jazz", "JAZZ"),
    (r"rock", "ROCK"),
    (r"metal", "METAL"),
    (r"hip.hop|rap", "HIP-HOP"),
    (r"classical|orchestral", "CLASSICAL"),
    (r"regional|country|national", "REGIONAL"),
    (r"popular|pop music", "POPULAR"),
]
LAST_REQUEST = 0.0
PAGE_CACHE = {}
PAGE_CACHE_LOADED = False


def cache_key(url):
    return hashlib.sha256(
        url.replace("https://en.m.wikipedia.org/", "https://en.wikipedia.org/").encode("utf-8")
    ).hexdigest()


class MainArticleLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.seen = set()
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = set(attributes.get("class", "").split())
        should_skip = tag in SKIP_TAGS or bool(classes & SKIP_CLASSES)
        if self.skip_depth:
            if tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
                self.skip_depth += 1
            return
        if should_skip:
            self.skip_depth = 1
            return
        if tag != "a":
            return
        title = attributes.get("title", "").replace("_", " ").strip()
        href = attributes.get("href", "")
        if not title and href.startswith("/wiki/"):
            title = unquote(href.removeprefix("/wiki/")).replace("_", " ").split("#", 1)[0]
        if not title or ":" in title or title.casefold() in self.seen:
            return
        if href.startswith("/wiki/"):
            self.seen.add(title.casefold())
            self.links.append(title)

    def handle_endtag(self, tag):
        if self.skip_depth:
            self.skip_depth -= 1


class LeadArtistLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip_depth = 0
        self.in_paragraph = False
        self.paragraph_text = []
        self.paragraph_links = []
        self.link_title = ""
        self.paragraphs = []
        self.notable_links = []
        self.seen = set()

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = set(attributes.get("class", "").split())
        should_skip = tag in SKIP_TAGS or bool(classes & SKIP_CLASSES)
        void_tags = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
        if self.skip_depth:
            if tag not in void_tags:
                self.skip_depth += 1
            return
        if should_skip:
            if tag not in void_tags:
                self.skip_depth = 1
            return
        if tag == "p":
            self.in_paragraph = True
            self.paragraph_text = []
            self.paragraph_links = []
        if tag == "a":
            title = attributes.get("title", "").replace("_", " ").strip()
            href = attributes.get("href", "")
            if not title and href.startswith("./"):
                title = unquote(href.removeprefix("./")).replace("_", " ").split("#", 1)[0]
            self.link_title = title if title and ":" not in title else ""
        if tag == "span" and "data-mw" in attributes:
            try:
                data = json.loads(attributes["data-mw"])
                for part in data.get("parts", []):
                    template = part.get("template", {})
                    target = template.get("target", {}).get("wt", "").strip()
                    if "infobox music genre" not in target.lower():
                        continue
                    for key, value in template.get("params", {}).items():
                        key = key.strip().lower().replace(" ", "_")
                        if key not in {"caption", "notable_performers", "notable_artists", "performers", "musicians", "associated_acts", "artists"}:
                            continue
                        raw = value.get("wt", "")
                        if key != "caption" or ARTIST_ROLE.search(raw):
                            self.notable_links.extend(
                                match.group(1).split("|", 1)[0].split("#", 1)[0].strip()
                                for match in re.finditer(r"\[\[([^]]+)\]\]", raw)
                            )
            except (json.JSONDecodeError, AttributeError, TypeError):
                pass

    def handle_data(self, data):
        if self.in_paragraph and not self.skip_depth:
            self.paragraph_text.append(data)

    def handle_endtag(self, tag):
        if self.skip_depth:
            self.skip_depth -= 1
            return
        if tag == "a" and self.link_title:
            if self.in_paragraph:
                self.paragraph_links.append(self.link_title)
            self.link_title = ""
        if tag == "p" and self.in_paragraph:
            text = re.sub(r"\s+", " ", " ".join(self.paragraph_text)).strip()
            self.paragraphs.append((text, self.paragraph_links))
            self.in_paragraph = False

    def candidate_links(self, limit):
        role_links = [
            link for text, links in self.paragraphs
            if ARTIST_ROLE.search(text)
            for link in links
        ]
        lead_links = [
            link for _, links in self.paragraphs[:4]
            for link in links
        ]
        article_links = [
            link for _, links in self.paragraphs[:30]
            for link in links
        ]
        candidates = role_links + self.notable_links + lead_links + article_links
        for candidate in candidates:
            name = candidate.split("|", 1)[0].split("#", 1)[0].strip().replace("_", " ")
            lowered = name.casefold()
            if name and ":" not in name and lowered not in self.seen:
                self.seen.add(lowered)
                yield name
                if len(self.seen) >= limit:
                    return


def api(params):
    global LAST_REQUEST
    query = urllib.parse.urlencode({"format": "json", **params})
    url = f"{API}?{query}"
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = CACHE_DIR / (cache_key(url) + ".json")
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT},
    )
    for attempt in range(5):
        wait = LAST_REQUEST + REQUEST_INTERVAL - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                LAST_REQUEST = time.monotonic()
                result = json.load(response)
                cache_path.write_text(json.dumps(result), encoding="utf-8")
                return result
        except urllib.error.HTTPError as error:
            LAST_REQUEST = time.monotonic()
            if attempt == 4:
                raise RuntimeError(f"Wikipedia API request failed: {error}") from error
            retry_after = error.headers.get("Retry-After")
            delay = float(retry_after) if retry_after and retry_after.isdigit() else 5 * (attempt + 1)
            print(f"Wikipedia returned HTTP {error.code}; retrying in {delay:g}s", flush=True)
            time.sleep(delay)
        except (urllib.error.URLError, TimeoutError) as error:
            LAST_REQUEST = time.monotonic()
            if attempt == 4:
                raise RuntimeError(f"Wikipedia API request failed: {error}") from error
            time.sleep(1.5 * (attempt + 1))


def parse_page(title, props):
    result = api({
        "action": "parse",
        "page": title,
        "redirects": 1,
        "prop": props,
        "pllimit": "max",
        "cllimit": "max",
    })
    return result.get("parse", {})


def query_pages(titles, props):
    global PAGE_CACHE_LOADED
    if not PAGE_CACHE_LOADED:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        for cache_path in CACHE_DIR.glob("*.json"):
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            for page in cached.get("query", {}).get("pages", {}).values():
                if "extract" in page and "categories" in page and "missing" not in page:
                    PAGE_CACHE[page["title"]] = page
        PAGE_CACHE_LOADED = True
    pages = {}
    unique = list(dict.fromkeys(title for title in titles if title not in PAGE_CACHE))
    for title in titles:
        if title in PAGE_CACHE:
            pages[title] = PAGE_CACHE[title]
    for start in range(0, len(unique), 50):
        batch = unique[start:start + 50]
        result = api({
            "action": "query",
            "titles": "|".join(batch),
            "redirects": 1,
            "prop": props,
            "cllimit": "max",
            "pllimit": "max",
            "explaintext": 1,
            "exsentences": 3,
            "exintro": 1,
        })
        for page in result.get("query", {}).get("pages", {}).values():
            if "missing" not in page:
                pages[page["title"]] = page
                PAGE_CACHE[page["title"]] = page
    return pages


def list_candidates():
    candidates = {}
    for macro, list_page, _ in CLUSTERS:
        print(f"Reading {list_page}…", flush=True)
        parsed = parse_page(list_page, "text")
        link_parser = MainArticleLinks()
        link_parser.feed(parsed.get("text", {}).get("*", ""))
        links = [title for title in link_parser.links if not title.lower().startswith("list of ")]
        if not links:
            print(f"  no linked entries returned by Wikipedia", flush=True)
        print(f"  {len(links)} linked article titles", flush=True)
        for title in links:
            candidates.setdefault(title, set()).add(macro)
    return candidates


def is_genre(page):
    extract = page.get("extract", "").strip()
    lead = extract[:450]
    categories = [item.get("title", "") for item in page.get("categories", [])]
    return bool(
        GENRE_DEFINITION.search(lead)
        or any(GENRE_CATEGORY.search(category) for category in categories)
    )


def matches_cluster(genre, macro):
    evidence = " ".join(
        [genre["title"], genre["summary"], *genre["categories"]]
    ).replace("_", " ")
    return bool(re.search(CLUSTER_TERMS[macro], evidence, re.I))


def article_links(title):
    global LAST_REQUEST
    url = "https://en.m.wikipedia.org/api/rest_v1/page/html/" + urllib.parse.quote(title.replace(" ", "_"), safe="()_'")
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = CACHE_DIR / (cache_key(url) + ".html")
    if cache_path.exists():
        source = cache_path.read_text(encoding="utf-8")
    else:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        for attempt in range(5):
            wait = LAST_REQUEST + REQUEST_INTERVAL - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    LAST_REQUEST = time.monotonic()
                    source = response.read().decode("utf-8")
                    cache_path.write_text(source, encoding="utf-8")
                    break
            except urllib.error.HTTPError as error:
                LAST_REQUEST = time.monotonic()
                if attempt == 4:
                    raise RuntimeError(f"Wikipedia REST HTML request failed for {title}: {error}") from error
                retry_after = error.headers.get("Retry-After")
                delay = float(retry_after) if retry_after and retry_after.isdigit() else 5 * (attempt + 1)
                print(f"Wikipedia REST returned HTTP {error.code}; retrying in {delay:g}s", flush=True)
                time.sleep(delay)
            except (urllib.error.URLError, TimeoutError) as error:
                LAST_REQUEST = time.monotonic()
                if attempt == 4:
                    raise RuntimeError(f"Wikipedia REST HTML request failed for {title}: {error}") from error
                time.sleep(1.5 * (attempt + 1))
    parser = LeadArtistLinks()
    parser.feed(source)
    return list(parser.candidate_links(ARTIST_LINK_LIMIT))


def is_artist(page):
    title = page.get("title", "").casefold()
    if title in NON_ARTIST_PAGES:
        return False
    categories = page.get("categories", [])
    lead = page.get("extract", "")[:450]
    if re.match(r"^\s*(?:a|an)\s+(?:musical\s+)?(?:ensemble|group|band)\b", lead, re.I):
        return False
    return (
        any(ARTIST_CATEGORY.search(category.get("title", "")) for category in categories)
        and bool(ARTIST_ROLE.search(lead))
    )


def concise_summary(text):
    text = re.sub(r"\s+", " ", text).strip()
    sentences = re.split(r"(?<=[.!?])\s+", text)
    summary = " ".join(sentences[:2])
    if len(summary) > 250:
        summary = summary[:247].rsplit(" ", 1)[0] + "…"
    return summary


def derived_metrics(title, summary):
    text = f"{title} {summary}".lower()
    digest = hashlib.sha256(title.encode("utf-8")).digest()

    def metric(name, base, positive, negative):
        value = base
        if re.search(positive, text):
            value += 18
        if re.search(negative, text):
            value -= 18
        value += digest[{"TEMPO": 0, "DENSITY": 1, "RAW": 2, "WARMTH": 3}[name]] % 15 - 7
        return max(0, min(100, value))

    return {
        "TEMPO": metric("TEMPO", 52, r"fast|up.?tempo|dance|punk|speed", r"slow|ambient|downtempo|lullaby"),
        "DENSITY": metric("DENSITY", 50, r"heavy|dense|layered|orchestral|wall of sound", r"sparse|minimal|solo|unaccompanied"),
        "RAW": metric("RAW", 48, r"raw|aggressive|distorted|noisy|harsh|heavy", r"smooth|soft|polished|gentle"),
        "WARMTH": metric("WARMTH", 52, r"acoustic|warm|organic|traditional|soulful", r"synthetic|electronic|industrial|cold"),
    }


def tags_for(summary, macro, categories):
    text = summary.lower()
    tags = []
    for pattern, tag in TAG_RULES:
        if re.search(pattern, text) and tag not in tags:
            tags.append(tag)
        if len(tags) == 3:
            break
    if macro not in tags and len(tags) < 3:
        tags.append(macro)
    for category in categories:
        cleaned = re.sub(r"^(Category:)?", "", category, flags=re.I)
        cleaned = re.sub(r"_", " ", cleaned).strip()
        if (
            cleaned
            and not re.search(r"articles with|all articles|cs1|pages using|short description", cleaned, re.I)
            and re.search(r"music|jazz|rock|folk|classical|metal|hip hop|dance|genre|performers|musicians", cleaned, re.I)
        ):
            tag = re.sub(r"[^A-Za-z0-9 -]", "", cleaned).upper()
            if tag and tag not in tags:
                tags.append(tag[:24])
        if len(tags) == 3:
            break
    if len(tags) < 3:
        title_tag = re.sub(r"[^A-Za-z0-9 -]", "", summary.split(",", 1)[0]).strip().upper()
        if title_tag and title_tag not in tags:
            tags.append(title_tag[:24])
    stop_words = {"a", "an", "and", "are", "as", "by", "for", "from", "in", "is", "its", "of", "or", "the", "to", "was", "were", "with"}
    for word in re.findall(r"[A-Za-z][A-Za-z-]{3,}", summary):
        tag = word.upper()
        if word.lower() not in stop_words and tag not in tags:
            tags.append(tag)
        if len(tags) == 3:
            break
    return tags[:3]


def coordinates(macro, title, index, center):
    digest = hashlib.sha256(f"{macro}:{title}".encode("utf-8")).digest()
    angle = index * math.radians(137.508) + (digest[0] / 255) * 0.12
    radius = 70 + 57 * math.sqrt(index) + digest[1] % 19
    return {
        "x": round(center[0] + math.cos(angle) * radius, 1),
        "y": round(center[1] + math.sin(angle) * radius, 1),
    }


def main():
    candidate_macros = list_candidates()
    print(f"Validating {len(candidate_macros)} linked article titles…", flush=True)
    genres_by_title = {}
    for macro, list_page, _ in CLUSTERS:
        titles = [title for title, macros in candidate_macros.items() if macro in macros]
        print(f"Validating {macro}: {len(titles)} linked titles", flush=True)
        article_pages = query_pages(titles, "extracts|categories")
        accepted = []
        for title in titles:
            page = article_pages.get(title)
            if page and is_genre(page) and page.get("extract", "").strip():
                genre = {
                    "title": page["title"],
                    "macro": macro,
                    "summary": concise_summary(page["extract"]),
                    "categories": [c.get("title", "") for c in page.get("categories", [])],
                }
                if matches_cluster(genre, macro):
                    accepted.append(genre)
        for genre in accepted[:MAX_GENRES_PER_CLUSTER]:
            existing = genres_by_title.get(genre["title"])
            if existing is None or (macro == "METAL" and existing["macro"] == "ROCK"):
                genres_by_title[genre["title"]] = genre
        print(f"  genre articles accepted: {len(accepted)}", flush=True)

    genres = list(genres_by_title.values())
    print(f"Genre article candidates: {len(genres)}; collecting linked pages…", flush=True)
    links_by_genre = {}
    all_artist_titles = []
    for macro, _, _ in CLUSTERS:
        cluster_genres = [genre for genre in genres if genre["macro"] == macro]
        for index, genre in enumerate(cluster_genres, 1):
            links = article_links(genre["title"])
            links_by_genre[genre["title"]] = links
            all_artist_titles.extend(links)
            if index % 20 == 0:
                print(f"  {macro} article links: {index}/{len(cluster_genres)}", flush=True)
        print(f"Collected artist-link candidates for {macro}", flush=True)

    print(f"Checking {len(set(all_artist_titles))} linked pages for musician categories…", flush=True)
    artist_pages = query_pages(all_artist_titles, "extracts|categories")
    artist_titles = {
        title for title, page in artist_pages.items() if is_artist(page)
    }
    artist_by_lowercase = {title.casefold(): title for title in artist_titles}
    nodes = []
    cluster_indexes = {macro: 0 for macro, _, _ in CLUSTERS}
    included_per_cluster = {macro: 0 for macro, _, _ in CLUSTERS}
    for genre in genres:
        macro = genre["macro"]
        if included_per_cluster[macro] >= MAX_NODES_PER_CLUSTER:
            continue
        artists = []
        seen = set()
        for candidate in links_by_genre[genre["title"]]:
            canonical = artist_by_lowercase.get(candidate.casefold())
            if canonical and canonical.casefold() not in seen:
                artists.append(canonical)
                seen.add(canonical.casefold())
            if len(artists) == 5:
                break
        if len(artists) < 3:
            continue
        center = next(point for name, _, point in CLUSTERS if name == macro)
        point = coordinates(macro, genre["title"], cluster_indexes[macro], center)
        cluster_indexes[macro] += 1
        nodes.append({
            "id": re.sub(r"[^a-z0-9]+", "-", genre["title"].lower()).strip("-"),
            "name": genre["title"],
            "parent": macro,
            "x": point["x"],
            "y": point["y"],
            "summary": genre["summary"],
            "tags": tags_for(genre["summary"], macro, genre["categories"]),
            "metrics": derived_metrics(genre["title"], genre["summary"]),
            "artists": artists,
            "source": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(genre["title"].replace(" ", "_")),
            "artistSources": [
                "https://en.wikipedia.org/wiki/" + urllib.parse.quote(name.replace(" ", "_"))
                for name in artists
            ],
        })
        included_per_cluster[macro] += 1

    nodes.sort(key=lambda item: (item["parent"], item["name"].casefold()))
    dataset = {
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": "English Wikipedia API",
        "sourceLists": [
            {"macro": macro, "title": page,
             "url":              "https://en.wikipedia.org/wiki/" + urllib.parse.quote(page.replace(" ", "_"))}
            for macro, page, _ in CLUSTERS
        ],
        "metricMethod": "Deterministic 0–100 estimates from descriptor keywords in each Wikipedia extract; not measured audio analysis.",
        "clusters": [
            {"name": macro, "x": center[0], "y": center[1], "source": page}
            for macro, page, center in CLUSTERS
        ],
        "genres": nodes,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(dataset, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    counts = {macro: sum(node["parent"] == macro for node in nodes)
              for macro, _, _ in CLUSTERS}
    print(f"Wrote {len(nodes)} genres to {OUTPUT}", flush=True)
    print("Genres per cluster: " + json.dumps(counts, sort_keys=True), flush=True)
    print("Genres without at least 3 Wikipedia-linked musician pages were excluded.", flush=True)
    if not nodes:
        sys.exit("No qualifying genre articles found; refusing to write placeholder data.")


if __name__ == "__main__":
    main()
