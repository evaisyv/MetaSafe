MetaSafe — Lire les métabolites et comprendre les blocages du score
==================================================================

Ce patch est un correctif d'affichage : il ne modifie aucun modèle, aucune
prédiction, aucun barème et aucune donnée clinique.

METABOLITES
-----------
Les 5 endpoints courants ADMET-AI sont expliqués en français :
  AMES : mutagénicité
  Carcinogens_Lagunin : cancérogénicité expérimentale
  ClinTox : classe adverse ClinTox
  DILI : atteinte hépatique médicamenteuse
  hERG : blocage du canal hERG (signal cardiaque)

Affichage : score brut entre 0 et 1, statut du classifieur à un seuil de
présentation de 0,50, alerte pour les résultats proches du seuil et limites.
Le seuil 0,50 n'est PAS un seuil clinique validé.

Les indices SyGMa sont explicitement marqués comme indices de classement
de métabolites candidats, sans lien direct avec leur abondance, leur taux
de formation ou leur toxicité clinique.

SCORE /100
----------
Lorsque le score ne peut pas être affiché, une boîte indique :
  - couverture totale obtenue et seuil de 70 points ;
  - couverture clinique obtenue et seuil de 55 points ;
  - présence ou absence d'un effet indésirable qualifié ;
  - motifs de non-évaluation des critères, si les sources les fournissent.

Une note n'est jamais forcée en l'absence de preuves suffisantes.
Ce correctif NE REPARE PAS une source RCP ou une API distante indisponible.

INSTALLATION (MAC)
------------------
1. Télécharger le ZIP et le décompresser dans Téléchargements, ou copier
   directement ses trois fichiers à la racine de VIDAL_MetaSafe_V5_4.
2. Dans Terminal :

   cd ~/Downloads/VIDAL_MetaSafe_V5_4
   python3 installer_metabolites_score_clairs.py

3. Relancer l'application et actualiser avec Cmd + Maj + R.

Un dossier de sauvegarde est créé automatiquement.
Relancer l'installateur est sans effet s'il a déjà été appliqué.

SI L'INSTALLATEUR REFUSE
------------------------
La version locale des fichiers a changé et les points d'insertion ne sont
plus identiques. Pour éviter d'écraser tes changements, l'installateur
n'effectue alors aucune écriture.

Envoie les deux fichiers actuels :
    public/metabolites_principaux_ui.js
    public/score_clinique_ui.js
pour produire un correctif exactement adapté.

REFERENCES SCIENTIFIQUES
-----------------------
ADMET-AI (site officiel) : https://admet.ai.greenstonebio.com/
ADMET-AI (référentiel des endpoints) :
https://github.com/swansonk14/admet_ai/blob/main/admet_ai/resources/data/admet.csv
SyGMa : https://pubmed.ncbi.nlm.nih.gov/18311745/
Documentation SyGMa : https://sygma.readthedocs.io/en/latest/api.html
