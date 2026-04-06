"""
Script 2 — Ingestion des textes (avis) alignée sur le même périmètre que les images.

Jointure : mêmes filtres que 01_ingestion_images.py (quartier + annonces avec picture_url).
Sortie : data/raw/texts/<listing_id>.txt (UTF-8), jointure naturelle avec <id>.jpg.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LISTINGS = PROJECT_ROOT / "data" / "raw" / "tabular" / "listings.csv"
DEFAULT_REVIEWS = PROJECT_ROOT / "data" / "raw" / "tabular" / "reviews.csv"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "raw" / "texts"

CHUNK_ROWS = 100_000
_TAG_RE = re.compile(r"<[^>]+>")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Construit un corpus texte par annonce (avis agrégés, périmètre Élysée)."
    )
    p.add_argument("--listings", type=Path, default=DEFAULT_LISTINGS)
    p.add_argument("--reviews", type=Path, default=DEFAULT_REVIEWS)
    p.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    p.add_argument(
        "--neighbourhood",
        type=str,
        default="Élysée",
        help="Sous-chaîne neighbourhood_cleansed (identique au script images).",
    )
    p.add_argument(
        "--include-all-neighbourhoods",
        action="store_true",
        help="Ignore le filtre quartier (même logique listing que --include-all sur le script 1).",
    )
    p.add_argument(
        "--overwrite",
        action="store_true",
        help="Réécrit les .txt existants ; sinon ils sont ignorés (idempotence).",
    )
    p.add_argument(
        "--limit-listings",
        type=int,
        default=None,
        help="Limite le nombre d’annonces du périmètre traitées (debug).",
    )
    return p.parse_args()


def listing_ids_in_scope(
    listings_path: Path,
    neighbourhood_substring: str | None,
    include_all_neighbourhoods: bool,
) -> list[int]:
    """Même périmètre que 01_ingestion_images : id + picture_url + quartier."""
    df = pd.read_csv(listings_path, encoding="utf-8", low_memory=False)
    required = {"id", "picture_url", "neighbourhood_cleansed"}
    missing = required - set(df.columns)
    if missing:
        raise SystemExit(f"Colonnes manquantes dans listings.csv : {missing}")
    df = df.dropna(subset=["id", "picture_url"])
    df["picture_url"] = df["picture_url"].astype(str).str.strip()
    df = df[df["picture_url"].str.len() > 0]
    df = df.drop_duplicates(subset=["id"], keep="first")
    if not include_all_neighbourhoods and neighbourhood_substring:
        sub = neighbourhood_substring.strip()
        if sub:
            mask = (
                df["neighbourhood_cleansed"]
                .fillna("")
                .astype(str)
                .str.contains(sub, case=False, regex=False)
            )
            df = df[mask]
    ids = df["id"].astype(int).tolist()
    return ids


def clean_comment(raw: object) -> str:
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return ""
    s = str(raw)
    s = html.unescape(s)
    s = _TAG_RE.sub(" ", s)
    s = re.sub(r"\s+", " ", s, flags=re.UNICODE).strip()
    return s


def collect_reviews_by_listing(
    reviews_path: Path,
    allowed_ids: set[int],
) -> dict[int, list[tuple[pd.Timestamp, str]]]:
    """Lit reviews par chunks ; retourne listing_id -> [(date, texte nettoyé), ...]."""
    by_listing: dict[int, list[tuple[pd.Timestamp, str]]] = defaultdict(list)
    usecols = ["listing_id", "date", "comments", "id"]

    reader = pd.read_csv(
        reviews_path,
        encoding="utf-8",
        chunksize=CHUNK_ROWS,
        low_memory=False,
        usecols=lambda c: c in usecols,
    )

    for chunk_idx, chunk in enumerate(reader):
        sub = chunk[chunk["listing_id"].isin(allowed_ids)]
        if sub.empty:
            continue
        try:
            dates = pd.to_datetime(sub["date"], errors="coerce")
            texts = sub["comments"].map(clean_comment)
            lids = sub["listing_id"].astype(int).to_numpy()
            rev_ids = sub["id"].to_numpy() if "id" in sub.columns else None
        except Exception as e:
            print(f"Chunk {chunk_idx} : erreur préparation : {e}", file=sys.stderr)
            continue

        for i in range(len(sub)):
            try:
                text = texts.iloc[i]
                if not text:
                    continue
                ts = dates.iloc[i]
                if pd.isna(ts):
                    ts = pd.Timestamp(1970, 1, 1, tzinfo=None)
                lid = int(lids[i])
                by_listing[lid].append((ts, text))
            except Exception as e:
                rid = rev_ids[i] if rev_ids is not None else i
                print(
                    f"Ligne ignorée (chunk {chunk_idx}, review_id≈{rid}) : {e}",
                    file=sys.stderr,
                )
    return by_listing


def format_listing_file(listing_id: int, items: list[tuple[pd.Timestamp, str]]) -> str:
    items_sorted = sorted(items, key=lambda x: (x[0], x[1]))
    lines = [f"Commentaires pour l'annonce {listing_id}:", ""]
    for _, text in items_sorted:
        lines.append(f"- {text}")
    return "\n".join(lines) + "\n"


def main() -> None:
    args = parse_args()
    listings_path: Path = args.listings
    reviews_path: Path = args.reviews
    out_dir: Path = args.output_dir

    if not listings_path.is_file():
        raise SystemExit(f"Fichier introuvable : {listings_path}")
    if not reviews_path.is_file():
        raise SystemExit(f"Fichier introuvable : {reviews_path}")

    nh = None if args.include_all_neighbourhoods else (args.neighbourhood or "").strip()
    listing_ids = listing_ids_in_scope(
        listings_path,
        nh if nh else None,
        args.include_all_neighbourhoods,
    )
    if args.limit_listings is not None:
        listing_ids = listing_ids[: args.limit_listings]

    allowed = set(listing_ids)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Périmètre : {len(listing_ids)} annonces (aligné script images). Lecture des avis…")

    by_listing = collect_reviews_by_listing(reviews_path, allowed)

    written = 0
    skipped = 0
    empty = 0

    for lid in listing_ids:
        path = out_dir / f"{lid}.txt"
        if path.is_file() and not args.overwrite:
            skipped += 1
            continue
        items = by_listing.get(lid, [])
        if not items:
            body = (
                f"Commentaires pour l'annonce {lid}:\n\n"
                f"- (Aucun commentaire disponible pour cette annonce dans le périmètre filtré.)\n"
            )
            empty += 1
        else:
            body = format_listing_file(lid, items)
        try:
            path.write_text(body, encoding="utf-8", newline="\n")
            written += 1
        except OSError as e:
            print(f"Écriture impossible pour l’ID {lid} : {e}", file=sys.stderr)

    print(
        f"Terminé. Fichiers écrits : {written}, ignorés (déjà présents) : {skipped}, "
        f"sans avis (fichier avec placeholder) : {empty}."
    )


if __name__ == "__main__":
    main()
