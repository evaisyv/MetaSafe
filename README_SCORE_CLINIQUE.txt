METASAFE — CORRECTIF AFFICHAGE ET CALCUL DU SCORE CLINIQUE
=========================================================

CETTE VERSION REPARE LE RACCORDEMENT :
- Le bloc "Non calculable" et son ancien barème 40/25/35 sont remplacés
  par l'index académique V2 (35/20/20/10/10/5).
- Les signaux DDInter recensés sont utilisés comme risque de DDI (au sens DDInter),
  pas comme contre-indications françaises ni comme interactions présentes chez un patient.
- Les retraits/boxed warnings explicitement annotés dans ChEMBL peuvent être pris
  en compte ; aucune absence d'alerte n'est assimilée à de l'innocuité.
- Formulaire "Compléter la revue clinique du RCP" : permet de saisir, après
  lecture d'une source, un événement indésirable + gravité + fréquence,
  une précaution/CI et une interaction documentée.
- Le moteur donne un SCORE de SECURITE sur 100 seulement si les preuves qualifiées
  atteignent 70 points de couverture au total, 55 points cliniques et un EI documenté.
  Sinon il indique la couverture et les critères manquants, sans inventer le score.
- En cas d'analogie (B), le score porte sur des données de l'analogue et
  reste EXTRAPOLÉ. Le scénario C n'a pas de score moléculaire automatique.
- Les principaux métabolites sont affichés séparément ; la toxicité prédite brute
  d'un métabolite n'entre pas dans l'indice clinique faute de preuve d'exposition.

INSTALLATION (Mac, depuis le DEUXIEME terminal)
1. Déposer MetaSafe_Score_Clinique_Raccorde.zip dans Téléchargements.
2. Ouvrir Terminal et coller :
   cd ~/Downloads/VIDAL_MetaSafe_V5_4
   source .venv/bin/activate
   unzip -o ~/Downloads/MetaSafe_Score_Clinique_Raccorde.zip -d .
   python installer_score_clinique.py
   python -m unittest -v test_score_clinique_integration.py test_scoring_securite_clinique.py
3. Recharger le navigateur avec Cmd + Shift + R. Si nécessaire relancer Uvicorn.
4. Dans Sécurité & analogues, attendre ChEMBL puis ouvrir la revue clinique.
   Saisir uniquement des données vérifiées dans le RCP ET son lien HTTPS.

IMPORTANT
- Le script sauvegarde pharma_safety.py, public/pharma_safety_ui.js
  et public/index.html avant de modifier les trois fichiers.
- Il ne remplace pas app.py, DDInter, Deep-PK, SyGMa, BioTransformer, GLORYx,
  ADMET-AI, ni les données des métabolites.
- Il échoue sans modifier le site si les points d'insertion attendus sont absents.
- La saisie manuelle n'est pas vérifiée automatiquement par MetaSafe. Ne pas
  utiliser cet indice pédagogique pour des décisions thérapeutiques.
- Le calcul n'est PAS encore une extraction automatique exhaustive du RCP.
