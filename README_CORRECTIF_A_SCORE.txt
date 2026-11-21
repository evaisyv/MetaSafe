MetaSafe — correctif ciblé des scénarios et du score clinique (v4)
==============================================================

Objectif
--------
Un médicament dont un RCP français de la substance recherchée est retrouvé
est évalué en scénario A CLINIQUE, même si ChEMBL n'a pas de mécanisme curaté.
La classification initiale ChEMBL peut être B/C avant la recherche RCP ; le
bandeau est corrigé à la réception du RCP. Les analogues ChEMBL restent
expérimentaux et ne deviennent pas des comparateurs directs sans vérification.

Le score clinique V2 est enrichi sans changer ses poids :
- 35 points effets indésirables RCP
- 20 points précautions RCP
- 20 points interactions RCP/DDInter
- 10 points risque de classe si explicitement documenté en RCP §4.4 et
  mécanisme pharmacologique lisible en §5.1
- 10 points sélectivité seulement si une activité sur cible et au moins
  trois off-targets humains comparables sont mesurés DANS LE MÊME ESSAI
- 5 points toxicité prédite : au moins deux endpoints de classification
  adverse hERG/AMES/DILI/ClinTox/Carcinogens de l'ADMET-AI du rapport MetaSafe
  déjà calculé et conservé dans le cache serveur (pas une nouvelle simulation).

L'application précise pourquoi une composante reste non évaluée. L'absence
n'est jamais transformée en risque = 0. Le seuil B à >=70 % ne change pas.
Le score est un indice de projet, pas une mesure validée de sécurité clinique.

Installation
------------
1. Mettre ce ZIP dans Téléchargements (aucune extraction manuelle requise).
2. Dans un DEUXIÈME terminal :
   cd ~/Downloads/VIDAL_MetaSafe_V5_4
   source .venv/bin/activate
   unzip -o ~/Downloads/MetaSafe_Correctif_Scenarios_A_Score_Composantes.zip -d .
   python installer_scenarios_score_v4.py
   python -m unittest -v test_scenarios_score_v4.py
3. Redémarrer Uvicorn seulement si --reload est désactivé.
4. Dans le navigateur : Cmd+Shift+R, puis tester une DCI connue.

Compatibilité
-------------
L'installateur exige les versions précédemment fournies de :
- pharma_safety.py contenant le score clinique et l'addon RCP automatique;
- pharma_safety_auto_rcp.py version robuste;
- public/score_clinique_ui.js version automatique;
- scoring_securite_clinique.py.

Il crée un dossier 'sauvegarde_avant_score_v4_...' et bloque sans rien
modifier si les fichiers ne correspondent pas aux versions attendues.
Il n'efface aucun job, cache ni modèle ADMET/Deep-PK, métabolisme ou DDInter.

Limites et vérification
----------------------
- Un RCP non retrouvé ou non vérifiable ne suffit pas à prouver A.
- La recherche ChEMBL peut proposer des analogues avant la confirmation du RCP;
  ces analogues ne sont pas automatiquement de même mécanisme.
- Les sorties ADMET-AI utilisées sont des prédictions (5 points), pas des
  effets indésirables cliniques prouvés.
- L'affichage peut indiquer « Non évalué » pour la sélectivité s'il manque des
  essais strictement comparables, même si des IC50 hétérogènes existent.
- Le diagnostic peut indiquer absence de RCP §5.1 lisible ou d'effet de classe
  explicite en 4.4. On n'impute alors pas de points.
- Les tests sont simulés ; vérifier le fonctionnement avec les API réelles
  sur le Mac. La documentation et le barème sont des conventions universitaires.
