MetaSafe — Correction de la détection des interactions du RCP (rubrique 4.5)
===========================================================================

But
---
Réduire les cas « Interactions non évaluées » lorsque le RCP décrit pourtant
un effet documenté, sans inventer une absence de risque.

L'extracteur cherche en priorité les catégories explicites du RCP :
  - Association contre-indiquée
  - Association déconseillée
  - Précaution d'emploi
  - Association à prendre en compte

Puis, pour les RCP rédigés sans classification explicite, il recherche
des passages narratifs spécifiques. Exemple : effet de la warfarine
renforcé par le paracétamol ou clairance modifiée par le probénécide.

Une mention narrative qualifiée est classée « à prendre en compte » dans
NOTRE barème universitaire (ce n'est pas une catégorie officielle du RCP).
La preuve exacte et le RCP sont conservés à l'écran.

Si aucune interaction exploitable n'est retrouvée, le critère reste
non évalué. Le code NE marque JAMAIS « sans interaction = sûr ».

Score et méthode
----------------
Le barème mathématique existant et ses poids ne sont PAS modifiés.
Une interaction supplémentaire correctement qualifiée peut rendre
atteignable le seuil de couverture nécessaire au score global.

Attention : une note n'est PAS une probabilité de tolérance à dose usuelle.
Le score agrège les signaux les plus préoccupants décrits dans le RCP,
y compris ceux propres au surdosage, à certaines populations ou durées.
Un véritable score de sécurité contextualisé nécessite dose, durée et
profil du patient : on n'en invente pas un à partir du nom seul.

Installation sur Mac
--------------------
1. Télécharger le ZIP puis le laisser dans le dossier Téléchargements.
2. Dans Terminal :

   unzip -n ~/Downloads/MetaSafe_Correctif_RCP_Interactions_Contexte.zip -d ~/Downloads/VIDAL_MetaSafe_V5_4
   cd ~/Downloads/VIDAL_MetaSafe_V5_4
   python3 installer_rcp_interactions_context.py

3. Redémarrer le serveur MetaSafe et actualiser le navigateur avec Cmd+Maj+R.

Le module ne remplace aucun modèle ADMET, aucun connecteur ChEMBL,
aucun calcul de métabolite. Deux fichiers existants sont modifiés :
  pharma_safety_auto_rcp.py
  public/score_clinique_ui.js
Un nouveau module est ajouté : rcp_interactions_documentees.py.

Une sauvegarde est créée avant modification. Si la version locale est
incompatible, l'installateur refuse le patch sans toucher à l'application.

Tests
-----
python3 -m unittest -v test_rcp_interactions_context.py

Sources de référence
--------------------
RCP officiel paracétamol (exemple) :
https://base-donnees-publique.medicaments.gouv.fr/medicament/67017786/extrait
