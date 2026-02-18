"""
Scraper hebdomadaire — Maddyness MaddyMoney
Récupère les startups ayant levé des fonds et envoie les données vers Google Sheets.

Usage :
    python scraper.py

Variables d'environnement requises :
    GOOGLE_SHEETS_WEBHOOK_URL : URL du webhook Google Apps Script (voir README)
"""

import os
import json
import time
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

MADDYNESS_URL = "https://www.maddyness.com/hashtag/maddymoney/"
WEBHOOK_URL = os.environ.get("GOOGLE_SHEETS_WEBHOOK_URL", "")
LOOKBACK_DAYS = 8          # Articles des 8 derniers jours (marge pour ne rien rater)
MAX_PAGES = 5              # Nombre max de pages à parcourir
PARIS_TZ = ZoneInfo("Europe/Paris")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

# Headers imitant un navigateur pour éviter les blocages 403
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "DNT": "1",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Cache-Control": "max-age=0",
}


# ---------------------------------------------------------------------------
# Scraping
# ---------------------------------------------------------------------------

def fetch_page(url: str) -> str:
    """Télécharge une page avec retry exponentiel (max 3 tentatives)."""
    session = requests.Session()
    session.headers.update(HEADERS)

    for attempt in range(1, 4):
        try:
            resp = session.get(url, timeout=30)
            resp.raise_for_status()
            return resp.text
        except requests.HTTPError as e:
            log.warning("HTTP %s sur %s (tentative %d/3)", e.response.status_code, url, attempt)
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
        except requests.RequestException as e:
            log.warning("Erreur réseau : %s (tentative %d/3)", e, attempt)
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def parse_date(raw: str) -> datetime | None:
    """Essaie plusieurs formats de date courants."""
    formats = [
        "%Y-%m-%dT%H:%M:%S%z",   # ISO 8601 avec fuseau
        "%Y-%m-%dT%H:%M:%S",      # ISO 8601 sans fuseau
        "%d/%m/%Y",
        "%d %B %Y",
        "%B %d, %Y",
    ]
    # Noms de mois français
    fr_months = {
        "janvier": "January", "février": "February", "mars": "March",
        "avril": "April", "mai": "May", "juin": "June",
        "juillet": "July", "août": "August", "septembre": "September",
        "octobre": "October", "novembre": "November", "décembre": "December",
    }
    normalized = raw.strip()
    for fr, en in fr_months.items():
        normalized = normalized.replace(fr, en)

    for fmt in formats:
        try:
            dt = datetime.strptime(normalized, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=PARIS_TZ)
            return dt
        except ValueError:
            continue
    return None


def parse_articles(html: str) -> list[dict]:
    """Extrait les articles depuis le HTML d'une page Maddyness."""
    soup = BeautifulSoup(html, "html.parser")
    articles = []

    # Maddyness utilise des balises <article> pour chaque carte d'article
    cards = soup.find_all("article")

    for card in cards:
        try:
            # --- Titre & lien ---
            title_tag = card.find(["h2", "h3", "h4"])
            if not title_tag:
                continue
            link_tag = title_tag.find("a") or card.find("a", href=True)
            if not link_tag:
                continue
            titre = title_tag.get_text(strip=True)
            lien = link_tag.get("href", "")
            if lien and not lien.startswith("http"):
                lien = "https://www.maddyness.com" + lien

            # --- Date ---
            date_str = ""
            time_tag = card.find("time")
            if time_tag:
                date_str = time_tag.get("datetime") or time_tag.get_text(strip=True)
            # Fallback : cherche un span/div avec classe contenant "date"
            if not date_str:
                for tag in card.find_all(["span", "div", "p"]):
                    cls = " ".join(tag.get("class", []))
                    if "date" in cls.lower() or "time" in cls.lower():
                        date_str = tag.get_text(strip=True)
                        break

            # --- Secteur ---
            secteur = ""
            for tag in card.find_all(["span", "a", "div"]):
                cls = " ".join(tag.get("class", []))
                if any(k in cls.lower() for k in ("category", "categorie", "tag", "rubrique", "label")):
                    secteur = tag.get_text(strip=True)
                    break

            # --- Montant levé (souvent dans le titre ou le chapeau) ---
            montant = ""
            resume_tag = card.find(["p", "div"], class_=lambda c: c and (
                "excerpt" in c or "intro" in c or "description" in c or "summary" in c
            ))
            texte_complet = titre + " " + (resume_tag.get_text(strip=True) if resume_tag else "")
            # Patterns courants : "5 millions", "5M€", "50 M€", "seed", etc.
            import re
            montant_match = re.search(
                r"(\d[\d\s,.]*(?:million|M|k|K|milliard)?[\s]?(?:€|euros?|dollars?|\$)?)",
                texte_complet,
                re.IGNORECASE,
            )
            if montant_match:
                montant = montant_match.group(1).strip()

            articles.append({
                "titre": titre,
                "lien": lien,
                "date": date_str,
                "secteur": secteur,
                "montant": montant,
            })

        except Exception as exc:
            log.debug("Impossible de parser une carte : %s", exc)
            continue

    return articles


def is_recent(date_str: str, cutoff: datetime) -> bool:
    """Retourne True si l'article est postérieur à la date de coupure."""
    if not date_str:
        return True   # On garde les articles sans date plutôt que de les perdre
    dt = parse_date(date_str)
    if dt is None:
        return True
    return dt >= cutoff


def scrape_maddymoney() -> list[dict]:
    """
    Parcourt les pages MaddyMoney et retourne les articles
    publiés au cours des LOOKBACK_DAYS derniers jours.
    """
    cutoff = datetime.now(tz=PARIS_TZ) - timedelta(days=LOOKBACK_DAYS)
    log.info("Recherche des articles depuis le %s", cutoff.strftime("%d/%m/%Y"))

    all_articles: list[dict] = []
    stop_paging = False

    for page in range(1, MAX_PAGES + 1):
        url = MADDYNESS_URL if page == 1 else f"{MADDYNESS_URL}page/{page}/"
        log.info("Chargement de la page %d : %s", page, url)

        try:
            html = fetch_page(url)
        except Exception as exc:
            log.error("Impossible de charger la page %d : %s", page, exc)
            break

        articles = parse_articles(html)
        if not articles:
            log.info("Aucun article trouvé sur la page %d, arrêt.", page)
            break

        for art in articles:
            if is_recent(art["date"], cutoff):
                all_articles.append(art)
            else:
                # Les articles sont en ordre chronologique inverse ;
                # dès qu'on dépasse la période, on peut s'arrêter.
                stop_paging = True

        log.info(
            "Page %d : %d article(s) trouvé(s), %d récent(s) au total",
            page, len(articles), len(all_articles),
        )

        if stop_paging:
            break

        time.sleep(1)   # Pause polie entre les pages

    # Dédoublonnage par lien
    seen = set()
    unique = []
    for art in all_articles:
        if art["lien"] not in seen:
            seen.add(art["lien"])
            unique.append(art)

    log.info("Total : %d article(s) unique(s) récent(s)", len(unique))
    return unique


# ---------------------------------------------------------------------------
# Envoi vers Google Sheets
# ---------------------------------------------------------------------------

def send_to_google_sheets(articles: list[dict]) -> None:
    """Envoie les articles au webhook Google Apps Script."""
    if not WEBHOOK_URL:
        log.warning(
            "GOOGLE_SHEETS_WEBHOOK_URL non défini. "
            "Les données sont affichées ici mais pas envoyées."
        )
        print(json.dumps(articles, indent=2, ensure_ascii=False))
        return

    if not articles:
        log.info("Aucun nouvel article à envoyer.")
        return

    payload = {
        "source": "maddyness-maddymoney",
        "scraped_at": datetime.now(tz=PARIS_TZ).isoformat(),
        "articles": articles,
    }

    log.info("Envoi de %d article(s) vers Google Sheets...", len(articles))
    resp = requests.post(WEBHOOK_URL, json=payload, timeout=30)
    resp.raise_for_status()
    log.info("Données envoyées avec succès (statut %s).", resp.status_code)


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------

def main() -> None:
    log.info("=== Démarrage du scraper MaddyMoney ===")
    articles = scrape_maddymoney()

    if articles:
        log.info("Articles récupérés :")
        for i, art in enumerate(articles, 1):
            log.info("  %d. %s | %s | %s | %s", i, art["titre"], art["date"], art["montant"], art["secteur"])
    else:
        log.info("Aucun nouvel article cette semaine.")

    send_to_google_sheets(articles)
    log.info("=== Scraper terminé ===")


if __name__ == "__main__":
    main()
