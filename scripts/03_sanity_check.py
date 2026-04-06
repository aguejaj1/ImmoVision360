"""
Script 3 — Sanity check Data Lake (images + textes).

Règle de référence alignée sur les scripts 1 et 2:
- IDs attendus = listings avec id, picture_url non vide, dédoublonnés, filtrés quartier.
- Images attendues = 1 fichier <id>.jpg par ID attendu.
- Textes attendus = 1 fichier <id>.txt par ID attendu (script 2 écrit aussi un placeholder
  quand une annonce n'a pas d'avis).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LISTINGS = PROJECT_ROOT / "data" / "raw" / "tabular" / "listings.csv"
DEFAULT_IMAGES_DIR = PROJECT_ROOT / "data" / "raw" / "images"
DEFAULT_TEXTS_DIR = PROJECT_ROOT / "data" / "raw" / "texts"


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Audit de complétion et cohérence image/texte du Data Lake."
    )
    p.add_argument("--listings", type=Path, default=DEFAULT_LISTINGS)
    p.add_argument("--images-dir", type=Path, default=DEFAULT_IMAGES_DIR)
    p.add_argument("--texts-dir", type=Path, default=DEFAULT_TEXTS_DIR)
    p.add_argument("--neighbourhood", type=str, default="Élysée")
    p.add_argument(
        "--include-all-neighbourhoods",
        action="store_true",
        help="Ignore le filtre quartier (même logique que scripts 1/2).",
    )
    p.add_argument(
        "--sample-missing",
        type=int,
        default=5,
        help="Nombre d'IDs manquants à afficher par section.",
    )
    return p.parse_args()


def listing_ids_in_scope(
    listings_path: Path,
    neighbourhood_substring: str | None,
    include_all_neighbourhoods: bool,
) -> list[int]:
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

    return sorted(df["id"].astype(int).tolist())


def ids_from_dir(directory: Path, ext: str) -> set[int]:
    ids: set[int] = set()
    if not directory.exists():
        return ids
    for p in directory.glob(f"*.{ext}"):
        try:
            ids.add(int(p.stem))
        except ValueError:
            continue
    return ids


def pct(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return 100.0 * numerator / denominator


def format_first(ids: list[int], limit: int) -> str:
    if not ids:
        return "aucun"
    return ", ".join(str(x) for x in ids[:limit])


def main() -> None:
    args = parse_args()
    if not args.listings.is_file():
        raise SystemExit(f"Fichier listings introuvable : {args.listings}")

    neighbourhood = (
        "TOUS"
        if args.include_all_neighbourhoods
        else ((args.neighbourhood or "").strip() or "TOUS")
    )
    nh_filter = None if args.include_all_neighbourhoods else (args.neighbourhood or "").strip()
    ref_ids = listing_ids_in_scope(args.listings, nh_filter if nh_filter else None, args.include_all_neighbourhoods)
    ref_set = set(ref_ids)

    # Images
    image_ids_present = ids_from_dir(args.images_dir, "jpg")
    image_expected = len(ref_ids)
    image_present_for_scope = sorted(ref_set & image_ids_present)
    image_missing = sorted(ref_set - image_ids_present)
    image_out_of_scope = sorted(image_ids_present - ref_set)

    # Textes
    text_ids_present = ids_from_dir(args.texts_dir, "txt")
    text_expected = len(ref_ids)  # Règle script 2: un fichier texte par ID, placeholder si besoin.
    text_present_for_scope = sorted(ref_set & text_ids_present)
    text_missing = sorted(ref_set - text_ids_present)
    text_out_of_scope = sorted(text_ids_present - ref_set)

    # Détection textes anormaux (fichier vide ou uniquement espaces)
    text_abnormal_empty: list[int] = []
    for lid in text_present_for_scope:
        p = args.texts_dir / f"{lid}.txt"
        try:
            if p.stat().st_size == 0:
                text_abnormal_empty.append(lid)
                continue
            content = p.read_text(encoding="utf-8", errors="ignore").strip()
            if not content:
                text_abnormal_empty.append(lid)
        except OSError:
            text_abnormal_empty.append(lid)

    # Cohérence croisée dans le périmètre
    both_present = ref_set & image_ids_present & text_ids_present
    image_without_text = sorted((ref_set & image_ids_present) - text_ids_present)
    text_without_image = sorted((ref_set & text_ids_present) - image_ids_present)

    print("=" * 78)
    print(f"Périmètre : {neighbourhood} — {len(ref_ids)} annonces de référence")
    print("=" * 78)
    print(
        "Images : attendues={0} / présentes={1} / complétion={2:.2f}%".format(
            image_expected, len(image_present_for_scope), pct(len(image_present_for_scope), image_expected)
        )
    )
    print(f" - IDs sans .jpg (top {args.sample_missing}) : {format_first(image_missing, args.sample_missing)}")
    print(
        f" - .jpg hors périmètre (top {args.sample_missing}) : "
        f"{format_first(image_out_of_scope, args.sample_missing)}"
    )
    print()
    print(
        "Textes : attendus={0} / présents={1} / complétion={2:.2f}%".format(
            text_expected, len(text_present_for_scope), pct(len(text_present_for_scope), text_expected)
        )
    )
    print(f" - IDs sans .txt (top {args.sample_missing}) : {format_first(text_missing, args.sample_missing)}")
    print(
        f" - .txt vides/anormaux (top {args.sample_missing}) : "
        f"{format_first(sorted(text_abnormal_empty), args.sample_missing)}"
    )
    print(
        f" - .txt hors périmètre (top {args.sample_missing}) : "
        f"{format_first(text_out_of_scope, args.sample_missing)}"
    )
    print()
    print("Cohérence image/texte (dans le périmètre) :")
    print(f" - IDs avec image ET texte : {len(both_present)}")
    print(
        f" - IDs image sans texte (top {args.sample_missing}) : "
        f"{format_first(image_without_text, args.sample_missing)}"
    )
    print(
        f" - IDs texte sans image (top {args.sample_missing}) : "
        f"{format_first(text_without_image, args.sample_missing)}"
    )
    print("=" * 78)


if __name__ == "__main__":
    main()
