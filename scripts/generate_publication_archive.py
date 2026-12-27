import csv
import html
import io
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


# GOOGLE SHEETS CONNECTION

CSV_URL = "https://docs.google.com/spreadsheets/d/e/2PACX-1vS9jLgcrQnqGhH9S1_K-brKmjqmuvEZYbV0Wp9YrMcfRKNIBJn2o57chOeBlUELDpK-lVAV8ZNBe0v6/pub?output=csv"

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "publication-archive.html"


# PUBLICATION CATEGORIES

TYPE_LABELS = {
    "Book": "Books",
    "Book Chapter": "Book Chapters",
    "Journal Article": "Peer-Reviewed Articles",
    "Research Report": "Research Reports and Policy Papers",
    "Academic Thesis": "Academic Theses",
}

OPED_TYPES = {
    "op-ed", "op-eds", "op ed",
    "op eds", "oped", "opeds"
}

THEME_ORDER = [
    "China-Indonesia Relations",
    "Indonesia-MENA Relations",
    "China-MENA Relations",
    "The Global Politics of Indonesia's Energy Transition and Green Industrial Policy",
    "Disability and Inclusion in Indonesia",
    "Socioeconomic and Humanitarian Affairs",
]


# GENERAL HELPERS

def norm(value):
    return str(value or "").strip().replace("–", "-").replace("—", "-").casefold()


def esc(value):
    return html.escape(str(value or ""), quote=True)


def date_key(value):
    for fmt in (
        "%d %B %Y",
        "%d %b %Y",
        "%B %Y",
        "%b %Y",
        "%Y-%m-%d",
        "%Y"
    ):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            pass

    match = re.search(r"\b\d{4}\b", value)

    return (
        datetime(int(match.group()), 1, 1)
        if match else datetime.min
    )


def safe_url(value):
    try:
        url = urlsplit(value)

        return (
            value
            if url.scheme in ("http", "https") and url.netloc
            else ""
        )

    except ValueError:
        return ""


# AUTHORSHIP CLASSIFICATION

def authorship(value):

    text = norm(value)

    if not text:
        return "Not specified"

    if text in (
        "not co-authored",
        "single-authored",
        "single authored",
        "sole author"
    ):
        return "Single-authored"

    if "co-edited" in text or re.search(r"\beds\.?\)", text):
        return "Co-edited"

    if (
        "co-authored" in text
        or "coauthored" in text
        or re.search(r"\bet\.?\s+al\b|\band\b|&|;", text)
    ):
        return "Co-authored"

    if re.sub(r"[.,]", "", text).strip() in (
        "muhammad zulfikar rakhmat",
        "rakhmat m",
        "rakhmat mz",
        "m z rakhmat"
    ):
        return "Single-authored"

    return (
        "Co-authored"
        if value.rstrip(",. ").count(",") >= 2
        else "Not specified"
    )


# READ PUBLICATION DATABASE

def parse_rows(csv_text):

    reader = csv.DictReader(io.StringIO(csv_text))

    if not reader.fieldnames:
        raise ValueError("Google Sheet has no headers")

    reader.fieldnames = [
        name.strip().lstrip("\ufeff").casefold()
        for name in reader.fieldnames
    ]

    author_column = (
        "authors"
        if "authors" in reader.fieldnames
        else "authorship"
    )

    required = {
        "date",
        "title",
        author_column,
        "publisher",
        "type",
        "theme",
        "url"
    }

    if not required.issubset(reader.fieldnames):
        raise ValueError("Unexpected Google Sheet columns")

    records = []

    for raw in reader:

        if None in raw:
            raise ValueError("Malformed CSV row")

        row = {
            key: (value or "").strip()
            for key, value in raw.items()
        }

        if not row["title"]:
            continue

        row["authors"] = row[author_column]

        row["is_oped"] = norm(row["type"]) in OPED_TYPES

        row["type"] = row["type"] or "Other Publications"

        row["primary_theme"] = next(
            (
                part.strip()
                for part in row["theme"].split(";")
                if part.strip()
            ),
            "Other Research Themes"
        )

        records.append(row)

    if not records:
        raise ValueError(
            "No publications found; archive not written"
        )

    return sorted(
        records,
        key=lambda r: date_key(r["date"]),
        reverse=True
    )


# INDIVIDUAL PUBLICATION ENTRY

def entry(row):

    title = esc(row["title"])

    url = safe_url(row["url"])

    if url:
        title = f'<a href="{esc(url)}">{title}</a>'

    meta = [
        part for part in
        (row["publisher"], row["date"])
        if part
    ]

    if row["is_oped"]:

        meta.append(authorship(row["authors"]))

    elif row["authors"]:

        meta.insert(0, row["authors"])

    return (
        f"<li><strong>{title}</strong><br>"
        f"<small>{esc(' · '.join(meta))}</small></li>"
    )


# PUBLICATION SECTIONS

def section(label, items, level=2):

    return (
        f"<h{level}>{esc(label)} ({len(items)})</h{level}>\n"
        "<ul>\n"
        + "\n".join(entry(row) for row in items)
        + "\n</ul>"
    )


# GENERATE COMPLETE HTML ARCHIVE

def render(records):

    academic = defaultdict(list)

    opeds = defaultdict(list)

    standard_types = {
        norm(name): name
        for name in TYPE_LABELS
    }

    standard_themes = {
        norm(name): name
        for name in THEME_ORDER
    }

    for row in records:

        if row["is_oped"]:

            theme = standard_themes.get(
                norm(row["primary_theme"]),
                row["primary_theme"]
            )

            opeds[theme].append(row)

        else:

            category = standard_types.get(
                norm(row["type"]),
                row["type"]
            )

            academic[category].append(row)

    sections = []

    for name in (
        list(TYPE_LABELS)
        + [
            key for key in academic
            if key not in TYPE_LABELS
        ]
    ):

        if academic.get(name):

            sections.append(
                section(
                    TYPE_LABELS.get(name, name),
                    academic[name]
                )
            )

    if opeds:

        sections.append(
            f"<h2>Op-Eds and Commentaries "
            f"({sum(map(len, opeds.values()))})</h2>"
        )

        for theme in (
            THEME_ORDER
            + [
                key for key in opeds
                if key not in THEME_ORDER
            ]
        ):

            if opeds.get(theme):

                sections.append(
                    section(theme, opeds[theme], level=3)
                )

    return f'''<!DOCTYPE html>

<html lang="en">

<head>

  <meta charset="utf-8">

  <meta name="viewport"
        content="width=device-width, initial-scale=1">

  <title>Complete Publication Archive | Dr. Muhammad Zulfikar Rakhmat</title>

  <meta name="description"
        content="Complete publication archive of Dr. Muhammad Zulfikar Rakhmat, including books, journal articles, reports, op-eds and commentaries.">

  <meta name="author"
        content="Muhammad Zulfikar Rakhmat">

  <link rel="canonical"
        href="https://zulfikars.com/publication-archive.html">

  <link rel="stylesheet" href="new_updated.css">

</head>

<body class="publications-page wide-content-page">

<header class="site-header" id="banner">

  <h2>
    <a href="index.html">
      Dr. Muhammad <strong>Zulfikar</strong> Rakhmat
    </a>
  </h2>

  <nav class="top-nav" aria-label="Main navigation">

    <ul>
      <li><a href="index.html">Bio</a></li>
      <li><a href="publications.html">Publications</a></li>
      <li><a href="speakings.html">Speakings</a></li>
      <li><a href="travels.html">Travels</a></li>
    </ul>

  </nav>

</header>

<div class="page-layout wide-content-page">

  <main id="content">

    <h1>Complete Publication Archive</h1>

    <p>
      <a href="publications.html">
        Return to searchable publications
      </a>
    </p>

    <p>Total Publications: {len(records)}</p>

    {chr(10).join(sections)}

  </main>

  <footer id="footer">
    © zulfikars.com.
  </footer>

</div>

</body>

</html>
'''


# FETCH GOOGLE SHEETS AND WRITE ARCHIVE

def main():

    request = Request(
        CSV_URL,
        headers={"User-Agent": "PublicationArchive/1.0"}
    )

    with urlopen(request, timeout=60) as response:

        csv_text = response.read().decode("utf-8-sig")

    records = parse_rows(csv_text)

    page = render(records)

    temporary = OUTPUT.with_suffix(".html.tmp")

    temporary.write_text(page, encoding="utf-8")

    temporary.replace(OUTPUT)

    print(
        f"Generated {OUTPUT.name}: "
        f"{len(records)} publications"
    )


if __name__ == "__main__":

    main()
