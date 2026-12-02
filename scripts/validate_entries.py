#!/usr/bin/env python3
"""
validate_entries.py — Gunble Dictionnaire GOUN
================================================
Script de validation des entrées YAML du dictionnaire
contre le JSON Schema officiel.

Usage:
    python scripts/validate_entries.py                        # valide toutes les entrées
    python scripts/validate_entries.py data/entries/goun-alo-001.yaml  # valide une entrée

Dépendances:
    pip install pyyaml jsonschema

"""

import sys
import json
import os
import glob
from pathlib import Path

try:
    import yaml
    import jsonschema
    from jsonschema import validate, ValidationError
except ImportError:
    print("[ERREUR] Dépendances manquantes. Exécutez : pip install pyyaml jsonschema")
    sys.exit(1)


# lecture rapide (analyseur C) quand il est disponible
yaml.safe_load = lambda s: yaml.load(s, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))

# Chemins relatifs depuis la racine du projet
ROOT = Path(__file__).parent.parent
SCHEMA_PATH = ROOT / "schema" / "entry.schema.json"
PHRASE_SCHEMA_PATH = ROOT / "schema" / "phrase.schema.json"
ENTRIES_DIR = ROOT / "data" / "entries"
PHRASES_DIR = ROOT / "data" / "phrases"
WARNINGS: list = []  # remarques non bloquantes, affichées dans le bilan


def load_schema(path: Path = SCHEMA_PATH):
    """Charge un JSON Schema de validation."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def schema_for(filepath: Path, schemas: dict) -> dict:
    """Choisit le schéma selon le dossier : data/phrases -> phrase, sinon entrée."""
    return schemas["phrase"] if "phrases" in filepath.resolve().parts else schemas["entry"]


def validate_entry(filepath: Path, schema: dict) -> tuple[bool, list]:
    """
    Valide un fichier YAML d'entrée contre le schéma.
    Retourne (succès: bool, erreurs: list[str])
    """
    errors = []

    # Chargement YAML
    try:
        with open(filepath, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except yaml.YAMLError as e:
        return False, [f"Erreur YAML : {e}"]

    # Validation JSON Schema
    try:
        validate(instance=data, schema=schema)
    except ValidationError as e:
        errors.append(f"Champ '{'.'.join(str(p) for p in e.path)}' : {e.message}")
        return False, errors

    # Validations supplémentaires (métier)
    errors += _extra_validations(data, filepath)

    return len(errors) == 0, errors


def _extra_validations(data: dict, filepath: Path) -> list[str]:
    """
    Validations métier supplémentaires non couvertes par le JSON Schema.
    """
    errors = []

    # L'ID doit correspondre au nom de fichier
    expected_filename = f"{data.get('id', '')}.yaml"
    if filepath.name != expected_filename:
        errors.append(
            f"Le nom de fichier '{filepath.name}' ne correspond pas à l'ID '{data.get('id')}' "
            f"(attendu : '{expected_filename}')"
        )

    # Vérifier que headword_ascii ne contient que des caractères valides
    hw_ascii = data.get("headword_ascii", "")
    if hw_ascii and not hw_ascii.replace("_", "").isalnum():
        errors.append(f"headword_ascii '{hw_ascii}' contient des caractères non autorisés")

    # Vérifier que chaque sens a au moins un exemple
    # (pour une proposition, la preuve peut venir d'un corpus aligné : simple avertissement)
    for sense in data.get("senses", []):
        if not sense.get("examples"):
            msg = (f"Le sens #{sense.get('id')} n'a pas d'exemples. "
                   "Au moins un exemple est fortement recommandé.")
            if data.get("status") in ("proposed", "review"):
                WARNINGS.append(f"{filepath.name} : {msg}")
            else:
                errors.append(msg)

    # Vérifier la cohérence de created_at / updated_at
    meta = data.get("metadata", {})
    if meta:
        created = meta.get("created_at")
        updated = meta.get("updated_at")
        if created and updated and updated < created:
            errors.append(
                f"updated_at ({updated}) est antérieur à created_at ({created})"
            )

    return errors


def main():
    schemas = {"entry": load_schema(SCHEMA_PATH), "phrase": load_schema(PHRASE_SCHEMA_PATH)}

    # Déterminer les fichiers à valider
    if len(sys.argv) > 1:
        files = [Path(p) for p in sys.argv[1:]]
    else:
        files = list(ENTRIES_DIR.glob("*.yaml")) + list(PHRASES_DIR.glob("*.yaml"))

    if not files:
        print(f"[ATTENTION] Aucun fichier trouvé dans {ENTRIES_DIR} ni {PHRASES_DIR}")
        sys.exit(0)

    print(f"\n[INFO] Validation de {len(files)} entrée(s)...\n")
    print("-" * 60)

    ok_count = 0
    error_count = 0

    for filepath in sorted(files):
        success, errors = validate_entry(filepath, schema_for(filepath, schemas))
        name = f"{filepath.parent.name}/{filepath.name}"

        if success:
            print(f"  [OK] {name}")
            ok_count += 1
        else:
            print(f"  [ERREUR] {name}")
            for err in errors:
                print(f"      → {err}")
            error_count += 1

    print("-" * 60)
    for w in WARNINGS:
        print(f"  [AVERTISSEMENT] {w}")
    print(f"\n[BILAN] Résultats : {ok_count} valide(s), {error_count} erreur(s)\n")

    if error_count > 0:
        sys.exit(1)
    else:
        print("[SUCCES] Toutes les entrées sont valides !\n")
        sys.exit(0)


if __name__ == "__main__":
    main()
