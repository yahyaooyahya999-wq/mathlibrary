# Déploiement public de MathLibrary

## Déploiement actuel (Railway — sans carte bancaire)

Le site est publié sur :

**https://mathlibrary-web-production.up.railway.app**

- Offre Railway Free/Trial utilisée, sans carte bancaire.
- Variables d'environnement dans le projet Railway `mathlibrary` (service
  `mathlibrary-web`) : `ENV`, `PUBLIC_URL`, `BEHIND_PROXY`, `WEB_CONCURRENCY`,
  `SECRET_KEY`, `SYNC_TOKEN`, `ADMIN_PASSWORD_HASH`, `DATABASE_URL` (Neon),
  `STORAGE_BACKEND=db`, `MAX_UPLOAD_MB`.
- Les PDF et les DOCX sources sont stockés dans PostgreSQL/Neon, pas sur le PC.
- Administration : `https://mathlibrary-web-production.up.railway.app/#/admin`.
- L'agent Windows lit `sync/sync_config.json` (api_base = URL ci-dessus) et
  publie les changements de `Documents\MathLibrary`.
- Redéploiement depuis le PC :

```powershell
railway up --detach --service mathlibrary-web
```

> Le guide VPS ci-dessous reste une alternative autohébergée ; il n'est pas
> nécessaire pour le site actuel.

---

Ce guide publie la bibliothèque sur Internet via un **serveur Linux** (VPS),
avec **HTTPS automatique**, une **administration protégée par mot de passe** et
une **synchronisation automatique** depuis les dossiers Windows.

```
PC Windows (dossiers PDF)            Serveur public (VPS)
┌──────────────────────┐            ┌──────────────────────────────┐
│ Documents\MathLibrary│            │ Caddy (HTTPS 443)            │
│   Matière/Catégorie/ │  HTTPS     │   └── app Flask (gunicorn)  │
│   Chapitre/*.pdf     │ ─────────► │         ├── PostgreSQL       │
│                      │  SYNC_TOKEN│         └── PDFs (volume)    │
│ Agent de synchro     │            │ Site public + /#/admin       │
└──────────────────────┘            └──────────────────────────────┘
```

- Les visiteurs n'ont **aucun compte** : lecture, recherche, visionnage et
  téléchargement des PDF.
- Le PC n'est **jamais exposé** : il se connecte vers le serveur, jamais
  l'inverse. Le site reste en ligne même PC éteint.
- L'administration (`https://votre-domaine/#/admin`) est protégée par mot de
  passe, avec limitation des tentatives et cookies sécurisés.
- Les PDF sont stockés **hors racine web** et servis uniquement par
  l'application (pas d'URL directe vers un fichier).

---

## 1. Ce qu'il faut

| Élément | Recommandation |
|---|---|
| VPS | 2 vCPU / 2 Go RAM / 40 Go SSD (Hetzner, OVH, Hostinger, Contabo…) |
| Système | Ubuntu 22.04 ou 24.04 |
| Domaine | un sous-domaine suffit, ex. `library.mondomaine.com` |
| Accès | SSH root ou utilisateur sudo |
| Local | Python 3.11+ (déjà installé pour MathLibrary) |

Coût indicatif : 5–7 €/mois (VPS) + ~10 €/an (domaine, souvent déjà possédé).

---

## 2. DNS (avant tout)

Chez le registrar du domaine, créez un enregistrement **A** :

```
library.mondomaine.com  →  IP_DU_VPS
```

Attendez la propagation (`nslookup library.mondomaine.com` doit renvoyer l'IP).

---

## 3. Préparer le VPS

Connectez-vous en SSH :

```bash
ssh root@IP_DU_VPS
```

Installez Docker + le plugin compose :

```bash
apt update && apt upgrade -y
curl -fsSL https://get.docker.com | sh
apt install -y ufw
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable
```

Créez un utilisateur dédié (recommandé) :

```bash
adduser --disabled-password --gecos "" mathlibrary
usermod -aG docker mathlibrary
su - mathlibrary
```

---

## 4. Envoyer l'application sur le serveur

Depuis le PC Windows, dans `C:\Users\yahya\Documents\site web` :

```powershell
# Archive sans les données locales ni les secrets
Compress-Archive -Path app,cloud,shared,static,deploy,requirements.txt,Procfile `
  -DestinationPath mathlibrary.zip -Force
scp mathlibrary.zip mathlibrary@IP_DU_VPS:/home/mathlibrary/
```

Sur le serveur :

```bash
cd ~
mkdir -p mathlibrary && cd mathlibrary
unzip ~/mathlibrary.zip
ls   # app cloud shared static deploy requirements.txt
```

> `app/` n'est pas utilisé par le serveur (site public uniquement) mais peut
> rester dans l'archive. `deploy/` contient Dockerfile, compose et Caddyfile.

---

## 5. Générer les secrets

Sur le serveur, Python est disponible dans l'image Docker mais pas forcément
sur l'hôte. Deux options.

**Option A (recommandée) : générer les secrets sur le PC Windows**, puis
envoyer le fichier :

```powershell
py -3 -m cloud.manage init-env --domain library.mondomaine.com --email vous@example.com
# Affiche le mot de passe admin et le SYNC_TOKEN : NOTEZ-LES.
scp deploy\.env mathlibrary@IP_DU_VPS:/home/mathlibrary/mathlibrary/deploy/.env
```

**Option B : sur le serveur**, avec Python installé (`apt install -y python3-venv`) :

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install Flask SQLAlchemy
python -m cloud.manage init-env --domain library.mondomaine.com --email vous@example.com
deactivate
```

Le fichier `deploy/.env` contient `SECRET_KEY`, `ADMIN_PASSWORD_HASH`,
`SYNC_TOKEN`, `POSTGRES_PASSWORD`. **Ne le commitez jamais, ne le partagez
jamais.** Sauvegardez-le dans un gestionnaire de mots de passe.

> `init-env` écrit automatiquement les `$` doublés (`$$`) : Docker Compose
> interprète les `$` dans les fichiers `.env` et corromprait sinon le hash du
> mot de passe. Si vous collez une empreinte générée par `hash-password` à la
> main dans `deploy/.env`, doublez vous aussi chaque `$`.
>
> Les URL PostgreSQL `postgres://` ou `postgresql://` fournies par un
> hébergeur sont converties automatiquement vers le pilote `psycopg` installé.

---

## 6. Démarrer le site

```bash
cd ~/mathlibrary
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```

Vérifications :

```bash
docker compose -f deploy/docker-compose.yml ps
docker compose -f deploy/docker-compose.yml logs -f web
curl -fsS https://library.mondomaine.com/api/health
```

Le premier démarrage demande 1–2 minutes (installation des dépendances,
certificat HTTPS). Caddy obtient le certificat Let's Encrypt automatiquement.

Ouvrez ensuite :

- Site public : `https://library.mondomaine.com`
- Administration : `https://library.mondomaine.com/#/admin`

Au premier lancement la bibliothèque est vide : c'est normal, l'agent Windows
va la remplir.

---

## 7. Configurer l'agent de synchronisation (Windows)

1. Vérifiez que `sync\sync_config.json` existe. Sinon :

   ```powershell
   py -3 -m sync.main init-config
   ```

2. Éditez `sync\sync_config.json` :

   ```json
   {
     "api_base": "https://library.mondomaine.com",
     "token": "LE_SYNC_TOKEN_AFFICHE_A_L_ETAPE_5",
     "library_root": "C:\\Users\\yahya\\Documents\\MathLibrary",
     "interval_seconds": 15,
     "max_file_mb": 60,
     "allow_mass_delete": false
   }
   ```

3. Testez :

   ```powershell
   py -3 -m sync.main check
   py -3 -m sync.main once
   ```

   Sortie attendue : `Connexion OK` puis `Terminé : +N ...`.

4. Démarrage automatique permanent (sans fenêtre, relancé à chaque session) :

   ```powershell
   .\Install-Sync-AutoStart.bat
   ```

5. Statut à tout moment : `.\Sync-Status.bat` ou `sync\status.json`.

La synchronisation est immédiate (watchdog) et vérifiée toutes les 15 s :
ajout, renommage, déplacement, remplacement et suppression de PDF sont
répercutés automatiquement, sans doublon.

---

## 8. Vérifier de bout en bout

1. Copiez un PDF dans
   `Documents\MathLibrary\Mathematics\Cours\Polynômes\test.pdf`.
2. Attendez ~5–20 s : il apparaît sur le site (section Mathématiques).
3. Renommez-le : le document garde le même identifiant et le même lien.
4. Supprimez-le : il disparaît du site.
5. Déplacez-le vers un autre chapitre : il change de chapitre, sans doublon.
6. Coupez Internet 2 minutes : les changements sont rejoués au retour
   (file d'attente avec temporisation).
7. Ouvrez `/#/admin` en navigation privée : mot de passe demandé ; 8 mauvais
   essais bloquent 15 minutes.

---

## 9. Sauvegardes

Tout est dans deux volumes Docker : `db-data` (PostgreSQL) et `pdf-data`.

```bash
# Sauvegarde complète (base + PDFs)
docker run --rm \
  -v mathlibrary_db-data:/db:ro -v mathlibrary_pdf-data:/pdfs:ro \
  -v "$PWD/backups:/backup" alpine \
  sh -c 'tar czf /backup/mathlibrary-$(date +%F).tar.gz -C / db pdfs'

# Base seule (format SQL)
docker compose -f deploy/docker-compose.yml exec -T db \
  pg_dump -U mathlibrary mathlibrary > backups/db-$(date +%F).sql
```

Copiez régulièrement `backups/` hors du VPS (OneDrive, autre machine…).
Les PDF d'origine restent de toute façon sur le PC Windows.

Restauration base + PDFs : arrêtez la stack, restaurez les volumes, relancez,
puis `py -3 -m sync.main once` sur Windows pour recaler l'index.

---

## 10. Mises à jour

```bash
cd ~/mathlibrary
# remplacer les fichiers (nouvelle archive), puis :
docker compose -f deploy/docker-compose.yml up -d --build
```

Les volumes et la base sont conservés.

---

## 11. Alternative sans VPS : Render (formule gratuite 0 $)

`deploy/render.yaml` décrit un déploiement Render **gratuit** : l'instance web
n'a pas de disque persistant, donc :

- les **PDF** vont dans un bucket **Cloudflare R2 privé** (10 Go gratuits) ;
- les **métadonnées** vont dans **PostgreSQL Neon** (offre gratuite sans
  expiration).

Ordre conseillé : base Neon → bucket R2 → GitHub → Render.

### 11.1 Base PostgreSQL Neon

1. Créez un compte sur <https://neon.tech> (connexion GitHub possible).
2. **Create project** → région proche (ex. `eu-central-1`), PostgreSQL 16.
3. Copiez la chaîne **Connection string** (mode « Session » ou directe),
   elle ressemble à :
   `postgresql://user:pass@ep-xxx.eu-central-1.aws.neon.tech/neondb?sslmode=require`
4. Collez-la dans `RENDER-SECRETS.txt` (variable `DATABASE_URL`).

### 11.2 Bucket Cloudflare R2

1. Créez un compte <https://dash.cloudflare.com> → **R2**.
2. **Create bucket** → nom `mathlibrary` → laissez **privé**.
3. **Manage R2 API Tokens** → **Create API token** → permission
   **Object Read & Write**, limité à ce bucket.
4. Notez :
   - `S3_ENDPOINT` = `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`
   - `S3_ACCESS_KEY_ID` et `S3_SECRET_ACCESS_KEY`
5. Renseignez-les dans `RENDER-SECRETS.txt`. Ne rendez jamais le bucket public.

### 11.3 GitHub (dépôt privé)

Le dépôt doit contenir le projet sans secrets. Depuis Windows :

```powershell
.\tools\git\cmd\git.exe init
.\tools\git\cmd\git.exe add -A
.\tools\git\cmd\git.exe commit -m "MathLibrary public site"
```

Puis, avec GitHub CLI (`gh auth login`), créez le dépôt privé et poussez :

```powershell
gh repo create mathlibrary --private --source . --remote origin --push
```

> `.gitignore` exclut `deploy/.env`, `sync/sync_config.json`, `*.db`,
> `RENDER-SECRETS.txt` et les binaires de `tools/`.

`.dockerignore` exclut aussi `tools/`, `app/`, `sync/` et `tests/` de l'image
de production pour accélérer le build.

### 11.4 Déploiement Render

1. <https://render.com> → **Get Started** → connexion **GitHub**.
2. **New → Blueprint** → sélectionnez le dépôt `mathlibrary`.
3. Render lit `deploy/render.yaml` et demande les variables `sync: false` :
   - `ADMIN_PASSWORD_HASH` : voir `RENDER-SECRETS.txt` ;
   - `DATABASE_URL` : URL Neon ;
   - `S3_BUCKET`, `S3_ENDPOINT`, `S3_ACCESS_KEY_ID`,
     `S3_SECRET_ACCESS_KEY` : valeurs R2.
4. **Apply** → attendez le build (5–10 min).
5. Render fournit `https://mathlibrary-xxxx.onrender.com`. Le site détecte
   automatiquement cette URL (`RENDER_EXTERNAL_URL`).
6. Dans **Environment**, récupérez `SYNC_TOKEN` (généré par Render) et mettez-le
   dans `sync/sync_config.json`, avec `api_base` = URL Render.
7. Sur Windows : `py -3 -m sync.main check`, puis `.\Install-Sync-AutoStart.bat`.

### 11.5 Limites de l'offre gratuite

- L'instance web gratuite **s'endort après 15 min sans requête** (réveil ~30 s).
  L'agent de synchronisation la garde éveillée s'il tourne régulièrement.
  Sinon, augmentez `interval_seconds` (ex. 300) : le site se réveille à la
  première visite, avec un court délai.
- 750 heures d'instance par mois : suffisant pour un seul service.
- R2 : 10 Go de stockage et trafic sortant gratuit.
- Neon : offre gratuite suffisante pour une bibliothèque de plusieurs milliers
  de documents (métadonnées uniquement).
- Pour une disponibilité immédiate et un domaine personnalisé, passez Render en
  plan **Starter** + disque, ou utilisez la formule VPS (sections 1 à 10).

Railway/Fly.io fonctionnent de la même façon (`Procfile` fourni + PostgreSQL
managé + stockage S3).

---

## 12. Sécurité — liste de contrôle

- [ ] `deploy/.env` et `sync/sync_config.json` jamais commités/partagés.
- [ ] `SECRET_KEY`, `SYNC_TOKEN`, `POSTGRES_PASSWORD` uniques et longs.
- [ ] Mot de passe admin ≥ 16 caractères, différent de tout autre service.
- [ ] `PUBLIC_URL` en `https://`, `SESSION_COOKIE_SECURE=1`.
- [ ] Pare-feu : seuls 22, 80, 443 ouverts.
- [ ] Mises à jour : `apt upgrade` + `docker compose pull` réguliers.
- [ ] Sauvegardes testées (restauration comprise).
- [ ] Le jeton de synchronisation peut être remplacé à tout moment :
      nouveau `SYNC_TOKEN` dans `.env`, `docker compose up -d`, puis mise à jour
      de `sync_config.json`.

---

## 13. Dépannage

| Symptôme | Cause probable / solution |
|---|---|
| `502` via le domaine | `docker compose logs web` ; vérifier `TRUSTED_HOSTS`. |
| Pas de certificat HTTPS | DNS pas propagé, ports 80/443 fermés, `DOMAIN` incorrect. |
| `Configuration invalide` au démarrage | `.env` incomplet : `py -3 -m cloud.manage check`. |
| `Connexion OK` absent côté agent | URL/token erronés, site hors ligne, proxy d'entreprise. |
| Rien ne se publie | `sync\status.json` : `last_error` ; PDF hors structure ou > 60 Mo. |
| Suppressions bloquées | Protection anti-suppression massive : corriger le dossier, ou `allow_mass_delete: true` ponctuellement. |
| Document introuvable côté public | Le fichier a été supprimé localement : il sera retiré du site. |
| Trop de tentatives admin | Attendre 15 minutes ou redémarrer `web` (compteur en mémoire). |

Journaux utiles :

```bash
docker compose -f deploy/docker-compose.yml logs -f web
docker compose -f deploy/docker-compose.yml logs -f caddy
docker compose -f deploy/docker-compose.yml exec web python -m cloud.manage stats
```
