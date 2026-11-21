# MetaSafe — Indice académique de sécurité clinique V2

**Statut : barème PROPOSÉ par le projet, non calibré, non validé cliniquement.**

## Principe

Le score vise à comparer la **sécurité relative d'une molécule à des médicaments de même contexte thérapeutique**. Il combine trois dimensions et un indice séparé de couverture/qualité des preuves. Un score de 100 est un profil favorable *dans notre grille*, **pas une probabilité de sécurité ou une recommandation médicale**. Les profils cliniques de médicaments d'indications différentes (ex. oncologie vs diabète) ne sont pas directement comparables.

## Barème exact (0 à 100 points)

| Critère | Poids | Données nécessaires |
|---|---:|---|
| Événements indésirables documentés | **35** | RCP 4.8 / essais cliniques : gravité et fréquence, événement nommé |
| Contre-indications et mises en garde | **20** | RCP 4.3-4.4, vérification du contexte, signes imposant surveillance |
| Interactions à conséquence clinique | **20** | RCP 4.5 et ordonnance éventuelle, complément DDInter *distinct* |
| Risques de la cible / classe | 10 | Médicaments de même cible et **même type d'action**, risques observés |
| Sélectivité off-target | 10 | Mesures expérimentales comparables dans un panel humain documenté |
| Toxicité prédite | 5 | Prédictions de classes défavorables **dont la direction est vérifiée** |
| **Total** | **100** | **75 % directement cliniques ; 25 % mécanistiques/prédictifs** |

Formule : `Sécurité = 100 × (Σ poids_évalué × (1 − risque_évalué)) / Σ poids_évalué`.

Chaque composante du risque est ramenée dans [0,1] par notre convention. Les points manquants ne sont pas des points « gagnés » : ils sont hors calcul et diminuent la couverture affichée. Ce calcul **renormalisé** n'est autorisé que lorsque ≥70/100 des poids sont qualifiés, dont ≥55/75 de clinique, et que des effets indésirables cliniques propres à la substance (A), ou explicitement extrapolés d'analogues (B), sont connus. Le résultat renormalisé de couverture <95 est marqué **partiel** et ne doit pas être comparé à un résultat plus complet.

### Barème événements cliniques (conventions du projet)

- Gravité : léger 0,18 ; modéré 0,45 ; grave 0,82 ; potentiellement fatal 1,0.
- Fréquence : très fréquent ×1 ; fréquent ×0,95 ; peu fréquent ×0,85 ; rare ×0,8 ; très rare ×0,75 ; indéterminée ×1 (prudence).
- Le signal retenu par cette V2 est le **maximum** des produits gravité × fréquence ; cela limite le double comptage, mais sous-estime parfois le cumul de plusieurs toxicités distinctes.
- Les catégories de fréquence sont interprétées uniquement si le référentiel les fournit. Aucune incidence n'est inférée à partir de la pharmacovigilance spontanée.

### Barème mises en garde / interactions

- Mise en garde : précaution simple 0,2 ; surveillance renforcée 0,5 ; mise en garde grave 0,85 ; CI spécifique à une population 0,95 ; retrait sécurité 1,0 (veto sur score).
- Interaction issue du RCP : à prendre en compte 0,2 ; précaution d'emploi 0,5 ; déconseillée 0,8 ; contre-indication 1,0. Une **interaction qui s'applique à l'ordonnance étudiée** est une alerte prioritaire hors score.
- DDInter (catégories distinctes de l'AMM française) : Minor 0,25 ; Moderate 0,55 ; Major 0,85 ; *Major* ne signifie pas automatiquement « contre-indiqué ».
- Aucune absence d'effet ou d'interaction n'est supposée sans analyse complète, vérifiable et correctement identifiée des sections du RCP et, pour les DDI pertinentes, de la liste de traitements.

### Barème mécanisme / prédiction

- Cible : faible documenté 0,15 ; modéré 0,5 ; élevé 0,8 ; critique 1. Le comparateur doit agir sur la même cible **avec la même action** (agoniste/inhibiteur etc.).
- Sélectivité : ratio expérimental <10→0,9 ; 10–29→0,6 ; 30–99→0,35 ; ≥100→0,1. C'est une convention illustrative et non un seuil pharmacologique validé ; comparer des expériences comparables et des protéines humaines, et ne pas inférer la sélectivité depuis la seule structure.
- Prédictions ADMET : moyenne des deux scores les plus défavorables **si chaque score représente réellement un événement adverse et non un percentile, un score de confiance, une valeur de régression ou une probabilité d'absence d'effet**. Sinon aucune note.

### Cas A / B / C

- **A, médicament documenté** : sources directes du produit, comparateurs de **même cible et même mécanisme**, et signaux spécifiques. Une molécule référencée ChEMBL n'est pas nécessairement commercialisée.
- **B, molécule nouvelle et analogue ≥70 %** : les données cliniques sont celles **de l'analogue**, pas de la nouvelle molécule. Le score éventuel doit être libellé **« estimation par analogie (non validée) »**, avec les molécules sources, les modifications structurales, la cible hypothétique et la couverture. Qualité des preuves plafonnée à 60/100. La similarité de Tanimoto n'est ni une probabilité d'activité ni de toxicité.
- **C, sans analogue ≥70 % mais cible renseignée** : afficher le profil de risque de modulation de la cible et les médicaments comparateurs, **pas de score global de sécurité clinique de la nouvelle molécule**.

### Personnalisation clinique

Le RCP peut mentionner des contre-indications selon la grossesse, une insuffisance rénale/hépatique, une QTc allongée, une affection, l'âge, ou l'association à certains traitements. On peut proposer à l'utilisateur de renseigner *le contexte de recherche*, mais **une CI applicable ne doit pas être noyée dans un 82/100** : le moteur renvoie un statut bloquant et masque le score. La correspondance RCP–patient doit être **explicitement vérifiée**, pas inférée automatiquement d'un champ libre.

Le *bénéfice-risque* dépend de l'indication, du besoin clinique, de la dose, de la durée et des alternatives; il ne se résume pas à cet indice de sécurité.

### Transparence et validation

Afficher obligatoirement : score et statut, scénario, poids/composantes, alertes prioritaires, couverture, qualité des preuves, médicaments comparateurs, source et date de chaque élément, avertissement de non-validation. Pour chaque composante manquerante, écrire **« non évaluée »**.

Avant toute démonstration chiffrée à partir de vraies molécules, faire qualifier un petit jeu de RCP et de comparateurs **de même indication thérapeutique** par des lecteurs indépendants, tester la reproductibilité et la sensibilité aux poids, et confronter les résultats à la réalité clinique disponible. Ce code ne réalise pas cette validation.

## Où en est l'intégration ?

- Le fichier `scoring_securite_clinique.py` est un **moteur autonome** ; il ne lit pas directement les sources et ne modifie **aucun** fichier de MetaSafe installé.
- `test_scoring_securite_clinique.py` vérifie la logique sur données **entièrement fictives**.
- `EXEMPLE_FICTIF.py` montre un résultat inventé pour comprendre le format.
- Prochaine étape technique : adapter le connecteur RCP de MetaSafe pour structurer 4.3, 4.4, 4.5, 4.8, relier DDInter avec une ordonnance, puis intégrer ce moteur dans `pharma_safety.py` et afficher le score et les preuves dans `public/pharma_safety_ui.js`. Aucun score clinique réel ne doit apparaître avant vérification de ces données.

Sources réglementaires pour construire la grille :

- [EMA — préparation et revue des RCP](https://www.ema.europa.eu/en/human-regulatory-overview/marketing-authorisation/product-information-requirements/how-prepare-review-summary-product-characteristics)
- [FDA — rubriques officielles des notices](https://www.fda.gov/drugs/fdas-labeling-resources-human-prescription-drugs/frequently-asked-questions-about-labeling-prescription-medicines)
