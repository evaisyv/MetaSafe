MetaSafe / CYPstrate — Correctif de récupération des résultats NERDD

Problème : NERDD place les lignes de prédiction dans le champ JSON "data".
L'ancien connecteur ne cherchait que "results" et "entries", affichant un faux message d'attente.

CORRECTION : seul cypstrate_connector.py change. Aucun app.py, aucune interface, aucun autre modèle modifié.

Depuis le dossier VIDAL_MetaSafe_V5_4, deuxième terminal :

  cp cypstrate_connector.py cypstrate_connector_avant_correctif.py
  unzip -o ~/Downloads/MetaSafe_CYPstrate_correctif_resultats.zip -d .
  python -m unittest -v test_cypstrate_correctif.py

Si uvicorn tourne avec --reload, son serveur redémarre normalement automatiquement.
Dans la page MetaSafe déjà ouverte, cliquez sur « Vérifier ce calcul » sans la recharger :
l'identifiant du job existant sera réutilisé.

Pour vérifier directement l'ancien job caféine déjà connu :
  open 'http://127.0.0.1:8000/api/cypstrate/jobs/39304f14-d115-44e5-b593-90fc1c0c27de'

L'URL doit afficher resultats_disponibles: true et des prédictions si NERDD les fournit encore.
