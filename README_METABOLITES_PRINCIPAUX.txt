METASAFE — MÉTABOLITES PRINCIPAUX (VERSION EXPLORATOIRE)
=======================================================

Objectif
- N'afficher que 4 métabolites au maximum dans une synthèse prioritaire.
- Priorité aux métabolites cliniquement documentés et susceptibles d'influer sur la sécurité.
- Compléter par les candidats prédits de BioTransformer, GLORYx et SyGMa.
- Déduplication par structure canonique RDKit, sans confondre stéréoisomères.
- Possibilité de lancer ADMET-AI sur UN métabolite à la fois, explicitement.

ÉTAPES
1. Mettre le ZIP dans le dossier Téléchargements.
2. Dans un second terminal :
   cd ~/Downloads/VIDAL_MetaSafe_V5_4
   source .venv/bin/activate
   unzip -o ~/Downloads/MetaSafe_Metabolites_Principaux.zip -d .
   python installer_metabolites_principaux.py
   python -m unittest -v test_metabolites_principaux.py
3. Recharger MetaSafe via Cmd + Shift + R.
4. Chercher "carbamazépine". Dans Métabolisme, une carte prioritaire
   « carbamazépine-10,11-époxyde » doit apparaître, même en attendant les
   trois moteurs de prédiction. Les autres candidats rejoignent la sélection
   après calcul BioTransformer, GLORYx ou SyGMa.

LIMITES IMPORTANTES
- Le module n'identifie PAS automatiquement les métabolites documentés de
  tous les médicaments. Son registre clinique contient initialement un seul
  exemple soigneusement sourcé (carbamazépine-10,11-époxyde).
- Pour les autres molécules, le Top 4 est une priorisation exploratoire de
  structures PREDITES, pas les quatre métabolites majeurs mesurés chez l'humain.
- La présence de plusieurs moteurs ne prouve ni formation in vivo, ni abondance.
- Des signaux structuraux ou scores ADMET-AI bruts ne sont pas une preuve de
  toxicité clinique. Pas de probabilité humaine de formation ou d'exposition.
- Le score clinique principal de MetaSafe N'EST PAS encore recalculé avec ces
  données : c'est volontaire tant que l'exposition et le lien causal ne sont
  pas documentés et que le barème n'est pas connecté/validé.
- Le bouton ADMET-AI peut solliciter lourdement la machine. Un seul calcul à
  la fois ; pas de soumission de SMILES à un service externe via ce bouton.

DOCUMENTATION
- FDA Safety Testing of Drug Metabolites :
  https://www.fda.gov/regulatory-information/search-fda-guidance-documents/safety-testing-drug-metabolites
- FDA Carbatrol 2023 (voie carbamazépine → époxyde → diol) :
  https://www.accessdata.fda.gov/drugsatfda_docs/label/2023/020712s038lbl.pdf
- PubChem carbamazépine-10,11-époxyde (CID 2555) :
  https://pubchem.ncbi.nlm.nih.gov/compound/2555

L'installation conserve les autres moteurs et sauvegarde app.py + index.html.
