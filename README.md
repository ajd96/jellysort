# jellysort

**Organise movie files into Jellyfin's `Name (Year) [tmdbid-…]` folder format, automatically.**

> jellysort is an independent community tool. It is not affiliated with or
> endorsed by the Jellyfin project or The Movie Database (TMDB).
>
> AI was used in developing this program. Installing and using it is at your
> own risk. See the [Disclaimer](#disclaimer).

jellysort is a command-line tool that organises movie files into the folder structure
[Jellyfin](https://jellyfin.org/) expects, so every movie is matched to the
correct metadata on [The Movie Database (TMDB)](https://www.themoviedb.org/).

Point it at a movie file or folder and it will:

1. Find the media file.
2. Work out the movie's name and year from the file name or folder name.
3. Look up the movie's **TMDB ID** on [Wikidata](https://www.wikidata.org/). This is free and needs no API key.
4. Create a folder in Jellyfin's naming format.
5. Copy the media file into it, renamed to match. Your original file is never changed.

```
Before:  /downloads/Inception.2010.1080p.BluRay.x264-GRP/Inception.2010.1080p.BluRay.x264-GRP.mkv

After:   /media/Movies/Inception (2010) [tmdbid-27205]/Inception (2010) [tmdbid-27205].mkv
```

It can handle one movie at a time or a whole downloads folder in one run.

---

## Contents

- [Why this format?](#why-this-format)
- [Requirements](#requirements)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Usage](#usage)
  - [Processing one movie](#processing-one-movie)
  - [Processing several movies](#processing-several-movies)
  - [Scanning a whole folder](#scanning-a-whole-folder)
  - [Interactive mode](#interactive-mode)
  - [Unattended mode](#unattended-mode)
- [Command-line options](#command-line-options)
- [How it works](#how-it-works)
  - [Finding the media file](#finding-the-media-file)
  - [Detecting the name and year](#detecting-the-name-and-year)
  - [Looking up the TMDB ID](#looking-up-the-tmdb-id)
  - [Choosing a match](#choosing-a-match)
  - [When no match is found](#when-no-match-is-found)
  - [Folder and file naming](#folder-and-file-naming)
- [Optional: TMDB API key](#optional-tmdb-api-key)
- [Safety](#safety)
- [Troubleshooting](#troubleshooting)
- [Limitations](#limitations)
- [Disclaimer](#disclaimer)
- [License](#license)

---

## Why this format?

Jellyfin identifies movies from their folder and file names. Naming a folder

```
Movie Name (Year) [tmdbid-12345]
```

tells Jellyfin exactly which TMDB entry the movie belongs to, so it never
mixes up movies with the same name. For example, *Dune (1984)* and
*Dune (2021)* get the right posters, cast and descriptions.

See Jellyfin's [movie naming guide](https://jellyfin.org/docs/general/server/media/movies/)
for details.

---

## Requirements

- **Python 3.10 or newer**
- **[pipx](https://pipx.pypa.io/)**, to install the `jellysort` command (see below)
- An internet connection, for the Wikidata lookup
- No other packages: jellysort uses only the Python standard library

Check your Python version with `python3 --version` (Linux / macOS) or
`py --version` (Windows).

---

## Installation

jellysort is installed with **pipx**, the standard tool for installing Python
command-line programs. pipx gives jellysort its own private environment, so it
never conflicts with other Python software, and it adds a `jellysort` command
you can run from any folder.

### 1. Install Python

| OS | How |
|---|---|
| **Windows** | Install from [python.org](https://www.python.org/downloads/windows/). Tick **"Add python.exe to PATH"** in the installer. |
| **macOS** | `brew install python` (needs [Homebrew](https://brew.sh/)), or install from [python.org](https://www.python.org/downloads/macos/). |
| **Linux** | Usually already installed. Otherwise use your package manager, e.g. `sudo apt install python3` or `sudo pacman -S python`. |

### 2. Install pipx (once per computer)

| OS | Commands |
|---|---|
| **Windows** | `py -m pip install --user pipx`<br>`py -m pipx ensurepath` |
| **macOS** | `brew install pipx`<br>`pipx ensurepath` |
| **Debian / Ubuntu / Mint** | `sudo apt install pipx`<br>`pipx ensurepath` |
| **Fedora** | `sudo dnf install pipx`<br>`pipx ensurepath` |
| **Arch / Manjaro / CachyOS** | `sudo pacman -S python-pipx`<br>`pipx ensurepath` |

**Then close your terminal and open a new one**, so the new command folder is
picked up.

> **Windows:** if `pipx` isn't recognised after reopening the terminal, use
> `py -m pipx` in place of `pipx` in the commands below.

### 3. Install jellysort

These commands are the same on every OS.

**Straight from the repository** (needs [git](https://git-scm.com/downloads)):

```bash
pipx install git+https://github.com/ajd96/jellysort.git
```

**Or from a downloaded copy.** Download and unzip the repository, then point
pipx at the folder:

```bash
pipx install ./jellysort
```

### 4. Check it works

```bash
jellysort --help
```

### Updating

```bash
pipx reinstall jellysort
```

This fetches the latest version from wherever you originally installed it.
If you installed from a downloaded copy, download the new version first and
run `pipx install --force ./jellysort` instead.

### Uninstalling

```bash
pipx uninstall jellysort
```

Your organised movies are not affected. If you created the optional API key
file, you can delete `~/.config/jellysort/` too.

### Running without installing

You can also run the script directly with Python, without pipx:

```bash
python3 jellysort.py --help          # Linux / macOS
py jellysort.py --help               # Windows
```

Every `jellysort ...` example in this README then becomes
`python3 jellysort.py ...` (or `py jellysort.py ...` on Windows).

### Windows paths

On Windows, use Windows-style paths, wrapped in quotes if they contain spaces:

```powershell
jellysort --scan "D:\Downloads" -o "E:\Media\Movies"
```

---

## Quick start

Organise every movie in your downloads folder into your Jellyfin library:

```bash
jellysort --scan ~/Downloads -o /media/Movies
```

The program shows what it found, asks you to confirm any movie it isn't sure
about, shows the full plan, then copies everything once you confirm.

---

## Usage

```
jellysort [SOURCES ...] [--scan DIR] [-o DIR] [--yes] [--skip-unsure] [--keep-filename]
```

### Processing one movie

Give it a folder that contains a movie, or the movie file itself:

```bash
jellysort "/downloads/Inception.2010.1080p.BluRay"
jellysort "/downloads/Parasite.2019.1080p.WEB-DL.mkv"
```

By default the new folder is created **inside the folder you gave it** (or,
for a file, next to the file). Use `-o` to put it in your Jellyfin library
instead:

```bash
jellysort "/downloads/Inception.2010.1080p.BluRay" -o /media/Movies
```

### Processing several movies

List as many folders and files as you like. Each one is treated as one movie:

```bash
jellysort \
    "/downloads/Inception.2010.1080p.BluRay" \
    "/downloads/The.Matrix.1999.720p" \
    "/downloads/Parasite.2019.1080p.WEB-DL.mkv" \
    -o /media/Movies
```

### Scanning a whole folder

`--scan` treats **every subfolder and every loose movie file** inside a
folder as a separate movie:

```bash
jellysort --scan /downloads -o /media/Movies
```

Given this downloads folder:

```
/downloads/
├── Inception.2010.1080p.BluRay/        → one movie
│   ├── Inception.2010.1080p.BluRay.mkv
│   └── sample.mkv                      (ignored)
├── The.Matrix.1999.720p/               → one movie
│   └── movie.mp4
├── Parasite.2019.1080p.WEB-DL.mkv      → one movie
└── Old Movie (2000) [tmdbid-123]/      (ignored: already organised)
```

the result is:

```
/media/Movies/
├── Inception (2010) [tmdbid-27205]/
│   └── Inception (2010) [tmdbid-27205].mkv
├── Parasite (2019) [tmdbid-496243]/
│   └── Parasite (2019) [tmdbid-496243].mkv
└── The Matrix (1999) [tmdbid-603]/
    └── The Matrix (1999) [tmdbid-603].mp4
```

You can use `--scan` more than once and combine it with individual paths:

```bash
jellysort --scan /downloads --scan /mnt/usb/films "/other/Dune.2021.mkv" -o /media/Movies
```

### Interactive mode

Run it with no paths and it asks for them. Enter one per line and leave a
blank line to finish. Start a line with `scan ` to scan a folder:

```
$ jellysort -o /media/Movies
Enter movie directories or files, one per line. Blank line to finish.
(Tip: start a line with 'scan ' to process every movie inside a folder.)
> /downloads/Inception.2010.1080p.BluRay
> scan /mnt/usb/films
>
```

You can drag and drop folders into most terminals to paste their paths.
Surrounding quotes are removed automatically.

### Unattended mode

To run without any questions, for example from a scheduled job, use
`--skip-unsure`:

```bash
jellysort --scan /downloads -o /media/Movies --skip-unsure
```

Only movies with an **exact** name and year match are processed. Everything
else is skipped and listed in the summary at the end, so you can run the
program again without `--skip-unsure` to sort those out by hand.

---

## Command-line options

| Option | Description |
|---|---|
| `SOURCES ...` | One or more movie folders and/or media files. Each is treated as one movie. |
| `-s DIR`, `--scan DIR` | Treat every subfolder and loose media file inside `DIR` as a separate movie. Can be given more than once. |
| `-o DIR`, `--output DIR` | Where to create the new movie folders, usually your Jellyfin Movies library. Created if it doesn't exist. Default: inside each movie's own folder. |
| `-y`, `--yes` | Don't ask for confirmation when a match is exact, and skip the final "Copy?" prompt. It still asks when it's unsure which movie it is. |
| `--skip-unsure` | Never ask anything: process exact matches only and skip the rest. Implies `--yes`. |
| `--keep-filename` | Keep the original file name instead of renaming it to match the folder. |
| `-h`, `--help` | Show help and examples. |

---

## How it works

A run has three phases:

1. **Identify:** each movie is looked up, and any questions are asked now.
2. **Confirm:** the full plan is shown, and you confirm once.
3. **Copy:** all files are copied without stopping, followed by a summary.

Because all the questions come first, you can walk away during the copy step,
even with large files.

### Finding the media file

These extensions are recognised as movies:

```
.mkv .mp4 .avi .mov .m4v .wmv .ts .m2ts .mpg .mpeg .webm .flv .iso
```

Inside a movie folder, subfolders are searched too, and:

- files with `sample` in the name are ignored
- if there are several movie files, they're listed largest first and you pick
  one. The largest is chosen automatically with `--yes` or `--skip-unsure`.

### Detecting the name and year

Release names are cleaned up automatically. The title is everything before
the year. Quality, source, codec and release-group tags such as `1080p`,
`BluRay`, `x264` and `YTS` are removed.

| File or folder name | Detected title | Year |
|---|---|---|
| `Inception.2010.1080p.BluRay.x264-GRP` | Inception | 2010 |
| `the_dark_knight_2008_720p` | the dark knight | 2008 |
| `2001 A Space Odyssey (1968) [1080p]` | 2001 A Space Odyssey | 1968 |
| `Blade.Runner.2049.2017.2160p.UHD` | Blade Runner 2049 | 2017 |
| `1917.2019.1080p.WEB-DL` | 1917 | 2019 |
| `Dune Part Two (2024) [WEBRip] [YTS.MX]` | Dune Part Two | 2024 |

Numbers in titles (*2001*, *1917*, *Blade Runner 2049*) are handled
correctly: the release year is the **last** year-like number before the
quality tags.

The **file name** is checked first. If it has no year (for example
`movie.mp4`), the **folder name** is used instead.

### Looking up the TMDB ID

The program searches [Wikidata](https://www.wikidata.org/), Wikipedia's free
public database. Most films there store their TMDB ID (property
[P4947](https://www.wikidata.org/wiki/Property:P4947)). Two kinds of search
are combined so that both specific and very common titles are found, and only
results that have a TMDB ID are kept.

Films often have several release dates (festival premieres, a release in each
country). If the year from your file name is one of them, that year is used.
Otherwise the earliest year is used.

### Choosing a match

Results are ranked with exact title and year matches first, then exact
years, then close years (±1), then similar titles.

- **Exact match with `--yes`:** accepted automatically.
- **Otherwise:** you see up to 8 matches with a short description. The best
  one is already chosen, so you just press **Enter**:

```
Looking up: Star Wars (1977)

Matches:
  [1] Star Wars: Episode IV – A New Hope (1977)  tmdbid-11
      1977 film directed by George Lucas
  [2] The Star Wars Holiday Special (1978)  tmdbid-74849
      1978 American television special
  ...
  [0] None of these
Choose a match [1]:
```

The **title and year from Wikidata** are used for the folder name, so it
reflects the official title rather than the release name.

### When no match is found

If nothing is found, or you choose `0`, you get three options:

```
  [1] Paste the TMDB link for this movie (search it on themoviedb.org)
  [2] Search again with a different name/year
  [3] Skip this movie
```

For option **1**, the program prints a TMDB search link for the movie. Open
it, click the right film and copy the address from your browser. The ID is
read from the link automatically:

```
https://www.themoviedb.org/movie/27205-inception   →   27205
```

You can also type the number on its own.

### Folder and file naming

The folder and file are named:

```
<Title> (<Year>) [tmdbid-<ID>]/<Title> (<Year>) [tmdbid-<ID>].<ext>
```

Characters that aren't allowed in file names on Windows or network shares are
removed. A colon becomes a dash:

```
Star Wars: Episode IV – A New Hope   →   Star Wars - Episode IV – A New Hope
```

---

## Optional: TMDB API key

**You don't need this.** Wikidata covers the vast majority of films. If you
already have a free [TMDB API key](https://www.themoviedb.org/settings/api),
the program also searches TMDB directly whenever Wikidata finds nothing.

Either the **API Key** (v3) or the **API Read Access Token** (v4) works.
Provide it in one of these ways:

**Environment variable:**

```bash
export TMDB_API_KEY="your-key-here"
```

**Config file:** `~/.config/jellysort/config.json`

```json
{
  "tmdb_api_key": "your-key-here"
}
```

> Don't commit your API key to the repository.

---

## Safety

- **Originals are never changed.** Files are only ever **copied**.
- **Nothing is overwritten.** If the destination file already exists, that
  movie is skipped.
- **Nothing is copied until you confirm the plan,** unless you use `--yes`
  or `--skip-unsure`.
- **Already organised folders are ignored.** Folders whose name contains
  `[tmdbid-` are skipped when scanning.
- **One failure doesn't stop the batch.** Errors are reported in the final
  summary:

```
Copied: 3   Skipped: 2   Failed: 0
  skipped: /downloads/Empty.Folder
  skipped: /downloads/Star.Wars.1977.1080p
```

- **It goes easy on Wikidata.** There's a short pause between lookups, and
  the program waits and retries automatically if Wikidata says it's busy.

> **Disk space:** because files are copied, you need enough free space for a
> second copy of each movie. Once you've checked everything in Jellyfin, you
> can delete the originals yourself.

---

## Troubleshooting

**`jellysort: command not found`** (or "not recognized" on Windows)
The folder pipx installs commands into isn't on your `PATH` yet. Run
`pipx ensurepath` (Windows: `py -m pipx ensurepath`), then **close and reopen
your terminal**. You can always run `pipx run --spec ./jellysort jellysort` or
`python3 jellysort.py` from the project folder instead.

**`Server busy (HTTP 429), retrying in Ns...`**
Wikidata is rate-limiting requests. The program waits and retries
automatically. This is more likely with very large batches. Let it carry on.

**The wrong movie is ranked first, or the right one isn't listed.**
Choose `0`, then `2` to search again with a corrected name or year, or `1` to
paste the TMDB link.

**`No media files found - skipped.`**
The folder has no files with a [recognised extension](#finding-the-media-file),
or only files with `sample` in their name.

**`No exact match - skipped`** (with `--skip-unsure`)
Run the program again on that folder without `--skip-unsure` and pick the
match yourself.

**`Wikidata lookup failed: ...`**
Check your internet connection. If Wikidata is down, you can still paste the
TMDB link by hand.

**The title in the folder name is longer than expected.**
The official title from Wikidata is used, e.g.
`Star Wars - Episode IV – A New Hope (1977) [tmdbid-11]`. Jellyfin matches on
the `tmdbid`, so it still gets the right metadata.

---

## Limitations

- **Movies only.** TV shows use a different structure in Jellyfin and aren't
  supported.
- **Only the movie file is copied.** Subtitles (`.srt`, `.ass`), `.nfo`
  files and artwork stay behind.
- **Wikidata coverage.** Very new, obscure or regional films may not have a
  TMDB ID on Wikidata yet. Use the paste-the-link option, or set an
  [optional TMDB API key](#optional-tmdb-api-key).
- **Multi-part movies** (`CD1`/`CD2`) are treated as separate files. Only one
  file per movie folder is copied.
- **Adult titles aren't filtered** from Wikidata search results. For very
  common titles they may appear further down the match list.

---

## Disclaimer

**AI-assisted development.** AI tools were used as part of developing this
program, including writing and testing the code and writing this
documentation. The code has been reviewed and tested, but it may still
contain mistakes or behave in ways that weren't anticipated.

**Use at your own risk.** This software is provided "as is", without warranty
of any kind, express or implied. By installing or using jellysort, you accept
full responsibility for any outcome, including but not limited to lost,
damaged or misplaced files, incorrect movie matches, and disk space used by
copied files. The authors and contributors are not liable for any damage or
loss arising from installing or using this program.

**Before you use it:**

- **Back up** any media you can't easily replace.
- **Try it first** on a few movies or a test folder.
- **Check the plan** the program shows before confirming, particularly when
  using `--yes` or `--skip-unsure`.
- **Check your library** in Jellyfin before deleting any original files.

**Third-party services.** Movie information comes from
[Wikidata](https://www.wikidata.org/) and, optionally,
[TMDB](https://www.themoviedb.org/). Their data may be incomplete or wrong, and
their availability and terms of use are outside this project's control. If
you use a TMDB API key, you are responsible for following
[TMDB's terms of use](https://www.themoviedb.org/api-terms-of-use).

---

## License

jellysort is released under the [MIT License](LICENSE).

Copyright (c) 2026 Ashleigh Day
