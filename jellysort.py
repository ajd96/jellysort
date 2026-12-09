#!/usr/bin/env python3
"""
jellysort - organise movie files for Jellyfin.

Give it the directory that contains a movie file. It will:
  1. Find the media file.
  2. Work out the movie name and year from the file name (or the directory name).
  3. Look up the movie's TMDB ID on Wikidata (free, no API key needed).
  4. Create a folder named:  Name of Movie (Year) [tmdbid-12345]
  5. Copy the media file into it, renamed to match.

If Wikidata has no match, you can paste the movie's TMDB link
(e.g. https://www.themoviedb.org/movie/27205-inception) and the ID is read from it.

Optional: if you have a TMDB API key, set the TMDB_API_KEY environment variable
(or put {"tmdb_api_key": "..."} in ~/.config/jellysort/config.json)
and TMDB is searched as well when Wikidata finds nothing.

Usage:
    # One movie (a directory or a file)
    python3 jellysort.py "/downloads/Inception.2010.1080p"

    # Several movies at once
    python3 jellysort.py "/downloads/MovieA" "/downloads/MovieB" "/downloads/film.2019.mkv"

    # Every movie inside a folder (each subfolder / loose file = one movie)
    python3 jellysort.py --scan "/downloads" -o "/media/Movies"

    # Unattended: only process exact matches, skip anything unsure
    python3 jellysort.py --scan "/downloads" -o "/media/Movies" --skip-unsure
"""

import argparse
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

VIDEO_EXTENSIONS = {
    ".mkv", ".mp4", ".avi", ".mov", ".m4v", ".wmv", ".ts", ".m2ts",
    ".mpg", ".mpeg", ".webm", ".flv", ".iso",
}

USER_AGENT = "jellysort/1.0 (Python urllib; personal media organizer)"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
WIKIDATA_TMDB_PROP = "P4947"      # "TMDB movie ID"
WIKIDATA_DATE_PROP = "P577"       # "publication date"
TMDB_SEARCH_URL = "https://api.themoviedb.org/3/search/movie"
CONFIG_FILE = Path.home() / ".config" / "jellysort" / "config.json"

# Characters not allowed in folder names on Windows / network shares
INVALID_CHARS = r'[<>:"/\\|?*]'

# Words that mark the end of the title in a release name
JUNK_TOKENS = {
    "2160p", "1080p", "1080i", "720p", "576p", "480p", "4k", "uhd", "hd", "fhd",
    "bluray", "blu-ray", "bdrip", "brrip", "bdremux", "remux", "web", "webrip",
    "web-dl", "webdl", "hdrip", "dvdrip", "dvdscr", "dvd", "hdtv", "hdcam", "cam",
    "x264", "x265", "h264", "h265", "h.264", "h.265", "hevc", "avc", "xvid", "divx",
    "10bit", "8bit", "hdr", "hdr10", "dv", "dolby", "vision", "sdr",
    "aac", "ac3", "dts", "ddp", "dd5", "atmos", "truehd", "flac", "mp3", "5.1", "7.1",
    "extended", "unrated", "remastered", "proper", "repack", "limited", "imax",
    "directors", "director's", "theatrical", "multi", "dual", "subbed", "dubbed",
    "yify", "yts", "rarbg",
}

YEAR_RE = re.compile(r"^(19\d{2}|20\d{2})$")


# --------------------------------------------------------------------------- #
# Name parsing
# --------------------------------------------------------------------------- #

def tokenize(name: str) -> list[str]:
    """Split a release name like 'The.Matrix.1999.1080p' into tokens."""
    name = re.sub(r"[\[\](){}]", " ", name)          # brackets -> spaces
    name = re.sub(r"[._]+", " ", name)               # dots/underscores -> spaces
    name = re.sub(r"\s-\s|\s-$|^-\s", " ", name)     # stray dashes
    return [t for t in name.split() if t]


def parse_title_year(name: str) -> tuple[str, str | None]:
    """
    Extract (title, year) from a file or directory name.

    Examples:
        'Inception.2010.1080p.BluRay.x264-GRP'  -> ('Inception', '2010')
        '2001 A Space Odyssey (1968) [1080p]'   -> ('2001 A Space Odyssey', '1968')
        'Blade Runner 2049 (2017)'              -> ('Blade Runner 2049', '2017')
        'The Matrix'                            -> ('The Matrix', None)
    """
    tokens = tokenize(name)
    if not tokens:
        return "", None

    # Position of the first junk token (quality/codec/etc.)
    junk_idx = len(tokens)
    for i, t in enumerate(tokens):
        if i > 0 and (t.lower() in JUNK_TOKENS or t.lower().split("-")[0] in JUNK_TOKENS):
            junk_idx = i
            break

    # The release year is the last year-looking token before the junk, not at position 0
    year_idx = None
    for i in range(junk_idx - 1, 0, -1):
        if YEAR_RE.match(tokens[i]):
            year_idx = i
            break

    if year_idx is not None:
        title_tokens, year = tokens[:year_idx], tokens[year_idx]
    else:
        title_tokens, year = tokens[:junk_idx], None

    return " ".join(title_tokens).strip(" -"), year


def detect_title_year(media_file: Path, source_dir: Path) -> tuple[str, str | None]:
    """Try the file name first, then the directory name."""
    file_title, file_year = parse_title_year(media_file.stem)
    dir_title, dir_year = parse_title_year(source_dir.name)
    if file_year:
        return file_title, file_year
    if dir_year:
        return dir_title, dir_year
    return file_title or dir_title, None


# --------------------------------------------------------------------------- #
# Lookups. Each returns a list of candidates:
#   {"title": str, "year": str, "tmdb_id": str, "description": str}
# --------------------------------------------------------------------------- #

def http_get_json(url: str, headers: dict | None = None, retries: int = 4) -> dict:
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})}
    )
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            # Rate limited or temporary server error: wait and try again
            if e.code in (429, 502, 503, 504) and attempt < retries:
                retry_after = e.headers.get("Retry-After", "")
                wait = int(retry_after) if retry_after.isdigit() else 2 ** (attempt + 1)
                wait = min(wait, 60)
                print(f"  Server busy (HTTP {e.code}), retrying in {wait}s...")
                time.sleep(wait)
                continue
            raise


def wikidata_search(title: str, year: str | None) -> list[dict]:
    """Find films on Wikidata that have a TMDB movie ID, matching the title."""
    # Step 1a: full-text search restricted to items that have a TMDB movie ID
    params = {
        "action": "query", "list": "search", "format": "json", "srlimit": "15",
        "srsearch": f"{title} haswbstatement:{WIKIDATA_TMDB_PROP}",
    }
    data = http_get_json(f"{WIKIDATA_API}?{urllib.parse.urlencode(params)}")
    qids = [hit["title"] for hit in data.get("query", {}).get("search", [])]

    # Step 1b: title/alias search (better for very common titles like "Star Wars")
    params = {
        "action": "wbsearchentities", "format": "json", "language": "en",
        "type": "item", "limit": "30", "search": title,
    }
    data = http_get_json(f"{WIKIDATA_API}?{urllib.parse.urlencode(params)}")
    for hit in data.get("search", []):
        if hit["id"] not in qids:
            qids.append(hit["id"])
    if not qids:
        return []
    qids = qids[:50]  # API limit per request

    # Step 2: fetch label, description, TMDB ID and release date for each match
    params = {
        "action": "wbgetentities", "format": "json", "ids": "|".join(qids),
        "props": "labels|descriptions|claims", "languages": "en|mul",
        "languagefallback": "1",
    }
    entities = http_get_json(f"{WIKIDATA_API}?{urllib.parse.urlencode(params)}").get("entities", {})

    candidates = []
    for qid in qids:  # keep search-relevance order
        ent = entities.get(qid, {})
        claims = ent.get("claims", {})
        tmdb_ids = [_claim_value(c) for c in claims.get(WIKIDATA_TMDB_PROP, [])]
        tmdb_ids = [t for t in tmdb_ids if t]
        if not tmdb_ids:
            continue
        years = sorted({
            v["time"][1:5] for c in claims.get(WIKIDATA_DATE_PROP, [])
            if isinstance(v := _claim_value(c), dict) and "time" in v
        })
        # Films often have several release dates (festivals, each country).
        # Use the year from the file name if it's one of them, else the earliest.
        if year and year in years:
            shown_year = year
        else:
            shown_year = years[0] if years else "????"
        candidates.append({
            "title": (ent.get("labels", {}).get("en")
                      or ent.get("labels", {}).get("mul")
                      or {"value": qid})["value"],
            "year": shown_year,
            "all_years": years,
            "tmdb_id": tmdb_ids[0],
            "description": ent.get("descriptions", {}).get("en", {}).get("value", ""),
        })
    return rank_candidates(candidates, title, year)


def _claim_value(claim: dict):
    return claim.get("mainsnak", {}).get("datavalue", {}).get("value")


def load_tmdb_api_key() -> str | None:
    key = os.environ.get("TMDB_API_KEY")
    if key:
        return key.strip()
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text()).get("tmdb_api_key")
        except (json.JSONDecodeError, OSError):
            pass
    return None


def tmdb_search(title: str, year: str | None, api_key: str) -> list[dict]:
    """Optional: search TMDB directly (only used if you've set an API key)."""
    params = {"query": title, "include_adult": "false"}
    headers = {}
    if len(api_key) > 40:   # v4 "Read Access Token"
        headers["Authorization"] = f"Bearer {api_key}"
    else:                   # v3 "API Key"
        params["api_key"] = api_key
    if year:
        params["year"] = year
    results = http_get_json(f"{TMDB_SEARCH_URL}?{urllib.parse.urlencode(params)}", headers)
    results = results.get("results", [])
    if not results and year:
        return tmdb_search(title, None, api_key)
    return [{
        "title": m.get("title", ""),
        "year": (m.get("release_date") or "")[:4] or "????",
        "all_years": [(m.get("release_date") or "")[:4]],
        "tmdb_id": str(m["id"]),
        "description": (m.get("overview") or "").replace("\n", " "),
    } for m in results]


def normalize(s: str) -> str:
    s = s.lower().replace("&", "and")
    return re.sub(r"[^a-z0-9]", "", s)


def is_exact(c: dict, title: str, year: str | None) -> bool:
    return normalize(c["title"]) == normalize(title) and (year is None or year in c["all_years"])


def rank_candidates(cands: list[dict], title: str, year: str | None) -> list[dict]:
    """Put exact title+year matches first, then year matches, then the rest."""
    def score(c):
        title_match = normalize(c["title"]) == normalize(title)
        title_starts = normalize(c["title"]).startswith(normalize(title))
        exact_year = year is not None and year in c["all_years"]
        near_year = year is not None and any(
            y.isdigit() and abs(int(y) - int(year)) <= 1 for y in c["all_years"]
        )
        return (not (title_match and exact_year), not exact_year, not near_year,
                not title_match, not title_starts)
    return sorted(cands, key=score)


def parse_tmdb_input(text: str) -> str | None:
    """Accept a TMDB URL (themoviedb.org/movie/27205-inception) or a bare ID."""
    m = re.search(r"themoviedb\.org/(?:[a-z-]+/)?movie/(\d+)", text)
    if m:
        return m.group(1)
    text = text.strip()
    return text if text.isdigit() else None


# --------------------------------------------------------------------------- #
# Interaction
# --------------------------------------------------------------------------- #

def ask(prompt: str, validator=None, error="Invalid input, try again.", default=None) -> str:
    while True:
        value = input(prompt).strip()
        if not value and default is not None:
            value = default
        if value and (validator is None or validator(value)):
            return value
        print(f"  {error}")


def pick_candidate(cands: list[dict], title: str, year: str | None, auto_yes: bool) -> dict | None:
    if not cands:
        return None
    if auto_yes and is_exact(cands[0], title, year):
        return cands[0]

    shown = cands[:8]
    print("\nMatches:")
    for i, c in enumerate(shown, 1):
        desc = c["description"]
        if len(desc) > 70:
            desc = desc[:67] + "..."
        print(f"  [{i}] {c['title']} ({c['year']})  tmdbid-{c['tmdb_id']}")
        if desc:
            print(f"      {desc}")
    print("  [0] None of these")
    choice = ask(
        "Choose a match [1]: ",
        lambda v: v.isdigit() and 0 <= int(v) <= len(shown),
        f"Enter a number between 0 and {len(shown)}.",
        default="1",
    )
    return None if choice == "0" else shown[int(choice) - 1]


def search_all(title: str, year: str | None) -> list[dict]:
    """Wikidata first; TMDB API only if a key is configured and Wikidata found nothing."""
    try:
        cands = wikidata_search(title, year)
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError) as e:
        print(f"  Wikidata lookup failed: {e}")
        cands = []
    if cands:
        return cands

    api_key = load_tmdb_api_key()
    if api_key:
        print("  Not found on Wikidata, trying TMDB...")
        try:
            return rank_candidates(tmdb_search(title, year, api_key), title, year)
        except urllib.error.HTTPError as e:
            print(f"  TMDB lookup failed: HTTP {e.code}" + (" (check your API key)" if e.code == 401 else ""))
        except (urllib.error.URLError, json.JSONDecodeError, TimeoutError) as e:
            print(f"  TMDB lookup failed: {e}")
    return []


def identify_movie(guess_title: str, guess_year: str | None,
                   auto_yes: bool) -> tuple[str, str, str] | None:
    title, year = guess_title, guess_year
    while True:
        print(f"\nLooking up: {title}" + (f" ({year})" if year else ""))
        chosen = pick_candidate(search_all(title, year), title, year, auto_yes)
        if chosen:
            final_year = chosen["year"] if chosen["year"] != "????" else (year or "")
            if not YEAR_RE.match(final_year):
                final_year = ask("Year not known. Enter year: ", lambda v: YEAR_RE.match(v),
                                 "Year must be 4 digits.")
            return chosen["title"], final_year, chosen["tmdb_id"]

        print("\nNo match found or selected.")
        print("  [1] Paste the TMDB link for this movie (search it on themoviedb.org)")
        print("  [2] Search again with a different name/year")
        print("  [3] Skip this movie")
        menu = ask("Choose [1]: ", lambda v: v in ("1", "2", "3"), default="1")
        if menu == "3":
            return None
        if menu == "2":
            title = ask(f"Movie name [{title}]: ", default=title)
            year = input(f"Year (blank for any) [{year or ''}]: ").strip() or year
            continue

        query = urllib.parse.quote(f"{title} {year or ''}".strip())
        print(f"  Search here: https://www.themoviedb.org/search/movie?query={query}")
        tmdb_id = parse_tmdb_input(ask(
            "TMDB link or ID: ", parse_tmdb_input,
            "Paste a link like https://www.themoviedb.org/movie/27205-inception or a number.",
        ))
        name = ask(f"Movie name [{title}]: ", default=title)
        yr = ask(f"Year [{year or ''}]: ", lambda v: YEAR_RE.match(v),
                 "Year must be 4 digits.", default=year)
        return name, yr, tmdb_id


# --------------------------------------------------------------------------- #
# Files
# --------------------------------------------------------------------------- #

def sanitize(name: str) -> str:
    """Remove characters that are invalid in file/folder names."""
    name = name.replace(":", " -")  # "Star Wars: A New Hope" -> "Star Wars - A New Hope"
    name = re.sub(INVALID_CHARS, "", name)
    name = re.sub(r"\s+", " ", name)
    return name.strip().rstrip(".")


def build_folder_name(title: str, year: str, tmdb_id: str) -> str:
    return f"{sanitize(title)} ({year}) [tmdbid-{tmdb_id}]"


def find_media_files(directory: Path) -> list[Path]:
    files = [
        p for p in directory.rglob("*")
        if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS
        and "sample" not in p.stem.lower()
        and "[tmdbid-" not in str(p.relative_to(directory))   # skip already-organised copies
    ]
    # Largest first: the main feature is almost always the biggest file
    return sorted(files, key=lambda p: p.stat().st_size, reverse=True)


def choose_file(files: list[Path], auto_yes: bool) -> Path:
    if len(files) == 1 or auto_yes:
        return files[0]
    print("Multiple media files found (largest first):")
    for i, f in enumerate(files, 1):
        print(f"  [{i}] {f.name}  ({f.stat().st_size / 1024 ** 3:.2f} GB)")
    choice = ask(
        "Which file is the movie? [1]: ",
        lambda v: v.isdigit() and 1 <= int(v) <= len(files),
        f"Enter a number between 1 and {len(files)}.",
        default="1",
    )
    return files[int(choice) - 1]


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def clean_path(text: str) -> Path:
    return Path(text.strip().strip('"').strip("'")).expanduser().resolve()


def is_media(p: Path) -> bool:
    return p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS and "sample" not in p.stem.lower()


def collect_items(sources: list[str], scan_dirs: list[str]) -> tuple[list[Path], list[str]]:
    """
    Turn the command-line paths into a list of movie items (each a directory or a file).
      - A source directory or file   = one movie.
      - A --scan directory           = every subfolder and every loose media file in it
                                       is a separate movie.
    """
    items, problems = [], []

    for s in sources:
        p = clean_path(s)
        if p.is_dir() or is_media(p):
            items.append(p)
        else:
            problems.append(f"Not a directory or media file: {p}")

    for s in scan_dirs:
        root = clean_path(s)
        if not root.is_dir():
            problems.append(f"Not a directory: {root}")
            continue
        for child in sorted(root.iterdir(), key=lambda c: c.name.lower()):
            if child.name.startswith("."):
                continue
            if "[tmdbid-" in child.name:
                continue  # already organised
            if child.is_dir() or is_media(child):
                items.append(child)

    # Remove duplicates while keeping order
    seen, unique = set(), []
    for i in items:
        if i not in seen:
            seen.add(i)
            unique.append(i)
    return unique, problems


def plan_item(item: Path, args, index: int, total: int) -> dict | None:
    """Work out what to do with one movie. Returns a plan, or None to skip."""
    print(f"\n{'=' * 70}\n[{index}/{total}] {item}")

    if item.is_dir():
        files = find_media_files(item)
        if not files:
            print("  No media files found - skipped.")
            return None
        media = choose_file(files, args.yes or args.skip_unsure)
        naming_dir = item
        default_root = item
    else:
        media = item
        naming_dir = item.parent
        default_root = item.parent
    print(f"Media file: {media.name}")

    guess_title, guess_year = detect_title_year(media, naming_dir)
    if not guess_title:
        if args.skip_unsure:
            print("  Couldn't work out the movie name - skipped.")
            return None
        guess_title = ask("Couldn't work out the movie name. Movie name: ")
    print(f"Detected:   {guess_title}" + (f" ({guess_year})" if guess_year else " (year not found)"))

    if args.skip_unsure:
        print(f"Looking up: {guess_title}" + (f" ({guess_year})" if guess_year else ""))
        cands = search_all(guess_title, guess_year)
        if not cands or not guess_year or not is_exact(cands[0], guess_title, guess_year):
            print("  No exact match - skipped (run again without --skip-unsure to choose manually).")
            return None
        c = cands[0]
        title, year, tmdb_id = c["title"], c["year"], c["tmdb_id"]
        print(f"  Matched: {title} ({year}) tmdbid-{tmdb_id}")
    else:
        result = identify_movie(guess_title, guess_year, args.yes)
        if result is None:
            print("  Skipped.")
            return None
        title, year, tmdb_id = result

    folder_name = build_folder_name(title, year, tmdb_id)
    output_root = clean_path(args.output) if args.output else default_root
    dest_dir = output_root / folder_name
    new_name = media.name if args.keep_filename else f"{folder_name}{media.suffix}"
    return {"item": item, "media": media, "dest_dir": dest_dir, "target": dest_dir / new_name}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="jellysort: organise movie files into Jellyfin's "
                    "'Name (Year) [tmdbid-12345]' folder format. TMDB IDs are looked up "
                    "on Wikidata (no API key needed) and the media files are copied "
                    "into the new folders.",
        epilog="Examples:\n"
               "  %(prog)s /downloads/Inception.2010.1080p\n"
               "  %(prog)s /downloads/MovieA /downloads/MovieB /downloads/film.2019.mkv\n"
               "  %(prog)s --scan /downloads -o /media/Movies\n",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "sources", nargs="*",
        help="One or more movie directories and/or media files (each is one movie)",
    )
    parser.add_argument(
        "-s", "--scan", action="append", default=[], metavar="DIR",
        help="Treat every subfolder and loose media file inside DIR as a separate movie "
             "(can be used more than once)",
    )
    parser.add_argument(
        "-o", "--output",
        help="Where to create the new folders, e.g. your Jellyfin Movies library "
             "(default: inside each movie's own directory)",
    )
    parser.add_argument(
        "-y", "--yes", action="store_true",
        help="Don't ask when a match is exact; still asks when unsure",
    )
    parser.add_argument(
        "--skip-unsure", action="store_true",
        help="Never ask anything: process exact matches and skip the rest (for unattended runs)",
    )
    parser.add_argument(
        "--keep-filename", action="store_true",
        help="Keep the original file names instead of renaming them to match the folder",
    )
    args = parser.parse_args()
    if args.skip_unsure:
        args.yes = True

    sources = list(args.sources)
    if not sources and not args.scan:
        print("Enter movie directories or files, one per line. Blank line to finish.")
        print("(Tip: start a line with 'scan ' to process every movie inside a folder.)")
        while True:
            line = input("> ").strip()
            if not line:
                break
            if line.lower().startswith("scan "):
                args.scan.append(line[5:])
            else:
                sources.append(line)

    items, problems = collect_items(sources, args.scan)
    for p in problems:
        print(f"Warning: {p}")
    if not items:
        print("Nothing to process.")
        return 1
    print(f"Found {len(items)} movie(s) to process.")

    # --- Phase 1: identify every movie (all the questions happen here) ---
    plans, skipped = [], []
    for n, item in enumerate(items, 1):
        if n > 1:
            time.sleep(1)  # be polite to Wikidata between lookups
        try:
            plan = plan_item(item, args, n, len(items))
        except SystemExit:
            raise
        except Exception as e:  # one bad item shouldn't stop the batch
            print(f"  Error: {e} - skipped.")
            plan = None
        if plan is None:
            skipped.append(item)
            continue
        if any(p["target"] == plan["target"] for p in plans):
            print("  Another item in this batch already goes to the same place - skipped.")
            skipped.append(item)
            continue
        plans.append(plan)

    if not plans:
        print("\nNothing to copy.")
        return 0

    # --- Phase 2: show the plan and confirm once ---
    print(f"\n{'=' * 70}\nPlan:")
    for p in plans:
        exists = "  (already exists - will be skipped)" if p["target"].exists() else ""
        print(f"  {p['media'].name}\n    -> {p['target']}{exists}")
    if skipped:
        print(f"\n  {len(skipped)} item(s) will be skipped.")
    if not args.yes and input(f"\nCopy {len(plans)} movie(s)? [Y/n]: ").strip().lower() not in ("", "y", "yes"):
        print("Cancelled.")
        return 0

    # --- Phase 3: copy ---
    copied, failed = [], []
    for n, p in enumerate(plans, 1):
        target = p["target"]
        label = f"[{n}/{len(plans)}] {target.name}"
        if target.exists():
            print(f"{label}: already exists - skipped")
            skipped.append(p["item"])
            continue
        try:
            p["dest_dir"].mkdir(parents=True, exist_ok=True)
            print(f"{label}: copying...", end="", flush=True)
            shutil.copy2(p["media"], target)
            print(" done")
            copied.append(target)
        except OSError as e:
            print(f" FAILED ({e})")
            failed.append(p["item"])

    # --- Summary ---
    print(f"\n{'=' * 70}")
    print(f"Copied: {len(copied)}   Skipped: {len(skipped)}   Failed: {len(failed)}")
    for item in skipped:
        print(f"  skipped: {item}")
    for item in failed:
        print(f"  failed:  {item}")
    return 1 if failed else 0


def run() -> None:
    """Entry point for the installed 'jellysort' command (see pyproject.toml)."""
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):  # Ctrl+C, or Ctrl+D / Ctrl+Z at a prompt
        print("\nCancelled.")
        sys.exit(130)


if __name__ == "__main__":
    run()
