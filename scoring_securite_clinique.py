"""MetaSafe — indice académique de sécurité relative, V2 clinique.

Ce calcul ne mesure ni la probabilité réelle de toxicité ni le bénéfice-risque.
Il exige des signaux préalablement qualifiés; ne pas alimenter avec des sorties
API brutes ou des probabilités ADMET dont l'orientation n'est pas vérifiée.

Critères directement cliniques = 75% des poids. 25% : mécanisme, sélectivité,
prédictions. Les données absentes ne sont jamais imputées comme sûres.
"""
from __future__ import annotations
from collections.abc import Mapping
from math import isfinite

VERSION = "metasafe-securite-clinique-2.1-sur-couverture"
SIMILARITE_MIN = 0.70
POIDS = {
    "evenements_cliniques": 35,
    "contre_indications_precautions": 20,
    "interactions_cliniques": 20,
    "risque_cible_classe": 10,
    "selectivite": 10,
    "toxicite_predite": 5,
}
POIDS_CLINIQUES = 75
QUALITE_PREUVES = {"directe": 1.0, "classe_meme_mecanisme": 0.7,
                    "analogue": 0.5, "cible_utilisateur": 0.25, "modele": 0.4}
# Ces conventions sont choisies par le projet, PAS par une autorité de santé.
GRAVITE_EI = {"leger": .18, "modere": .45, "grave": .82, "potentiellement_fatal": 1.0}
FREQUENCE_EI = {"tres_frequent": 1., "frequent": .95, "peu_frequent": .85,
                "rare": .8, "tres_rare": .75, "indeterminee": 1.}
# Une réaction rare mais potentiellement fatale ne devient pas "mineure".
BARÈME_PRECAUTIONS = {
    "precaution_simple": .2, "surveillance_clinique_renforcee": .5,
    "mise_en_garde_grave": .85, "contre_indication_population": .95,
    "retrait_pour_securite": 1.0,
}
BAREME_RCP_DDI = {"a_prendre_en_compte": .2, "precaution_emploi": .5,
                  "association_deconseillee": .8, "contre_indication": 1.0}
BAREME_DDINTER = {"Minor": .25, "Moderate": .55, "Major": .85}
BAREME_CIBLE = {"faible_documente": .15, "modere_documente": .5,
                "eleve_documente": .8, "critique_documente": 1.0}

class PreuveInexploitable(ValueError):
    pass


def _number(value, name, lo=0., hi=1.):
    if isinstance(value, bool):
        raise PreuveInexploitable(f"{name} : booléen non admis")
    try:
        v = float(value)
    except (ValueError, TypeError) as exc:
        raise PreuveInexploitable(f"{name} : nombre requis") from exc
    if not isfinite(v) or not lo <= v <= hi:
        raise PreuveInexploitable(f"{name} : valeur hors limites")
    return v


def _list_level(p, field, grades, label):
    vals = p.get(field)
    if not isinstance(vals, list) or not vals:
        raise PreuveInexploitable(f"{label} : liste documentée non vide exigée")
    if any(v not in grades for v in vals):
        raise PreuveInexploitable(f"{label} : niveau non reconnu")
    return max(grades[v] for v in vals)


def _evenements(p):
    events = p.get("evenements")
    if not isinstance(events, list):
        raise PreuveInexploitable("Événements : liste requise")
    if not events:
        if p.get("revue_rcp_complete") is True and p.get("identite_confirmee") is True:
            # N'affirme que "pas d'événement identifié DANS LE PERIMETRE REVU".
            return 0.0
        raise PreuveInexploitable("Aucun événement : revue du RCP vérifiable obligatoire")
    points = []
    for e in events:
        if not isinstance(e, Mapping) or not str(e.get("terme") or "").strip():
            raise PreuveInexploitable("Événement : nom médical requis")
        grav = e.get("gravite")
        freq = e.get("frequence", "indeterminee")
        if grav not in GRAVITE_EI or freq not in FREQUENCE_EI:
            raise PreuveInexploitable("Événement : gravité/fréquence non reconnue")
        points.append(GRAVITE_EI[grav] * FREQUENCE_EI[freq])
    return max(points)


def _precautions(p):
    if p.get("signaux") == []:
        if p.get("revue_rcp_complete") is True and p.get("identite_confirmee") is True:
            return 0.0  # Zéro signal DANS LA REVUE, jamais une preuve d'innocuité.
        raise PreuveInexploitable("Aucun signal : revue du RCP complète et identité vérifiée nécessaires")
    return _list_level(p, "signaux", BARÈME_PRECAUTIONS,
                       "Contre-indications et précautions")


def _ddi(p):
    source = p.get("referentiel")
    if source == "RCP":
        scale = BAREME_RCP_DDI
    elif source == "DDInter":
        scale = BAREME_DDINTER
    else:
        raise PreuveInexploitable("Interactions : préciser RCP ou DDInter")
    grades = p.get("niveaux")
    if grades == [] and p.get("revue_pertinente_complete") is True and p.get("liste_traitements_verifiee") is True:
        return 0.0
    return _list_level(p, "niveaux", scale, "Interactions")


def _cible(p):
    if p.get("meme_cible_et_action") is not True:
        raise PreuveInexploitable("Mécanisme : cible et type d'action identiques non vérifiés")
    level = p.get("niveau")
    if level not in BAREME_CIBLE:
        raise PreuveInexploitable("Risque de la cible non qualifié")
    return BAREME_CIBLE[level]


def _selectivite(p):
    if p.get("essais_comparables") is not True or p.get("protéines_humaines") is not True:
        raise PreuveInexploitable("Sélectivité : essais comparables sur protéines humaines exigés")
    n = p.get("nb_autres_cibles_testees")
    if type(n) is not int or n < 3:
        raise PreuveInexploitable("Sélectivité : au moins 3 off-targets évalués dans notre barème")
    v = p.get("ratio_selectivite")
    try: r = float(v)
    except (ValueError, TypeError) as exc:
        raise PreuveInexploitable("Ratio de sélectivité absent") from exc
    if not isfinite(r) or r <= 0:
        raise PreuveInexploitable("Ratio de sélectivité invalide")
    return .9 if r < 10 else .6 if r < 30 else .35 if r < 100 else .1


def _admet(p):
    endpoints = p.get("endpoints")
    if not isinstance(endpoints, list):
        raise PreuveInexploitable("ADMET : liste de prédictions requise")
    vals = {}
    for e in endpoints:
        if not isinstance(e, Mapping): continue
        nom = str(e.get("nom") or "").strip().lower()
        if not nom or e.get("probabilite_evenement_adverse_verifiee") is not True: continue
        vals[nom] = _number(e.get("score"), f"ADMET {nom}")
    if len(vals) < 2:
        raise PreuveInexploitable("ADMET : 2 endpoints de classe adverse vérifiés minimum")
    return sum(sorted(vals.values(), reverse=True)[:2]) / 2

CALCULS = {
    "evenements_cliniques": _evenements,
    "contre_indications_precautions": _precautions,
    "interactions_cliniques": _ddi,
    "risque_cible_classe": _cible,
    "selectivite": _selectivite,
    "toxicite_predite": _admet,
}


def evaluer_securite_clinique(scenario: str, donnees: Mapping,
                               *, similarite_analogue: float | None = None,
                               identifiant_analogue: str | None = None,
                               contre_indications_applicables: list[str] | None = None,
                               interactions_contre_indiquees_patient: list[str] | None = None) -> dict:
    """Renvoie score exploratoire, couverture, qualité, alertes; aucune donnée externe n'est interrogée.

    Une CI applicable au patient déclenche un drapeau bloquant (pas de score global).
    Le scénario C est un profil de cible, jamais un score clinique moléculaire.
    """
    if scenario not in ("A", "B", "C"):
        raise PreuveInexploitable("Scénario invalide : A, B ou C")
    if not isinstance(donnees, Mapping):
        raise PreuveInexploitable("Données par critère attendues")
    if scenario == "B":
        if not identifiant_analogue:
            raise PreuveInexploitable("B : identifiant d'analogue exigé")
        sim = _number(similarite_analogue, "similarité")
        if sim < SIMILARITE_MIN:
            raise PreuveInexploitable("B : similarité inférieure à 70 %")
    elif similarite_analogue is not None:
        raise PreuveInexploitable("Similarité réservée au scénario B")

    notes = ["Indice relatif sur barème universitaire, non validé cliniquement; 100 n'est pas une garantie d'innocuité.",
             "Comparer uniquement à scénario, indication et couverture similaires.",
             "Les points absents du dénominateur ne sont pas réputés sans risque ; une fraction partielle n’est pas une probabilité clinique."]
    if scenario == "B":
        notes.append("EXTRAPOLATION : les données cliniques concernent l'analogue, pas la molécule étudiée; une similarité ≥70 % ne prouve pas le mécanisme.")
    if scenario == "C":
        notes.append("Cible fournie : aucune sécurité clinique de la nouvelle molécule ne peut être déduite du mécanisme seul.")
    if contre_indications_applicables is None: contre_indications_applicables = []
    if interactions_contre_indiquees_patient is None: interactions_contre_indiquees_patient = []
    if not isinstance(contre_indications_applicables, list) or not isinstance(interactions_contre_indiquees_patient, list):
        raise PreuveInexploitable("Alertes patient : listes attendues")
    alerts_patient = [str(x)[:250] for x in contre_indications_applicables + interactions_contre_indiquees_patient if str(x).strip()]

    rows = []; errors = {}
    for k, weight in POIDS.items():
        p = donnees.get(k)
        if p is None:
            rows.append({"critere":k,"poids":weight,"etat":"absent","risque":None,"source":None})
            continue
        if not isinstance(p, Mapping):
            errors[k] = "format des preuves non reconnu"
            rows.append({"critere":k,"poids":weight,"etat":"inexploitable","risque":None,"source":None})
            continue
        try:
            source = str(p.get("source") or "").strip()
            preuve = str(p.get("preuve") or "").strip()
            if not source or len(source)>500:
                raise PreuveInexploitable("source documentée nécessaire")
            if preuve not in QUALITE_PREUVES:
                raise PreuveInexploitable("type de preuve invalide")
            if k == "toxicite_predite" and preuve != "modele":
                raise PreuveInexploitable("prédiction ADMET : préciser preuve=modele")
            if scenario == "B" and k != "toxicite_predite":
                # Même une preuve directe sur l'analogue est indirecte SUR LA MOLÉCULE.
                preuve = "analogue"
            if scenario == "C" and preuve == "directe":
                preuve = "cible_utilisateur"
            r = _number(CALCULS[k](p), k)
            rows.append({"critere":k,"poids":weight,"etat":"evalue","risque":round(r,4),
                         "points_favorables":round(weight*(1-r),2),"source":source,
                         "preuve":preuve,"qualite_preuve":QUALITE_PREUVES[preuve]})
        except (PreuveInexploitable, ValueError, TypeError) as exc:
            errors[k] = str(exc)[:200]
            rows.append({"critere":k,"poids":weight,"etat":"inexploitable","risque":None,"source":None})
    evaluated = [x for x in rows if x["etat"]=="evalue"]
    covered = sum(x["poids"] for x in evaluated)
    covered_clinical = sum(x["poids"] for x in evaluated if x["critere"] in
                           ("evenements_cliniques","contre_indications_precautions","interactions_cliniques"))
    quality = sum(x["poids"] * x["qualite_preuve"] for x in evaluated)
    if scenario == "B": quality = min(quality, 60)
    if scenario == "C": quality = min(quality, 30)
    points_favorables_total = round(sum(x["points_favorables"] for x in evaluated), 2)
    numeric = round(points_favorables_total / covered * 100, 1) if covered else None
    has_clinical_events = any(x["critere"]=="evenements_cliniques" for x in evaluated)
    # Une moyenne ne doit pas maquiller l'absence de données cliniques majeures.
    # Pas de seuil minimal de couverture TOTALE : afficher sur les points
    # réellement évalués. Maintenir les garde-fous cliniques existants.
    enough = covered_clinical>=55 and has_clinical_events
    status = "non_calculable"
    if scenario == "C": status = "profil_cible_sans_score"
    elif enough: status = "direct_documente" if scenario == "A" else "extrapole_analogue"
    if covered < 100 and status in ("direct_documente","extrapole_analogue"):
        notes.append("Score PARTIEL : les poids manquants sont exclus et les poids évalués renormalisés; ne pas comparer à un score plus complet.")
    # Retrait avéré et CI effectivement applicable sont des garde-fous hors moyenne.
    if ("retrait_pour_securite" in ((donnees.get("contre_indications_precautions") or {}).get("signaux") or [])
            and any(x["critere"]=="contre_indications_precautions" for x in evaluated)):
        status = "alerte_reglementaire_critique"
        notes.append("Retrait pour sécurité documenté : indice masqué.")
    if alerts_patient:
        status = "contre_indication_ou_interaction_applicable"
        notes.append("CI/interaction contre-indiquée applicable au cas : affichage clinique prioritaire, indice global masqué.")
    if status not in ("direct_documente","extrapole_analogue"):
        numeric = None
    # Le champ historique score_securite_100 garde son ratio normalisé
    # pour compatibilité API ; l’interface affiche le numérateur réel
    # et le dénominateur évalué, jamais ce ratio comme score global /100.
    points_partiels = points_favorables_total if numeric is not None else None
    max_partiel = covered if numeric is not None else None
    return {"version":VERSION,"scenario":scenario,"statut":status,"score_securite_100":numeric,
            "score_sur_couverture_points":points_partiels,
            "score_sur_couverture_max":max_partiel,
            "score_normalise_indicatif_pct":numeric,
            "couverture_pct":covered,"couverture_clinique_pct_des_75":round(100*covered_clinical/75,1),
            "qualite_preuves_pct":round(quality,1),"similarite_min_pct":70,
            "analogue_reference":identifiant_analogue if scenario=="B" else None,
            "similarite_pct":round(similarite_analogue*100,1) if scenario=="B" else None,
            "composantes":rows,"erreurs_par_critere":errors,"alertes_prioritaires_patient":alerts_patient,
            "avertissements":notes}

# MetaSafe : indice sur points evalues v1
