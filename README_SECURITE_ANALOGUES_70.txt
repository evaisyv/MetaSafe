METASAFE — MOTEUR DE SÉCURITÉ COMPARATIVE, V1 · SEUIL 70 %
===========================================================

INSTALLATION SUR MAC (sans remplacer vos modifications récentes)

1. Télécharger MetaSafe_Securite_Analogues_70.zip dans Téléchargements.
2. Dans un DEUXIÈME Terminal, saisir :

   cd ~/Downloads/VIDAL_MetaSafe_V5_4
   unzip -o ~/Downloads/MetaSafe_Securite_Analogues_70.zip -d .
   source .venv/bin/activate
   python installer_pharma_safety.py
   python -m unittest -v test_pharma_safety.py

3. Redémarrer si nécessaire le serveur (Ctrl+C, puis) :

   python -m uvicorn app:app --reload

4. Actualiser MetaSafe dans Chrome avec Cmd + Shift + R.
5. Chercher une DCI documentée, puis ouvrir l'onglet « Sécurité & analogues ».

POURQUOI CETTE INSTALLATION PRÉSERVE LA VERSION ACTUELLE
- Le ZIP ne contient NI app.py NI public/index.html.
- L'installateur insère seulement l'enregistrement de la route et la balise du JS.
- Une sauvegarde horodatée des deux fichiers originaux est créée AVANT modifications.
- Le reste des modules (ADMET-AI, Deep-PK, BioTransformer, GLORYx, SyGMa,
  DDInter, CYPstrate, etc.) est laissé inchangé.
- Relancer l'installateur ne duplique pas les modifications.

CE QUI FONCTIONNE DANS CETTE V1
- Structure exacte : contrôle RDKit, mécanisme curaté ChEMBL, cible annotée,
  médicaments présentant la même cible et le même type d'action.
- Sinon : recherche de composés ChEMBL avec similarité >= 70 %.
  Seul un analogue avec mécanisme curaté peut être utilisé comme référence.
- Sinon : proposition d'une cible fournie par l'utilisateur, identification
  exacte via ChEMBL, puis médicaments documentés modifiant cette cible.
- Affichage de structures 2D, sources, phase maximale, signaux de sécurité
  ChEMBL (retraits/boxed warnings selon couverture de la source),
  paires DDInter lorsque la base locale est installée et qu'un nom concorde.
- Mesures de bioactivité sur et hors cible (si l'API en expose) présentées
  séparément des annotations mécanistiques.
- Une API autonome : POST /api/pharma-safety/analyze et GET /api/pharma-safety/status
- Le seuil 70 % est CONSTAMMENT traité comme une condition de recherche, jamais
  comme un pourcentage de sécurité ou de confiance dans une cible.

IMPORTANT : CE QUI RESTE À VALIDER / DÉVELOPPER
- Le score numérique sur 100 demeure « non calculable » dans cette V1.
  Les seules alertes enregistrées par ChEMBL/DDInter sont des signaux positifs :
  leur absence dans la requête NE PROUVE PAS la sécurité. Il serait faux de
  noter une molécule 100/100 parce qu'aucun signal n'a été trouvé.
- Proposition de pondération future 40/25/35 (toxicité, interactions,
  cible/sélectivité) : à valider sur un jeu de médicaments de référence avec
  couverture documentée des trois dimensions.
- Si le médicament est connu dans ChEMBL, max_phase = 4 / first_approval
  ne prouvent PAS sa commercialisation actuelle. Le vérifier dans BDPM/EMA.
- Une cible du composé inconnu, même si l'analogue est proche, reste une hypothèse.
- La correspondance de cibles par nom dans le scénario C nécessite une
  correspondance exacte ou un ID CHEMBL de cible (pour éviter une fausse cible).
- Les essais Ki/Kd/IC50 ne sont pas automatiquement agrégés en ratio de
  sélectivité (hétérogénéité des essais).
- Comparaison DDInter par nom exact : aucune ligne peut refléter une couverture
  insuffisante, et non une absence de risques. Les interactions des analogues
  ne sont PAS transférées automatiquement au composé inconnu.
- Sources externes : leur indisponibilité doit être affichée, pas transformée
  en fausse conclusion « aucun analogue ».
- ChEMBL peut être lent ; effectuer une vraie vérification en réseau sur le Mac.

EXEMPLES DE VALIDATION
- DCI connue : loratadine (cible histaminique H1 ; mécanisme ChEMBL).
- Structure SMILES inconnue : tester A/B/C selon molécules disponibles,
  puis renseigner éventuellement un ID de cible ChEMBL (ex. CHEMBL231).

SOURCES / DOCUMENTATION
- https://chembl.gitbook.io/chembl-interface-documentation/web-services/chembl-data-web-services
- https://www.ebi.ac.uk/chembl/api/data/docs
- https://platform-docs.opentargets.org/data-access/graphql-api

IMPORTANT SUR LA CONFIDENTIALITÉ : ce module transmet le SMILES à ChEMBL.
Ne pas l'employer sur un composé propriétaire/confidentiel sans autorisation.

Outil de recherche pédagogique NON clinique. Ne recommande aucun traitement.
