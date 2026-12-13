# MathLibrary

Bibliothèque pédagogique en PDF pour le **Tronc Commun Scientifique**
marocain : 8 matières, catégories (Cours, Exercices, Séries, Contrôles,
Corrections) et chapitres.

Le projet contient deux modes :

| Mode | Usage | Lancement |
|---|---|---|
| **Local / LAN** | Consultation sur le PC ou le réseau domestique (iPad, téléphone) | `Start.bat` |
| **Public (cloud)** | Site accessible par tous, avec HTTPS, administration protégée et synchronisation automatique depuis le PC | voir [`DEPLOY.md`](DEPLOY.md) |

## Fonctionnement

```
Documents\MathLibrary\<Matière>\<Catégorie>\<Chapitre>\<fichier>.pdf
```

- L'agent Windows surveille ce dossier et publie chaque PDF sur le serveur
  (ajout, renommage, déplacement, remplacement, suppression).
- Les visiteurs n'ont pas de compte : lecture, recherche, visionnage et
  téléchargement libres.
- Seul le propriétaire accède à `/#/admin` (mot de passe + cookie signé).
- Le PC n'est jamais exposé : il se connecte vers le serveur, jamais l'inverse.
  Le site reste en ligne même PC éteint.

## Structure

| Dossier | Rôle |
|---|---|
| `app/` | Serveur local (bibliothèque, veille, administration) |
| `cloud/` | Site public Flask : API publique, auth admin, API de synchronisation, stockage local ou S3, PostgreSQL/SQLite |
| `sync/` | Agent Windows de synchronisation (watchdog + file de reprise) |
| `shared/curriculum.py` | Source unique des matières/catégories et règles de classement |
| `static/` | Interface web (SPA + PDF.js), partagée par les deux modes |
| `deploy/` | Dockerfile, compose (web + PostgreSQL + Caddy HTTPS), Render |
| `tools/` | Scripts d'installation/désinstallation du démarrage automatique |
| `tests/` | Tests de bout en bout (API cloud + agent de synchronisation) |

## Commandes utiles

```powershell
# Local
.\Start.bat                  # démarrer la bibliothèque locale
.\Stop-MathLibrary.bat       # arrêter

# Synchronisation vers le site public
py -3 -m sync.main check     # tester la connexion
py -3 -m sync.main once      # une synchronisation immédiate
.\Install-Sync-AutoStart.bat  # démarrage automatique permanent
.\Sync-Status.bat            # état et journal

# Serveur
py -3 -m cloud.manage init-env --domain library.example.com --email vous@example.com
py -3 -m cloud.manage check
py -3 -m cloud.manage stats

# Tests
py -3 -m unittest discover -s tests -v
```

## Sécurité

- Secrets uniquement dans `deploy/.env` et `sync/sync_config.json` (ignorés par
  Git, jamais dans l'archive du site).
- Mots de passe hachés, sessions HttpOnly/SameSite, limitation des tentatives,
  vérification d'origine, en-têtes CSP, PDF servis hors racine web.
- Protection anti-suppression massive côté agent.
- Détails et liste de contrôle : [`DEPLOY.md`](DEPLOY.md).
