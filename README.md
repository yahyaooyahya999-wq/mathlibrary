# Math Tutor Lycée (local)

Bibliothèque locale de cours, exercices et contrôles, organisée par niveau
(Tronc Commun, 1ère Bac, 2ème Bac) puis par type de ressource.

## Démarrer

Double-cliquez sur `Start.bat`, puis ouvrez `http://127.0.0.1:8765/`.

## Ajouter des documents

- Déposez un PDF dans `Documents\MathLibrary\<Matière>\<Catégorie>\<Chapitre>\`.
  Il est indexé automatiquement (analyse au démarrage + surveillance en continu).
- Depuis `#/admin`, déposez un DOCX : il est converti en PDF avec LibreOffice
  si disponible, sinon avec le moteur intégré, puis publié dans la bibliothèque.
- Les niveaux sont déduits des chemins ou enregistrés lors de l’envoi DOCX.
  Les documents existants restent dans `Tronc Commun` par défaut.

## Parties conservées

- `sync/` : agent de synchronisation automatique (dossiers + DOCX).
- `cloud/` : backend DOCX (conversion, stockage, tâches et reprises).
- `shared/` : contrat de classification des chemins.
- `mathlibrary.db` : base des documents.
- `deploy/` : configuration conservée pour une publication ultérieure.

Aucune publication en ligne n’est effectuée tant qu’elle n’est pas demandée.
