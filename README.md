# ImmoVision 360 - Data Lake Ingestion (Images + Textes)

## Titre et Contexte

Ce livrable met en place la base du Data Lake pour **ImmoVision 360** afin d'alimenter la Phase 2 (IA Vision + NLP).  
L'objectif est de transformer des fichiers tabulaires bruts (`listings.csv`, `reviews.csv`) en artefacts exploitables par annonce:

- une image normalisee `data/raw/images/<ID>.jpg` (320x320),
- un corpus texte `data/raw/texts/<ID>.txt` (avis fusionnes),
- un controle qualite automatisé via un script de sanity check.

Le perimetre applique est **Elysee**, reconstruit de maniere identique dans les trois scripts.

## Structure du Repertoire

```text
Immovision-360/
|-- data/
|   `-- raw/
|       |-- images/                 # <ID>.jpg (ingestion script 1, 320x320)
|       |-- texts/                  # <ID>.txt (ingestion script 2)
|       `-- tabular/
|           |-- listings.csv        # source Open Data (local)
|           `-- reviews.csv         # source Open Data (local)
|-- scripts/
|   |-- 01_ingestion_images.py
|   |-- 02_ingestion_texts.py
|   `-- 03_sanity_check.py
|-- requirements.txt
|-- .gitignore
`-- README.md
```

## Notice d'Execution

1. **Installer les dependances Python**

   ```bash
   pip install -r requirements.txt
   ```

2. **Lancer l'ingestion images (Script 1)**

   ```bash
   python scripts/01_ingestion_images.py
   ```

   - Filtre par defaut: `neighbourhood_cleansed` contient `Elysee`.
   - Idempotence: si `data/raw/images/<ID>.jpg` existe deja, le script ignore l'ID.
   - Courtoisie reseau: User-Agent explicite + delai entre requetes.

3. **Lancer l'ingestion textes (Script 2)**

   ```bash
   python scripts/02_ingestion_texts.py
   ```

   - Jointure sur le meme perimetre que le script 1.
   - Un fichier texte par annonce du perimetre (`<ID>.txt`), y compris placeholder si aucun avis.
   - `--overwrite` pour regenerer les fichiers existants.

4. **Lancer le controle qualite (Script 3)**

   ```bash
   python scripts/03_sanity_check.py
   ```

   - Compare le theorique vs physique pour images et textes.
   - Liste les IDs manquants (echantillon) et les incoherences croisees image/texte.

## Audit des Donnees (Resultats du Sanity Check)

Resultat observe lors de l'execution de `python scripts/03_sanity_check.py`:

- **Perimetre de reference (Elysee): 2625 annonces**
- **Images**
  - Attendues: **2625**
  - Presentes sur disque (`data/raw/images/`): **536**
  - Manquantes: **2089**
  - Taux de completion: **20.42%**
- **Textes**
  - Attendus: **2625** (regle projet: 1 fichier texte par annonce du perimetre)
  - Presents sur disque (`data/raw/texts/`): **2625**
  - Manquants: **0**
  - Textes vides/anormaux detectes: **0**
  - Taux de completion: **100.00%**
- **Cohérence croisee**
  - IDs avec image **et** texte: **536**
  - IDs texte sans image: **2089**
  - IDs image sans texte: **0**

### Nombre d'erreurs rencontrees

Le pipeline image est robuste (try/except) et continue en cas d'echec unitaire.  
A l'etat du run audite, le volume de non-completion cote image est de **2089 IDs** (assimile a des echecs de telechargement ou non-traites a ce stade).  
Le pipeline texte n'a pas d'erreur bloquante visible dans l'audit final (**0 anomalie de presence/vidage**).

## Analyse des Pertes

La deperdition cote image (2089 annonces sans `.jpg` au moment de l'audit) est techniquement plausible et attendue sur ce type de source web:

- **Liens morts / expires**: certains `picture_url` retournent 404 ou ressources retirees.
- **Instabilite reseau**: timeouts intermittents, coupures, erreurs de transport.
- **Limitations serveur / anti-abus**: throttling implicite, erreurs 429/5xx possibles selon la charge.
- **Longue duree d'ingestion**: avec delai volontaire entre requetes (courtoisie), la completion totale prend plusieurs heures; un audit intermediaire capture donc un etat partiel.

Le design idempotent permet de relancer le script sans ecraser les fichiers deja ingeres, jusqu'a convergence maximale du stock image.

## Rendu attendu (Depot Git)

Le depot doit contenir:

- les 3 scripts operationnels (`01_ingestion_images.py`, `02_ingestion_texts.py`, `03_sanity_check.py`),
- `requirements.txt`,
- ce `README.md`,
- `.gitignore`.

Lien du depot GitHub (a renseigner apres `git push`) : **[AJOUTER_URL_DU_DEPOT_ICI](https://github.com/)**.

## Politique Git / Donnees Lourdes

Conformement a la contrainte projet, les donnees brutes restent locales et ne doivent pas etre poussees:

```gitignore
data/raw/images/*
data/raw/texts/*
data/raw/tabular/*.csv
```

Cela permet de conserver l'architecture de dossiers en local pour les tests, tout en gardant un repository leger.
