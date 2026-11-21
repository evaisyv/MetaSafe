METASAFE — RCP AUTOMATIQUE ET SCORE CLINIQUE (prototype pédagogique)
==================================================================

PREREQUIS
- MetaSafe et "Score clinique raccordé" V2 déjà installés.
- Dans le dossier du projet : pharma_safety.py, scoring_securite_clinique.py,
  public/score_clinique_ui.js.
- Serveur Uvicorn actif avec accès Internet autorisé pour consulter les sources.

INSTALLATION SANS ÉCRASER LES AUTRES MODULES
  cd ~/Downloads/VIDAL_MetaSafe_V5_4
  source .venv/bin/activate
  unzip -o ~/Downloads/MetaSafe_RCP_Automatique_Score.zip -d .
  python installer_score_rcp_auto.py
  python -m unittest -v test_rcp_auto_score.py

Puis actualiser le navigateur Cmd+Shift+R (serveur uvicorn --reload
redémarré automatiquement si nécessaire).

CE QUI CHANGE
- Le panneau "Compléter manuellement le RCP" est remplacé par une récupération
  AUTOMATIQUE de RCP pour la molécule recherchée, depuis une API de réutilisation
  des données de la Base de données publique des médicaments (BDPM).
- Le modèle vérifie le nom et, si disponible, la composition active, refuse
  les associations de plusieurs substances, sélectionne un CIS, récupère son
  RCP 4.3 / 4.4 / 4.5 / 4.8, puis applique les règles du barème MetaSafe.
- Il affiche le nom du produit, CIS, date du RCP, lien BDPM et extraits.
- Si ChEMBL classait la fluoxétine "B" à tort mais un RCP correspondant
  exactement au nom est retrouvé, le score utilise la voie directe A.
- Si aucune source RCP directe exploitable : recherche automatique du RCP
  de l'analogue déclaré (au moins 70%), SANS confondre risque de l'analogue
  et de la molécule nouvelle. Scénario C : score impossible sans RCP direct.
- Les 25 points non couverts par les données directes (sélectivité/cible/ADMET)
  ne sont PAS considérés comme favorables ; la couverture est affichée.
- Un score ne s'affiche que si le moteur V2 valide les critères de couverture.

MISES EN GARDE ET LIMITES
- Cela utilise https://medicaments-api.giygas.dev, API PUBLIQUE TIERCE qui
  reprend les documents BDPM; ce n'est pas une API directement opérée par l'ANSM.
- La connexion en direct n'a pas pu être testée dans l'environnement de
  préparation : les tests automatisés simulent des réponses de l'API.
- L'extraction de la gravité d'un EI emploie un dictionnaire de conventions
  du projet, PAS une classification de gravité dans le RCP.
- Une fréquence d'effet indésirable est "indéterminée" si son rattachement
  au texte est incertain. L'extraction ne constitue pas une revue exhaustive.
- L'appariement DCI / RCP ne vérifie pas chimiquement le SMILES du produit.
  Vérifier l'identité pour les sels, métabolites, isomères et mélanges.
- Les interactions d'un RCP sont des associations POSSIBLES : ne pas en déduire
  une contre-indication applicable sans contexte clinique et ordonnance.
- AUCUN score n'est une probabilité de sécurité ou un avis thérapeutique.
- Si le RCP, son identité ou une rubrique ne peuvent être vérifiés, la
  composante reste NON ÉVALUÉE et le score peut rester non calculable.
- Les moteurs ADMET, CYP, GLORYx, SyGMa, Deep-PK et métabolites ne sont pas modifiés.

FICHIERS MODIFIÉS PAR L'INSTALLATEUR
  pharma_safety.py (ajout de la route /score-automatique-rcp)
  pharma_safety_auto_rcp.py (nouveau)
  public/score_clinique_ui.js (retrait de la saisie manuelle obligatoire)
Une sauvegarde horodatée est générée AVANT la modification.

Pour vérifier l'API depuis le Mac, sans modifier le site :
  curl -I https://medicaments-api.giygas.dev/

DOCUMENTATION SOURCE
  https://www.data.gouv.fr/dataservices/api-medicaments-fr
  https://base-donnees-publique.medicaments.gouv.fr/
