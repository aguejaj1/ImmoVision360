"""
Script 1 — Ingestion d'images (Data Lake / Phase IA Vision).

Données : listings issus d’Inside Airbnb (Open Data). Avant usage en production,
consulter la licence et les politiques :
https://insideairbnb.com/about/
https://insideairbnb.com/fr/data-policies/
https://insideairbnb.com/fr/get-the-data/

Ce script respecte une courtoisie réseau : User-Agent explicite, délai entre requêtes,
et vérification robots.txt par hôte (cache). Les chemins d’images publics type
/pictures/ sur le CDN Airbnb sont en général autorisés ; les chemins interdits
(/user/, etc.) sont ignorés si robots.txt l’exige.
"""

from __future__ import annotations

import argparse
import sys
import time
import urllib.robotparser
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import requests
from PIL import Image, ImageOps

# Répertoire projet : .../Immovision-360/scripts/ -> parent = racine
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LISTINGS = PROJECT_ROOT / "data" / "raw" / "tabular" / "listings.csv"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "raw" / "images"

USER_AGENT = (
    "Immovision360/1.0 (+https://insideairbnb.com/get-the-data/; "
    "recherche académique / data lake local; Python requests)"
)

IMAGE_SIZE = (320, 320)
DEFAULT_DELAY_SEC = 0.75
REQUEST_TIMEOUT_SEC = 45

_robots_cache: dict[str, urllib.robotparser.RobotFileParser] = {}


def _robots_for_url(url: str) -> urllib.robotparser.RobotFileParser | None:
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return None
    base = f"{parsed.scheme}://{parsed.netloc}"
    if base in _robots_cache:
        return _robots_cache[base]
    robots_url = f"{base}/robots.txt"
    rp = urllib.robotparser.RobotFileParser()
    rp.set_url(robots_url)
    try:
        rp.read()
    except Exception:
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(robots_url)
        rp.parse([])  # vide : n’interdit rien si lecture impossible
    _robots_cache[base] = rp
    return rp


def allowed_by_robots(url: str) -> bool:
    rp = _robots_for_url(url)
    if rp is None:
        return False
    try:
        return rp.can_fetch(USER_AGENT, url)
    except Exception:
        return True


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Télécharge et redimensionne les images listing (id.jpg)."
    )
    p.add_argument(
        "--listings",
        type=Path,
        default=DEFAULT_LISTINGS,
        help="Chemin vers listings.csv",
    )
    p.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Dossier de sortie (fichiers <id>.jpg)",
    )
    p.add_argument(
        "--neighbourhood",
        type=str,
        default="Élysée",
        help="Filtre : sous-chaîne dans neighbourhood_cleansed (ex. Élysée).",
    )
    p.add_argument(
        "--include-all-neighbourhoods",
        action="store_true",
        help="Ignore le filtre quartier (toutes les lignes avec picture_url).",
    )
    p.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY_SEC,
        help="Pause en secondes entre deux téléchargements.",
    )
    p.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Nombre max. de lignes à traiter après filtre (debug).",
    )
    return p.parse_args()


def load_and_filter(
    listings_path: Path, neighbourhood_substring: str | None
) -> pd.DataFrame:
    df = pd.read_csv(listings_path, encoding="utf-8", low_memory=False)
    required = {"id", "picture_url", "neighbourhood_cleansed"}
    missing = required - set(df.columns)
    if missing:
        raise SystemExit(f"Colonnes manquantes dans le CSV : {missing}")
    df = df.dropna(subset=["id", "picture_url"])
    df["picture_url"] = df["picture_url"].astype(str).str.strip()
    df = df[df["picture_url"].str.len() > 0]
    df = df.drop_duplicates(subset=["id"], keep="first")
    if neighbourhood_substring:
        sub = neighbourhood_substring.strip()
        if sub:
            mask = (
                df["neighbourhood_cleansed"]
                .fillna("")
                .astype(str)
                .str.contains(sub, case=False, regex=False)
            )
            df = df[mask]
    return df


def download_resize_save(
    listing_id: int,
    url: str,
    out_path: Path,
    session: requests.Session,
    delay_sec: float,
) -> None:
    time.sleep(delay_sec)
    if not allowed_by_robots(url):
        print(
            f"Robots.txt interdit le fetch pour l’ID {listing_id} — ignoré.",
            file=sys.stderr,
        )
        return
    try:
        r = session.get(
            url,
            timeout=REQUEST_TIMEOUT_SEC,
            stream=False,
        )
        r.raise_for_status()
    except requests.exceptions.Timeout:
        print(f"Timeout pour l’ID {listing_id}", file=sys.stderr)
        return
    except requests.exceptions.HTTPError as e:
        code = e.response.status_code if e.response is not None else "?"
        if code == 404:
            print(f"Lien mort pour l’ID {listing_id}")
        else:
            print(f"Erreur HTTP {code} pour l’ID {listing_id}: {e}", file=sys.stderr)
        return
    except requests.exceptions.RequestException as e:
        print(f"Erreur réseau pour l’ID {listing_id}: {e}", file=sys.stderr)
        return

    try:
        img = Image.open(BytesIO(r.content))
        img = img.convert("RGB")
        out = ImageOps.fit(
            img,
            IMAGE_SIZE,
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )
        out.save(out_path, format="JPEG", quality=88, optimize=True)
    except Exception as e:
        print(f"Image invalide ou erreur traitement pour l’ID {listing_id}: {e}", file=sys.stderr)


def main() -> None:
    args = parse_args()
    listings_path: Path = args.listings
    out_dir: Path = args.output_dir
    neighbourhood = args.neighbourhood or ""

    if not listings_path.is_file():
        raise SystemExit(f"Fichier introuvable : {listings_path}")

    out_dir.mkdir(parents=True, exist_ok=True)

    nh_filter = None
    if not args.include_all_neighbourhoods and neighbourhood.strip():
        nh_filter = neighbourhood.strip()
    df = load_and_filter(listings_path, nh_filter)
    if args.limit is not None:
        df = df.head(args.limit)

    total = len(df)
    print(f"Lignes à traiter après filtre : {total} (sortie : {out_dir})")

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    done = 0
    skipped = 0
    for _, row in df.iterrows():
        lid = int(row["id"])
        url = str(row["picture_url"]).strip()
        target = out_dir / f"{lid}.jpg"

        if target.is_file():
            skipped += 1
            continue

        download_resize_save(lid, url, target, session, args.delay)
        done += 1

    print(f"Terminé. Téléchargements traités cette exécution : {done}, déjà présents (skip) : {skipped}.")


if __name__ == "__main__":
    main()
