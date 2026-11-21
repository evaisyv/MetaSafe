"""Connecteurs expérimentaux documentés : aucun résultat simulé.

Tous les services externes sont désactivés par défaut. Leurs conditions et
quotas doivent être respectés; les réponses ne sont pas des preuves cliniques.
"""
from __future__ import annotations
import json
import os
import time
import logging
import re
import hashlib
import threading
from pathlib import Path
from typing import Any
import requests

LOGGER = logging.getLogger(__name__)

class ExternalModelError(Exception):
    pass


class DeepPKPending(ExternalModelError):
    """Job submitted but still pending, never an API failure."""
    def __init__(self, job_id: str, message: str = 'Calcul Deep-PK en cours ; réessayer plus tard sans nouvelle soumission.'):
        super().__init__(message)
        self.job_id = job_id


def _json_response(response: requests.Response) -> Any:
    try:
        response.raise_for_status()
        payload = response.json()
        # Quelques versions d'API renvoient une chaîne contenant du JSON.
        for _ in range(2):
            if isinstance(payload, str):
                payload = json.loads(payload)
            else:
                break
        return payload
    except requests.HTTPError as exc:
        code = getattr(getattr(exc, "response", None), "status_code", None)
        detail = f"HTTP {code}" if code is not None else "HTTPError"
        raise ExternalModelError(f"Le serveur a refusé la requête ({detail}) ; vérifier son état et le protocole officiel") from exc
    except (requests.RequestException, ValueError, TypeError) as exc:
        raise ExternalModelError(f"Réponse HTTP/JSON inexploitable : {type(exc).__name__}") from exc


def _flatten_prediction_payload(payload: Any, model: str) -> dict[str, Any]:
    """Conserve les prédictions et sous-informations associées sans inventer leur unité.

    Ne convertit pas automatiquement une probabilité en probabilité de toxicité.
    """
    if isinstance(payload, dict) and payload.get('status') in ('running', 'pending', 'queued'):
        raise ExternalModelError("Prédiction encore en cours chez le fournisseur")
    if isinstance(payload, dict) and payload.get('error'):
        raise ExternalModelError("Le serveur a signalé une erreur")
    result = {}

    def collect(obj: Any, prefix: str = '', depth: int = 0):
        if len(result) >= 600 or depth > 6:
            return
        if isinstance(obj, dict):
            for k, v in list(obj.items())[:750]:
                if k in ('SMILES', 'smiles', 'status', 'job_id', 'taskId'):
                    continue
                key = f'{prefix}.{k}' if prefix else str(k)
                collect(v, key, depth+1)
        elif isinstance(obj, list):
            for i, v in enumerate(obj[:3]):
                collect(v, f'{prefix}[{i}]', depth+1)
        elif isinstance(obj, (int, float, bool)) and str(obj).lower() not in ('nan','inf','-inf'):
            result[prefix[:135]] = obj
        elif isinstance(obj, str) and obj.strip() and len(obj)<125:
            # conserver valeurs qualitatives mais pas les messages HTML/erreur
            if obj.lower() not in ('none', 'null', '-') and not obj.startswith('<'):
                result[prefix[:135]] = obj.strip()

    collect(payload)
    # Deux nomenclatures Deep-PK existent :
    #   ancien format : Predictions_absorption_hia
    #   format API réel : [Absorption/Human Intestinal Absorption] Predictions
    # Une clé de ligne '0' est un identifiant, pas l'absence de résultats.
    # Ne déclarer l'exécution réussie que si au moins une véritable prédiction est présente.
    if model == 'Deep-PK':
        def field_kind(key: str) -> str | None:
            leaf = key.split('.')[-1].strip()
            if re.match(r'^(?:Predictions|Probability|Interpretation)_[A-Za-z0-9]', leaf, re.I):
                return leaf.split('_', 1)[0].lower()
            m = re.search(r'\[[^\]\r\n]+\]\s+(Predictions|Probability|Interpretation)$', leaf, re.I)
            return m.group(1).lower() if m else None
        result = {key:value for key,value in result.items() if field_kind(key)}
        if not any(field_kind(key) == 'predictions' for key in result):
            result = {}
    if not result:
        raise ExternalModelError('Aucune prédiction exploitable reçue ; API peut être indisponible ou avoir changé')
    return result


# Conserver les identifiants permet de relancer la consultation sans créer un
# nouveau calcul à chaque recherche. On ne sauvegarde pas les SMILES en clair.
_DEEP_PK_JOB_LOCK = threading.Lock()
_DEEP_PK_SUBMIT_LOCK = threading.Lock()
_DEEP_PK_RESULTS_LOCK = threading.Lock()
_DEEP_PK_URL = 'https://biosig.lab.uq.edu.au/deeppk/api/predict'


def _deep_pk_job_file() -> Path:
    return Path(os.getenv('DEEP_PK_JOB_FILE', str(Path(__file__).resolve().parent / '.deeppk_jobs.json')))


def _deep_pk_results_file() -> Path:
    # All file keys are salted only by SHA-256 of SMILES; we never write SMILES to disk.
    return Path(os.getenv('DEEP_PK_RESULTS_FILE', str(Path(__file__).resolve().parent / '.deeppk_results.json')))


def _deep_pk_result_ttl() -> int:
    try:
        days = int(os.getenv('DEEP_PK_RESULTS_DAYS', '7'))
    except (TypeError, ValueError):
        days = 7
    return max(1, min(30, days)) * 86400


def _deep_pk_cached_result(smiles: str) -> dict[str, Any] | None:
    with _DEEP_PK_RESULTS_LOCK:
        try:
            doc = json.loads(_deep_pk_results_file().read_text(encoding='utf-8'))
            item = doc.get(_deep_pk_job_key(smiles)) if isinstance(doc, dict) else None
            if (isinstance(item, dict) and isinstance(item.get('predictions'), dict)
                    and item['predictions'] and 0 <= time.time() - float(item.get('saved', 0)) < _deep_pk_result_ttl()):
                return item['predictions']
        except (OSError, ValueError, TypeError):
            pass
    return None


def _deep_pk_save_result(smiles: str, predictions: dict[str, Any]) -> None:
    """Cache completed predictions only; atomic write, no SMILES in the file."""
    path = _deep_pk_results_file()
    with _DEEP_PK_RESULTS_LOCK:
        try:
            doc = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
            if not isinstance(doc, dict):
                doc = {}
        except (OSError, ValueError):
            doc = {}
        now = time.time()
        keep = {}
        for key, value in doc.items():
            if not isinstance(value, dict):
                continue
            try:
                if 0 <= now - float(value.get('saved', 0)) < _deep_pk_result_ttl():
                    keep[key] = value
            except (ValueError, TypeError):
                continue
        keep[_deep_pk_job_key(smiles)] = {'saved': now, 'predictions': predictions}
        if len(keep) > 200:
            keep = dict(sorted(keep.items(), key=lambda kv: kv[1]['saved'], reverse=True)[:200])
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + '.tmp')
            tmp.write_text(json.dumps(keep, ensure_ascii=False), encoding='utf-8')
            tmp.replace(path)
        except OSError as exc:
            LOGGER.warning('Cache Deep-PK non sauvegardé : %s', type(exc).__name__)


def _deep_pk_job_key(smiles: str) -> str:
    return hashlib.sha256(smiles.encode('utf-8')).hexdigest()


def _deep_pk_saved_job(smiles: str) -> str | None:
    with _DEEP_PK_JOB_LOCK:
        try:
            item = json.loads(_deep_pk_job_file().read_text(encoding='utf-8')).get(_deep_pk_job_key(smiles))
            if not isinstance(item, dict) or time.time() - float(item.get('created', 0)) > 7*86400:
                return None
            job = item.get('job_id')
            return job if isinstance(job, str) and 0 < len(job) <= 150 else None
        except (OSError, ValueError, TypeError):
            return None


def _deep_pk_save_job(smiles: str, job_id: str | None) -> None:
    with _DEEP_PK_JOB_LOCK:
        path = _deep_pk_job_file()
        try:
            data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
            if not isinstance(data, dict):
                data = {}
        except (OSError, ValueError):
            data = {}
        fresh = {}
        for k, v in data.items():
            if not isinstance(v, dict):
                continue
            try:
                age = time.time() - float(v.get('created', 0))
                if 0 <= age < 7*86400:
                    fresh[k] = v
            except (TypeError, ValueError):
                continue
        data = fresh
        key = _deep_pk_job_key(smiles)
        if job_id:
            data[key] = {'job_id': job_id, 'created': time.time()}
        else:
            data.pop(key, None)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        except OSError:
            LOGGER.warning('Impossible de sauvegarder le job_id Deep-PK dans %s', path)


def _deep_pk_parse_nested(value: Any, *, depth: int = 0) -> Any:
    """Décoder les réponses Deep-PK doublement encodées (JSON dans du JSON)."""
    if depth > 7:
        return value
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned.startswith(('{', '[')):
            try:
                return _deep_pk_parse_nested(json.loads(cleaned), depth=depth+1)
            except (ValueError, TypeError):
                pass
    if isinstance(value, dict):
        return {k: _deep_pk_parse_nested(v, depth=depth+1) for k,v in value.items()}
    if isinstance(value, list):
        return [_deep_pk_parse_nested(v, depth=depth+1) for v in value]
    return value


def _deep_pk_extract(payload: Any) -> dict[str, Any]:
    payload = _deep_pk_parse_nested(payload)
    if isinstance(payload, dict):
        st = str(payload.get('status', '')).strip().lower()
        if st in ('failed', 'error', 'cancelled', 'canceled') or payload.get('error'):
            raise ExternalModelError(f'Deep-PK signale un échec de calcul (statut : {st or "error"})')
        if st in ('running', 'pending', 'queued', 'processing', 'in_progress', 'submitted', 'waiting', 'serializing'):
            return {}
    try:
        return _flatten_prediction_payload(payload, 'Deep-PK')
    except ExternalModelError as exc:
        # Les API peuvent répondre « completed » sans livrer les résultats
        # dans le même objet. Le diagnostic cite les champs reçus, sans
        # inventer de propriétés pharmacocinétiques.
        keys = ', '.join(map(str, list(payload)[:10])) if isinstance(payload, dict) else type(payload).__name__
        raise ExternalModelError(f'Deep-PK : aucun endpoint de prédiction reconnu (champs reçus : {keys[:110]}).') from exc


def _deep_pk_poll(client, job_id: str) -> Any:
    """L'exemple officiel utilise GET avec multipart ; repli querystring si refus."""
    try:
        return _json_response(client.get(_DEEP_PK_URL, files={'job_id': (None, job_id)}, timeout=(8,25)))
    except ExternalModelError as exc:
        if not any(f'HTTP {code}' in str(exc) for code in ('400','405','422')):
            raise
        return _json_response(client.get(_DEEP_PK_URL, params={'job_id': job_id}, timeout=(8,25)))


def deep_pk(smiles: str, *, session=None, wait_seconds: float | None = None) -> dict[str, Any]:
    """Get actual predictions or raise DeepPKPending (not failure).

    Every retry first reuses a saved job ID. A completed result is persisted for
    seven days to avoid needless new jobs after a server/app restart.
    """
    if os.getenv('USE_DEEP_PK', '0') != '1':
        raise ExternalModelError('Désactivé (USE_DEEP_PK=0)')
    cached = _deep_pk_cached_result(smiles)
    if cached:
        return cached
    client = session or requests.Session()
    job_id = _deep_pk_saved_job(smiles)
    try:
        if not job_id:
            # Prevent simultaneous requests for the same SMILES from submitting
            # duplicate jobs. Check the on-disk mapping again under the lock.
            with _DEEP_PK_SUBMIT_LOCK:
                job_id = _deep_pk_saved_job(smiles)
                if not job_id:
                    response = client.post(_DEEP_PK_URL,
                        files={'smiles': (None, smiles), 'pred_type': (None, 'admet')}, timeout=(8, 30))
                    task = _deep_pk_parse_nested(_json_response(response))
                    if not isinstance(task, dict) or not isinstance(task.get('job_id'), str) or not task['job_id']:
                        raise ExternalModelError('Deep-PK n’a pas retourné de job_id : soumission non confirmée')
                    job_id = task['job_id']
                    if len(job_id) > 150:
                        raise ExternalModelError('Job ID Deep-PK invalide')
                    _deep_pk_save_job(smiles, job_id)

        try:
            configured_wait = float(os.getenv('DEEP_PK_WAIT_SECONDS', '12')) if wait_seconds is None else float(wait_seconds)
        except (TypeError, ValueError):
            configured_wait = 12.0
        deadline = time.monotonic() + max(0.0, min(25.0, configured_wait))
        last_unrecognized = None
        while True:
            answer = _deep_pk_poll(client, job_id)
            try:
                outcome = _deep_pk_extract(answer)
            except ExternalModelError as exc:
                # An API response with an unknown shape is not automatically
                # interpreted as a queued calculation.
                if 'aucun endpoint' not in str(exc):
                    if 'échec de calcul' in str(exc):
                        _deep_pk_save_job(smiles, None)
                    raise
                last_unrecognized = str(exc)
                outcome = {}
            if outcome:
                _deep_pk_save_result(smiles, outcome)
                _deep_pk_save_job(smiles, None)
                return outcome
            if time.monotonic() >= deadline:
                break
            time.sleep(min(3.0, max(0.0, deadline - time.monotonic())))
        if last_unrecognized:
            raise ExternalModelError(last_unrecognized + ' Job conservé pour réessai ; vérifier l’API officielle.')
        raise DeepPKPending(job_id)
    except requests.RequestException as exc:
        raise ExternalModelError(f'Deep-PK inaccessible ({type(exc).__name__}) ; job conservé si soumis') from exc


def admetlab3(smiles: str, *, session=None) -> dict[str, Any]:
    """Tentative opt-in avec le endpoint de prédiction unitaire documenté.

    Le service signale des indisponibilités. Le schéma actuel n'a pas pu être
    validé en direct, donc toute réponse non exploitable est notée comme erreur.
    """
    if os.getenv('USE_ADMETLAB3','0') != '1':
        raise ExternalModelError('Désactivé (USE_ADMETLAB3=0)')
    client = session or requests.Session()
    url = 'https://admetlab3.scbdd.com/api/single/admet'
    try:
        response = client.post(url, json={'SMILES':smiles}, timeout=(8,35))
        payload = _json_response(response)
        if isinstance(payload, dict) and payload.get('code') not in (None, 0, 200, '200'):
            raise ExternalModelError('Service ADMETlab : statut applicatif non réussi')
        predictions = _flatten_prediction_payload(payload, 'ADMETlab 3.0')
        # Ne pas compter id/état comme propriétés ADMET.
        predictions = {k:v for k,v in predictions.items() if not k.lower().endswith(('code','.id','.status'))}
        recognized_terms = ('absorption', 'distribution', 'metabolism', 'excretion', 'toxicity',
                            'caco', 'herg', 'ames', 'cytochrome', 'cyp', 'bbb', 'dili',
                            'clearance', 'h-l', 'hia', 'mdck', 'lipinski', 'logp', 'tpsa')
        predictions = {k:v for k,v in predictions.items() if any(term in k.lower() for term in recognized_terms)}
        if not predictions:
            raise ExternalModelError('Réponse sans endpoints ADMET identifiables : protocole à vérifier')
        return predictions
    except requests.RequestException as exc:
        raise ExternalModelError(f'ADMETlab inaccessible ({type(exc).__name__})') from exc
