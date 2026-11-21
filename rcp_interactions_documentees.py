"""Qualification prudente des interactions explicitement décrites au RCP §4.5.

Une mention absente ou un texte non reconnu ne signifie jamais que la
substance ne présente pas d'interaction. Classification universitaire :
les catégories réglementaires explicites sont prioritaires, sinon un
signal narratif vérifiable est classé « à prendre en compte ».
"""
from __future__ import annotations

import re
import unicodedata


def _norm(text: str) -> str:
    value = unicodedata.normalize("NFKD", str(text or "").casefold())
    value = "".join(c for c in value if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", value).strip()


NIVEAUX = {
    "contre_indication": 4,
    "association_deconseillee": 3,
    "precaution_emploi": 2,
    "a_prendre_en_compte": 1,
}

RULES_EXPLICIT = [
    (re.compile(r"associations?\s+(?:formellement\s+)?contre[ -]?indique"), "contre_indication"),
    (re.compile(r"associations?\s+deconseille"), "association_deconseillee"),
    (re.compile(r"(?:associations?\s+faisant\s+l.objet\s+de\s+)?precautions?\s+d.emploi"), "precaution_emploi"),
    (re.compile(r"associations?\s+a\s+prendre\s+en\s+compte"), "a_prendre_en_compte"),
]

# Signaux explicites observables dans des textes narratifs de RCP, dont les
# rubriques sans catégorie réglementaire formalisée. Pas de liste exhaustive.
RULES_NARRATIVE = [
    ("anticoagulants oraux", re.compile(
        r"(?:effet\s+(?:de\s+la\s+)?warfarine.{0,100}renforc|"
        r"warfarine.{0,140}(?:renforc|augment|risque\s+hemorrag|inr)|"
        r"(?:avk|anti[ -]?vitamine\s+k).{0,140}(?:risque\s+hemorrag|augment|inr))")),
    ("probénécide", re.compile(
        r"(?:probenecide.{0,180}(?:diminution|reduction|diminu|clairance)|"
        r"(?:diminution|reduction).{0,80}clairance.{0,100}probenecide)")),
    ("inducteurs enzymatiques", re.compile(
        r"(?:inducteurs?\s+enzymatiques?.{0,250}(?:risque\s+accru|lesions?\s+hepatiques?|hepatotox)|"
        r"(?:risque\s+accru|hepatotox).{0,180}inducteurs?\s+enzymatiques?)")),
    ("flucloxacilline", re.compile(
        r"flucloxacilline.{0,220}(?:acidose|pyroglutamique|trou\s+anionique)")),
]

# Autres RCP sans catégories structurées : coadministration ET conséquence
# concrète, dans le même passage. Ne reconnaît pas une simple liste de noms.
COADMIN = re.compile(
    r"(?:co[ -]?administration|administration\s+concomitante|"
    r"traitement\s+concomitant|prise\s+concomitante|association\s+avec)")
EFFECT = re.compile(
    r"(?:augmente\s+(?:le|la|les|l.|du|des)\s+(?:risque|effet|concentration|exposition)|"
    r"risque\s+(?:accru|majore|augmente)|"
    r"(?:diminue|reduit)\s+(?:le|la|les|l.|du|des)\s+(?:clairance|absorption|effet)|"
    r"(?:allongement|majoration|potentialisation).{0,70}(?:qt|effet|risque|toxicit))")
NEGATIVE_ONLY = re.compile(
    r"^(?:aucune|pas\s+d.|absence\s+d.)\s+(?:interaction|effet\s+clinique)")


def _passages(text: str) -> list[str]:
    # Respecter les paragraphes, sans casser le texte sur la notation 1.5 g.
    raw = re.split(r"(?:\r?\n)+|(?<=[.!?])\s+(?=[A-ZÀ-Ý])", str(text or ""))
    return [re.sub(r"\s+", " ", x).strip()[:650]
            for x in raw if len(x.strip()) >= 12][:250]


def qualifier_rcp_45(section: str) -> dict | None:
    """Détecte uniquement des signaux positifs documentés (pas leur absence).

    Retourne None si la rubrique est vide, négative ou insuffisamment claire.
    Un niveau narratif est un choix du barème universitaire, NON une catégorie
    officielle déduite du RCP.
    """
    if not isinstance(section, str) or len(section.strip()) < 28:
        return None
    segments = _passages(section[:120000])
    if not segments:
        return None
    signals: list[tuple[str, str, str]] = []

    for passage in segments:
        normalized = _norm(passage)
        if NEGATIVE_ONLY.search(normalized):
            continue
        for pattern, level in RULES_EXPLICIT:
            if pattern.search(normalized):
                signals.append((level, passage, "catégorie explicitement formulée dans le RCP"))
                break

        if any(pattern.search(normalized) for _, pattern in RULES_NARRATIVE):
            signals.append((
                "a_prendre_en_compte", passage,
                "signal narratif du RCP, niveau universitaire non réglementaire"
            ))
        elif COADMIN.search(normalized) and EFFECT.search(normalized):
            signals.append((
                "a_prendre_en_compte", passage,
                "interaction narrative non gradée dans le RCP"
            ))

    if not signals:
        return None
    best = max(signals, key=lambda row: NIVEAUX[row[0]])
    passages = []
    for _, passage, _ in signals:
        if passage not in passages:
            passages.append(passage)
        if len(passages) >= 3:
            break
    return {
        "niveau": best[0],
        "mode": best[2],
        "passages": passages,
        "rubrique": "4.5",
        "qualification": (
            "Le niveau de vigilance est une convention explicite du projet. "
            "Il ne représente ni une probabilité d'interaction clinique, "
            "ni une contre-indication applicable à tous les patients."
        ),
    }
