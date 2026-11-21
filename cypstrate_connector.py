"""MetaSafe CYPstrate connector — research use only.

Sends a SMILES to the public NERDD CYPstrate API only on explicit request.
Results are predictions of substrate status, NOT clinical DDI classifications.
"""
from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import urlparse

import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/cypstrate", tags=["CYPstrate — exploratory"])
BASE = "https://nerdd.univie.ac.at/api"
ENZYMES = ("1a2", "2a6", "2b6", "2c8", "2c9", "2c19", "2d6", "2e1", "3a4")
JOB_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

class Submission(BaseModel):
    smiles: str = Field(min_length=1, max_length=1500)
    prediction_mode: str = "best_performance"


def _json_response(response: requests.Response) -> dict:
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("Réponse CYPstrate inattendue : objet JSON attendu")
    return data


def _fetch(url: str, **kwargs: Any) -> dict:
    try:
        with requests.Session() as session:
            return _json_response(session.get(url, timeout=20, **kwargs))
    except (requests.RequestException, ValueError) as exc:
        raise HTTPException(502, f"CYPstrate inaccessible : {type(exc).__name__}") from exc


def _interpret(entry: dict) -> dict:
    readings = []
    translations = {"Substrate": "substrat prédit", "Non-substrate": "non-substrat prédit", "No prediction": "aucune prédiction"}
    for enzyme in ENZYMES:
        raw = entry.get(f"prediction_{enzyme}")
        readings.append({"enzyme": "CYP" + enzyme.upper(), "prediction_brute": raw,
                         "interpretation": translations.get(raw, "résultat inconnu"),
                         "neighbor": entry.get(f"neighbor_{enzyme}")})
    return {"smiles": entry.get("input_smiles"), "smiles_standardise": entry.get("preprocessed_smiles"),
            "predictions": readings, "problems": entry.get("problems", []),
            "avertissement": "Prédictions de statut substrat uniquement ; neighbor ≠ probabilité de métabolisation. Aucun niveau de gravité clinique calculé."}


@router.post("/jobs")
def submit(body: Submission):
    if body.prediction_mode != "best_performance":
        raise HTTPException(422, "Mode non pris en charge par ce connecteur")
    # Avoid transmitting molecular structures until the user explicitly submits a job.
    try:
        response = requests.post(f"{BASE}/cypstrate/jobs",
                                 data={"inputs": [body.smiles], "prediction_mode": body.prediction_mode}, timeout=30)
        result = _json_response(response)
    except (requests.RequestException, ValueError) as exc:
        raise HTTPException(502, f"Soumission CYPstrate impossible : {type(exc).__name__}") from exc
    job_id = str(result.get("id", ""))
    if not JOB_RE.fullmatch(job_id):
        raise HTTPException(502, "Identifiant de job CYPstrate invalide")
    return {"job_id": job_id, "statut": result.get("status"), "transfert_tiers": True,
            "message": "SMILES transmis au serveur universitaire CYPstrate ; interroger /api/cypstrate/jobs/{job_id} pour les résultats."}


@router.get("/jobs/{job_id}")
def get_job(job_id: str):
    if not JOB_RE.fullmatch(job_id):
        raise HTTPException(422, "Identifiant CYPstrate invalide")
    job = _fetch(f"{BASE}/jobs/{job_id}")
    status = job.get("status", "inconnu")
    results = []
    error = None
    # NERDD may keep status='serializing' even when all entries are ready.
    try:
        content = _fetch(f"{BASE}/jobs/{job_id}/results", params={"page": 1, "incomplete": "true"})
        # NERDD serves prediction rows under "data" (not "results").
        # Keep compatibility with other envelope variants without inventing rows.
        data = content.get("data")
        if data is None:
            data = content.get("results")
        if data is None:
            data = content.get("entries")
        if isinstance(data, list):
            results = [_interpret(row) for row in data if isinstance(row, dict)]
    except HTTPException as exc:
        error = exc.detail
    return {"job_id": job_id, "statut_serveur": status,
            "resultats_disponibles": bool(results), "resultats": results,
            "erreur_recuperation": error,
            "source": "CYPstrate / NERDD (Université de Vienne)",
            "note": "Les résultats partiels peuvent être accessibles avant le statut final completed."}
