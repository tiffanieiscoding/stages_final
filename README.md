# Veille des stages CIB à Paris (césure, juillet 2027)

Surveille 13 banques toutes les heures et envoie les nouvelles offres sur Discord.

- 🎯 la fiche indique un début en juillet 2027 ou au S2 2027
- 🔎 la date n'est pas précisée : à vérifier sur la fiche

## Installation sur GitHub

1. **Discord** : Paramètres du salon > Intégrations > Webhooks > Nouveau webhook, puis copier l'URL.
2. **Dépôt** : créer un dépôt GitHub et y pousser ce dossier, `.github` compris.
3. **Secret** : Settings > Secrets and variables > Actions > New repository secret,
   nom `DISCORD_WEBHOOK_URL`, valeur = l'URL copiée. Ne jamais la mettre dans un fichier.
4. **Test** : onglet Actions > Veille stages CIB > Run workflow > `test-discord`.
5. **Diagnostic** : relancer avec `doctor`. Le résumé de l'exécution affiche l'état de chaque source.
6. **Lancement** : relancer avec `run`. Ensuite, tout est automatique.

**Dépôt public ou privé ?** Actions est gratuit sans limite de minutes sur un dépôt public.
Un dépôt privé gratuit a un quota mensuel (2 000 minutes) qu'un passage horaire peut dépasser :
dans ce cas, mettre `cron: "17 */3 * * *"`. Un dépôt public montre vos critères et les offres
trouvées, mais pas le webhook.

## En local

    python -m venv .venv && source .venv/bin/activate     # Windows : .venv\Scripts\activate
    pip install -r requirements-dev.txt && python -m playwright install chromium
    python -m cibwatch doctor                  # état de chaque source, écrit doctor-report.md
    python -m cibwatch run --dry-run           # affiche sans envoyer ni enregistrer
    python -m cibwatch run --bank lazard       # une seule banque
    python -m pytest

## Réparer une source

`doctor` indique pour chaque source en échec l'ATS repéré, des liens de la page et les XHR JSON.
Corriger ensuite `urls`, `link` ou les paramètres Workday (`host`, `tenant`, `site`) dans
`config/banks.yaml`. Une adresse Workday se lit ainsi :
`https://<tenant>.<wdN>.myworkdayjobs.com/<site>`.

## Régler les filtres (`config/filters.yaml`)

- N'accepter que juillet : `start.months: [7]`
- Ignorer les offres sans date : `start.alert_when_unknown: false`
- Ajouter un métier : une ligne dans `domain.include`

Les offres rejetées sont réévaluées dès que ce fichier change. Le motif de chaque rejet est dans
`data/offers.json` ; les offres écartées dès la liste (autre pays, VIE, CDI...) n'y figurent pas.

## Fonctionnement

| Fichier | Rôle |
|---|---|
| `config/banks.yaml` | Une configuration par banque, avec sources de secours |
| `cibwatch/scrapers/` | Moteurs : `workday` (API JSON), `html`, `browser` (Playwright), `sitemap` |
| `cibwatch/filters.py`, `text.py` | Filtrage, dates et durées en français et en anglais |
| `cibwatch/store.py` | Base JSON versionnée, déduplication |
| `cibwatch/notify.py` | Embeds Discord, limites de débit, renvoi en cas d'échec |
| `cibwatch/runner.py` | Orchestration, isolation des pannes |
| `cibwatch/doctor.py` | Diagnostic des sources |

Une banque muette trois fois de suite déclenche une alerte technique, puis une autre à son retour.
Le bot espace ses requêtes et ne contourne ni captcha ni blocage. Si une banque refuse les serveurs
de GitHub, essayer en local ou activer l'alerte e-mail de son site carrière. Vérifier aussi les
conditions d'utilisation des portails.
