# MetaSafe — démonstration ponctuelle avec GitHub Codespaces

Ce dossier est une **préparation**, pas une application déjà hébergée. Le lien ne
sera disponible qu'après installation et validation des modèles dans Codespaces.

## 1. Importer le dossier dans un dépôt GitHub privé

Créer un dépôt **Private** sur GitHub. Décompresser l'archive de ce pack sur
un ordinateur puis publier les fichiers de ce dossier via GitHub Desktop.
Ne pas publier le ZIP original de 80 Mo : il contenait un environnement `.venv`
qui ne doit pas être transféré dans le dépôt.

Vérifier que les fichiers `.env`, clés API, données patient, caches et identifiants
ne sont jamais ajoutés au dépôt, même privé.

## 2. Créer un Codespace

Dans le dépôt GitHub, ouvrir **Code > Codespaces > Create codespace**.
Si une machine avec davantage de mémoire est disponible dans le quota gratuit,
la choisir : les modèles scientifiques peuvent être volumineux.

Codespaces exécutera `.devcontainer/setup.sh` pour installer le projet et les
modèles. Certaines dépendances peuvent échouer selon la mémoire, le stockage,
les versions Python et les ressources du serveur. Consulter les erreurs avant
de poursuivre. Les requêtes externes ne sont pas garanties.

## 3. Vérifier puis lancer MetaSafe

Dans le terminal du Codespace :

```bash
python3 .devcontainer/check_ready.py
python3 -m unittest discover -s tests -v
python3 -m uvicorn app:app --host 0.0.0.0 --port 8000 --limit-concurrency 4
```

Effectuer aussi des analyses complètes avec des exemples représentatifs
(molécule connue, analogie, molécule expérimentale, métabolites, OCR).
Un import Python réussi ne prouve **pas** que les modèles calculent correctement.

## 4. Partager le lien temporaire

Après validation, ouvrir l'onglet **Ports**, choisir le port `8000`, et passer
sa visibilité de **Private** à **Public**. Copier l'URL de ce port.
Les visiteurs n'ont pas besoin d'installer l'application.

Le lien fonctionne seulement tant que le Codespace est démarré. Le Codespace
suspend son fonctionnement après une période d'inactivité ; cela convient à une
démonstration ponctuelle, pas à une publication permanente.

## Précautions

- Ne pas utiliser de structures confidentielles ou de données patient.
- L'application de recherche n'est pas destinée aux décisions cliniques.
- Une URL publique permet à quiconque la connaît de solliciter des calculs ;
  tester les limites de charge et contrôler le quota Codespaces.
- ADMET-AI, SyGMa et DECIMER sont des dépendances locales à installer.
- Deep-PK, GLORYx, ChEMBL et les autres services externes peuvent être ralentis,
  indisponibles ou soumis à des limites indépendamment de Codespaces.
- Si un module échoue, corriger la dépendance avant de présenter MetaSafe comme
  intégralement fonctionnel. Aucun modèle n'est remplacé par une simulation.
