# Scraper MaddyMoney

Outil qui récupère automatiquement chaque semaine les startups françaises ayant levé des fonds sur [Maddyness MaddyMoney](https://www.maddyness.com/hashtag/maddymoney/) et envoie les données dans une Google Sheet.

**Données récupérées par article :**
- Titre et lien de l'article
- Date de publication
- Montant levé (extrait du titre/résumé)
- Secteur d'activité

---

## Installation en 4 étapes

### Étape 1 — Créer la Google Sheet et le script de réception

1. Ouvre [Google Sheets](https://sheets.google.com) et crée une nouvelle feuille
2. Dans le menu, clique sur **Extensions → Apps Script**
3. Efface tout le code existant et colle le code ci-dessous :

```javascript
const SHEET_NAME = "MaddyMoney";

function doPost(e) {
  try {
    const data = JSON.parse(e.postData.contents);
    const sheet = getOrCreateSheet();

    // Ajoute l'en-tête si la feuille est vide
    if (sheet.getLastRow() === 0) {
      sheet.appendRow(["Titre", "Lien", "Date", "Montant", "Secteur", "Importé le"]);
      sheet.getRange(1, 1, 1, 6).setFontWeight("bold");
    }

    const importedAt = new Date().toLocaleString("fr-FR");
    const articles = data.articles || [];

    articles.forEach(function(art) {
      sheet.appendRow([
        art.titre || "",
        art.lien  || "",
        art.date  || "",
        art.montant  || "",
        art.secteur  || "",
        importedAt,
      ]);
    });

    return ContentService
      .createTextOutput(JSON.stringify({ status: "ok", count: articles.length }))
      .setMimeType(ContentService.MimeType.JSON);

  } catch (err) {
    return ContentService
      .createTextOutput(JSON.stringify({ status: "error", message: err.message }))
      .setMimeType(ContentService.MimeType.JSON);
  }
}

function getOrCreateSheet() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  return ss.getSheetByName(SHEET_NAME) || ss.insertSheet(SHEET_NAME);
}
```

4. Clique sur **Déployer → Nouveau déploiement**
5. Type : **Application Web**
6. Exécuter en tant que : **Moi**
7. Accès autorisé : **Tout le monde**
8. Clique sur **Déployer**, autorise les permissions demandées
9. **Copie l'URL de déploiement** — elle ressemble à :
   `https://script.google.com/macros/s/XXXXXXXXXX/exec`

---

### Étape 2 — Mettre l'URL dans les secrets GitHub

1. Va dans ton dépôt GitHub
2. Clique sur **Settings → Secrets and variables → Actions**
3. Clique sur **New repository secret**
4. Nom : `GOOGLE_SHEETS_WEBHOOK_URL`
5. Valeur : l'URL copiée à l'étape 1
6. Clique sur **Add secret**

---

### Étape 3 — Activer GitHub Actions

1. Dans ton dépôt GitHub, clique sur l'onglet **Actions**
2. Si demandé, clique sur **I understand my workflows, go ahead and enable them**

C'est tout ! Le scraper tournera automatiquement **chaque lundi à 8h** (heure de Paris).

---

### Étape 4 — Tester manuellement

Pour lancer le scraper tout de suite sans attendre lundi :

1. Va dans l'onglet **Actions** de ton dépôt GitHub
2. Clique sur **Scraper MaddyMoney hebdomadaire** dans la liste à gauche
3. Clique sur **Run workflow → Run workflow**
4. Attends quelques secondes, puis vérifie ta Google Sheet

---

## Lancer le scraper en local (optionnel)

```bash
# Installer les dépendances
pip install -r requirements.txt

# Sans Google Sheets (affiche les résultats dans le terminal)
python scraper.py

# Avec Google Sheets
GOOGLE_SHEETS_WEBHOOK_URL="https://script.google.com/..." python scraper.py
```

---

## Structure du projet

```
startup-croissance/
├── scraper.py                        # Script principal
├── requirements.txt                  # Dépendances Python
├── .github/
│   └── workflows/
│       └── weekly-scrape.yml         # Planification GitHub Actions
└── README.md
```

---

## Dépannage

| Problème | Solution |
|----------|----------|
| Le script tourne mais la sheet reste vide | Vérifie que l'URL du secret est correcte et que le déploiement Apps Script est bien "Tout le monde" |
| Erreur 403 sur Maddyness | Le site bloque temporairement ; réessaie dans quelques minutes via "Run workflow" |
| Le workflow ne se lance pas le lundi | GitHub Actions peut avoir jusqu'à 30 min de retard sur les tâches planifiées |
