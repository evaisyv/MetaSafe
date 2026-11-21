# MetaSafe × VIDAL — V6, stabilisation

Application de **recherche pédagogique non clinique**, construite à partir du projet MetaSafe V5.4 transmis par les étudiantes. Cette version conserve l'interface, DECIMER (optionnel), ADMET-AI, Deep-PK, BioTransformer, GLORYx, les onglets ADME et la simulation d'ordonnance.

## Changements réellement apportés

1. Recherche nom français/anglais : les variantes d'orthographe sont essayées dans PubChem, sans inventer de structure.
2. **Catalogue officiel BDPM local facultatif** : import des fichiers officiels `CIS_bdpm.txt` et `CIS_COMPO_bdpm.txt`, avec contrôle de la composition et du code CIS, moins de requêtes et possibilité de trouver des spécialités malgré une recherche API trop large.
3. Cache des **RCP JSON réussis** pendant 24 heures ; si le fournisseur est indisponible, un document plus ancien est clairement marqué comme périmé. Les RCP restent propres à une spécialité.
4. Les profils patients et les alertes utilisent **le même RCP récupéré**, sans demander automatiquement deux fois au service distant.
5. Commandes de diagnostic local et, sur demande explicite, tests réseau (sans envoyer de clés).
6. Installation sur Mac fiabilisée ; Python 3.12 préféré. Les modèles optionnels ne sont pas réinstallés à chaque lancement.
7. Archives de sauvegarde anciennes et `.env` privés **exclus du ZIP**.

**Cette version n'ajoute PAS une base professionnelle exhaustive d'interactions**. Les mentions RCP, même retrouvées, doivent être interprétées dans leur contexte : dose, voie, durée, spécialité, patient et mise à jour. « Non évaluée » ne veut pas dire « sans risque ». L'outil ne doit pas servir à valider une ordonnance réelle.

## Installation sans perdre ton application

Voir `GUIDE_V6_MAC.md`. Pour une mise à jour d'un projet existant :

```bash
cd ~/Downloads/VIDAL_MetaSafe_V5_4
source .venv/bin/activate
python ~/Downloads/MetaSafe_V6_stable/installer_v6.py . --dry-run
python ~/Downloads/MetaSafe_V6_stable/installer_v6.py .
python outils/diagnostic_v6.py
python -m uvicorn app:app --reload
```

L'installateur **ne touche jamais** à `.env`, `.venv`, `models`, `data` et `.bdpm_cache`. Il sauvegarde le code qu'il remplace.

## Import optionnel des fichiers BDPM officiels

Les deux fichiers sont accessibles sur : https://base-donnees-publique.medicaments.gouv.fr/telechargement

```bash
python outils/charger_bdpm.py --telecharger
```

Ou après téléchargement manuel :

```bash
python outils/charger_bdpm.py --cis ~/Downloads/CIS_bdpm.txt --compo ~/Downloads/CIS_COMPO_bdpm.txt
```

Cet import sert **uniquement à trouver des spécialités et vérifier leur composition** : il ne contient pas les RCP ni un référentiel d'interactions exhaustif. Le RCP d'un CIS est ensuite demandé via l'API tierce documentée `medicaments-api.giygas.dev`. Si le service de RCP ne répond pas, l'application doit indiquer clairement que l'information réglementaire est indisponible ou périmée ; aucune contre-indication n'est inventée.

## Sources et droits

- BDPM : https://base-donnees-publique.medicaments.gouv.fr/ — source officielle, licence ouverte avec attribution et date de mise à jour.
- Connecteur RCP *tiers*, non hébergé par l'ANSM : https://medicaments-api.giygas.dev/docs
- PubChem, openFDA, ClinicalTrials.gov, PubMed, NERDD GLORYx, Deep-PK, BioTransformer : voir les URL affichées dans les modules. L'accès externe n'est garanti par aucun de ces services.

Pour les prédictions IA, une classification et une probabilité de classe ne sont pas une fiabilité clinique ni une probabilité d'effet indésirable. Ne pas substituer ce logiciel aux RCP à jour et à un logiciel professionnel certifié.

## Tests

```bash
python -m pytest -q
```

Des tests d'intégration avec réponses simulées vérifient le tri des compositions, le cache, les profils et les alertes ; ils **ne démontrent pas** la disponibilité réelle des serveurs ni la performance clinique pour toute molécule.
