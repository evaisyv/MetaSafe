MetaSafe — Correctif Deep-PK, gestion des jobs / cache (16 novembre 2026)

Contenu du ZIP
- extra_models.py : reprise des jobs existants, statut en cours, cache des prédictions terminées.
- fusion_api.py : distingue pending (calcul en cours) et error (vraie erreur).
- test_deeppk_correctif.py : 8 tests sans requête réseau.

Installation depuis le DEUXIEME terminal du Mac (pas celui du serveur) :

  cd ~/Downloads/VIDAL_MetaSafe_V5_4
  source .venv/bin/activate
  mkdir -p sauvegarde_avant_correctif_deeppk
  cp -p extra_models.py fusion_api.py sauvegarde_avant_correctif_deeppk/
  unzip -o ~/Downloads/MetaSafe_DeepPK_Correctif_Jobs.zip -d .
  python -m unittest -v test_deeppk_correctif.py
  python -m py_compile extra_models.py fusion_api.py

Puis rafraichir MetaSafe (Cmd + Shift + R). Si Uvicorn n'est pas en --reload,
redemarrer le serveur. Dans la section ADMET, le bouton « Reessayer Deep-PK »
interroge de nouveau le MEME job si sa soumission est encore enregistree.

Ne supprimez pas .deeppk_jobs.json : il contient les identifiants des calculs actifs.
Ne partagez pas .deeppk_results.json ou .deeppk_jobs.json avec un tiers sans raison.

Changements :
- Période de réutilisation d'un job : 7 jours au lieu de 48 h.
- Deep-PK « running » donne status=pending et job_id, PAS status=error.
- Un calcul arrive à expiration de l'attente locale : il reste disponible au prochain clic.
- Cache local des prédictions réussies pendant 7 jours dans .deeppk_results.json
  (clés SHA-256 du SMILES, sans stocker le SMILES lui-même).
- Attente courte par essai, DEEP_PK_WAIT_SECONDS=12 par défaut, plafonnée à 25.
- Aucune prédiction fictive ni gravité clinique n'est calculée.

Limite : ce correctif ne peut pas accélérer un service Deep-PK distant ni réparer
une panne de ce service. Le bouton de réessai vérifie le résultat quand il existe.
Les nouvelles prédictions et la compatibilité des endpoints doivent encore être
validées sur votre Mac, car les tests ci-joints simulent l'API et ne font pas
appel au serveur externe.
