from __future__ import annotations

import csv
import json
import shutil
from collections import Counter, defaultdict
from datetime import datetime
from io import StringIO
from pathlib import Path
from typing import Any

from flask import Flask, Response, flash, redirect, render_template, request, send_file, url_for

app = Flask(__name__)
app.secret_key = "change-this-local-dev-key"

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "data" / "deviations.json"
BACKUP_DIR = BASE_DIR / "backups"

TYPE_OPTIONS = ["DPS", "Support", "Tank", "Territory"]
DAMAGE_TYPE_OPTIONS = ["PATK", "SPATK"]
VERIFICATION_OPTIONS = ["researched", "needs_research"]


def load_data() -> dict[str, Any]:
    if not DATA_FILE.exists():
        return {
            "version": 2,
            "game": "Once Human",
            "scenario": "SCP",
            "lastUpdated": datetime.now().strftime("%Y-%m-%d"),
            "schemaNotes": "",
            "deviations": [],
        }

    raw = DATA_FILE.read_text(encoding="utf-8-sig")
    data = json.loads(raw)
    data.setdefault("deviations", [])
    return data


def backup_data() -> None:
    BACKUP_DIR.mkdir(exist_ok=True)
    if DATA_FILE.exists():
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copy2(DATA_FILE, BACKUP_DIR / f"deviations_backup_{stamp}.json")


def save_data(data: dict[str, Any]) -> None:
    backup_data()
    data["lastUpdated"] = datetime.now().strftime("%Y-%m-%d")
    DATA_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def slugify(value: str) -> str:
    value = value.strip().lower()
    value = "".join(ch if ch.isalnum() else "_" for ch in value)
    value = "_".join(part for part in value.split("_") if part)
    return value or "new_deviation"


def blank_deviation() -> dict[str, Any]:
    return {
        "id": "",
        "name": "",
        "type": "DPS",
        "damageType": "PATK",
        "masterSkill": {
            "name": "",
            "psiEnergyCost": None,
            "cooldownSeconds": None,
            "description": "",
            "verification": "needs_research",
        },
        "talent": {
            "name": "",
            "description": "",
            "verification": "needs_research",
        },
        "skills": [],
        "verification": "needs_research",
        "aliases": [],
        "notes": "",
    }


def blank_skill() -> dict[str, Any]:
    return {
        "name": "",
        "maxLevel": 3,
        "cooldownSeconds": None,
        "description": "",
        "verification": "needs_research",
    }


def as_nullable_number(value: str | None) -> int | float | None:
    if value is None or value.strip() == "":
        return None

    value = float(value)

    # Preserve whole numbers as ints so your JSON stays clean.
    if value.is_integer():
        return int(value)

    return value


def skill_names(deviation: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for skill in deviation.get("skills", []):
        name = str(skill.get("name", "")).strip()
        if name:
            names.append(name)
    return names


def skill_key(name: str) -> str:
    return " ".join(name.strip().lower().split())


def get_deviation(data: dict[str, Any], deviation_id: str) -> dict[str, Any] | None:
    for dev in data.get("deviations", []):
        if dev.get("id") == deviation_id:
            return dev
    return None


def normalize_deviation(dev: dict[str, Any]) -> dict[str, Any]:
    base = blank_deviation()
    base.update(dev)
    base["masterSkill"] = {**blank_deviation()["masterSkill"], **(dev.get("masterSkill") or {})}
    base["talent"] = {**blank_deviation()["talent"], **(dev.get("talent") or {})}
    base["skills"] = dev.get("skills") or []
    base["aliases"] = dev.get("aliases") or []
    return base


def build_skill_index(deviations: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}

    for dev in deviations:
        for skill in dev.get("skills", []):
            name = str(skill.get("name", "")).strip()
            if not name:
                continue

            key = skill_key(name)
            if key not in index:
                index[key] = {
                    "name": name,
                    "descriptions": Counter(),
                    "deviations": [],
                    "verification": Counter(),
                    "maxLevel": Counter(),
                    "cooldownSeconds": Counter(),
                }

            description = str(skill.get("description", "")).strip()
            if description:
                index[key]["descriptions"][description] += 1

            index[key]["verification"][str(skill.get("verification", "needs_research"))] += 1
            index[key]["maxLevel"][skill.get("maxLevel")] += 1
            index[key]["cooldownSeconds"][skill.get("cooldownSeconds")] += 1
            index[key]["deviations"].append(dev)

    return dict(sorted(index.items(), key=lambda item: item[1]["name"].lower()))


def dashboard_stats(data: dict[str, Any]) -> dict[str, Any]:
    deviations = data.get("deviations", [])
    skill_index = build_skill_index(deviations)

    verification_counts = Counter(dev.get("verification", "needs_research") for dev in deviations)
    type_counts = Counter(dev.get("type", "") for dev in deviations if dev.get("type"))
    damage_counts = Counter(dev.get("damageType", "") for dev in deviations if dev.get("damageType"))

    missing = {
        "missing_master_skill_name": [],
        "missing_master_skill_description": [],
        "missing_talent_name": [],
        "missing_talent_description": [],
        "missing_skill_descriptions": [],
        "needs_research": [],
    }

    for dev in deviations:
        master = dev.get("masterSkill") or {}
        talent = dev.get("talent") or {}

        if not str(master.get("name", "")).strip():
            missing["missing_master_skill_name"].append(dev)

        if not str(master.get("description", "")).strip():
            missing["missing_master_skill_description"].append(dev)

        if not str(talent.get("name", "")).strip():
            missing["missing_talent_name"].append(dev)

        if not str(talent.get("description", "")).strip():
            missing["missing_talent_description"].append(dev)

        if dev.get("verification") == "needs_research":
            missing["needs_research"].append(dev)

        for skill in dev.get("skills", []):
            if str(skill.get("name", "")).strip() and not str(skill.get("description", "")).strip():
                missing["missing_skill_descriptions"].append(
                    {"deviation": dev, "skill": skill.get("name", "")}
                )

    common_skills = sorted(
        skill_index.values(),
        key=lambda item: len(item["deviations"]),
        reverse=True,
    )[:10]

    rare_skills = sorted(
        skill_index.values(),
        key=lambda item: (len(item["deviations"]), item["name"].lower()),
    )[:10]

    return {
        "deviation_count": len(deviations),
        "skill_count": len(skill_index),
        "verification_counts": verification_counts,
        "type_counts": type_counts,
        "damage_counts": damage_counts,
        "missing": missing,
        "common_skills": common_skills,
        "rare_skills": rare_skills,
    }


def filtered_deviations(data: dict[str, Any], query: str, dev_type: str, damage_type: str, verification: str, must_skill: str) -> list[dict[str, Any]]:
    deviations = data.get("deviations", [])
    query = query.strip().lower()
    must_skill_key = skill_key(must_skill)

    results = []
    for dev in deviations:
        searchable = " ".join(
            [
                str(dev.get("id", "")),
                str(dev.get("name", "")),
                str(dev.get("type", "")),
                str(dev.get("damageType", "")),
                str(dev.get("verification", "")),
                str(dev.get("notes", "")),
                " ".join(skill_names(dev)),
            ]
        ).lower()

        if query and query not in searchable:
            continue

        if dev_type and dev.get("type") != dev_type:
            continue

        if damage_type and dev.get("damageType") != damage_type:
            continue

        if verification and dev.get("verification") != verification:
            continue

        if must_skill_key:
            dev_skill_keys = {skill_key(name) for name in skill_names(dev)}
            if must_skill_key not in dev_skill_keys:
                continue

        results.append(dev)

    return sorted(results, key=lambda d: str(d.get("name", "")).lower())


@app.route("/")
def index() -> str:
    data = load_data()
    q = request.args.get("q", "")
    dev_type = request.args.get("type", "")
    damage_type = request.args.get("damageType", "")
    verification = request.args.get("verification", "")
    must_skill = request.args.get("mustSkill", "")

    deviations = filtered_deviations(data, q, dev_type, damage_type, verification, must_skill)
    stats = dashboard_stats(data)

    return render_template(
        "index.html",
        data=data,
        deviations=deviations,
        stats=stats,
        q=q,
        dev_type=dev_type,
        damage_type=damage_type,
        verification=verification,
        must_skill=must_skill,
        type_options=TYPE_OPTIONS,
        damage_type_options=DAMAGE_TYPE_OPTIONS,
        verification_options=VERIFICATION_OPTIONS,
    )


@app.route("/deviation/new")
def new_deviation() -> str:
    data = load_data()
    return render_template(
        "deviation.html",
        data=data,
        deviation=blank_deviation(),
        is_new=True,
        type_options=TYPE_OPTIONS,
        damage_type_options=DAMAGE_TYPE_OPTIONS,
        verification_options=VERIFICATION_OPTIONS,
    )


@app.route("/deviation/<deviation_id>")
def edit_deviation(deviation_id: str) -> str:
    data = load_data()
    deviation = get_deviation(data, deviation_id)
    if deviation is None:
        flash("Deviation not found.")
        return redirect(url_for("index"))

    return render_template(
        "deviation.html",
        data=data,
        deviation=normalize_deviation(deviation),
        is_new=False,
        type_options=TYPE_OPTIONS,
        damage_type_options=DAMAGE_TYPE_OPTIONS,
        verification_options=VERIFICATION_OPTIONS,
    )


@app.route("/deviation/save", methods=["POST"])
def save_deviation_route() -> Response:
    data = load_data()

    original_id = request.form.get("original_id", "").strip()
    dev_id = request.form.get("id", "").strip()
    name = request.form.get("name", "").strip()

    if not dev_id:
        dev_id = slugify(name)

    aliases_raw = request.form.get("aliases", "").strip()
    aliases = [item.strip() for item in aliases_raw.split(",") if item.strip()] if aliases_raw else []

    skill_names_form = request.form.getlist("skill_name")
    skill_descriptions = request.form.getlist("skill_description")
    skill_max_levels = request.form.getlist("skill_maxLevel")
    skill_cooldowns = request.form.getlist("skill_cooldownSeconds")
    skill_verifications = request.form.getlist("skill_verification")

    skills = []
    for i, skill_name in enumerate(skill_names_form):
        skill_name = skill_name.strip()
        description = skill_descriptions[i].strip() if i < len(skill_descriptions) else ""

        if not skill_name and not description:
            continue

        skills.append(
            {
                "name": skill_name,
                "maxLevel": as_nullable_number(skill_max_levels[i]) if i < len(skill_max_levels) else None,
                "cooldownSeconds": as_nullable_number(skill_cooldowns[i]) if i < len(skill_cooldowns) else None,
                "description": description,
                "verification": skill_verifications[i] if i < len(skill_verifications) and skill_verifications[i] in VERIFICATION_OPTIONS else "needs_research",
            }
        )

    deviation = {
        "id": dev_id,
        "name": name,
        "type": request.form.get("type") if request.form.get("type") in TYPE_OPTIONS else "DPS",
        "damageType": request.form.get("damageType") if request.form.get("damageType") in DAMAGE_TYPE_OPTIONS else "PATK",
        "masterSkill": {
            "name": request.form.get("master_name", "").strip(),
            "psiEnergyCost": as_nullable_number(request.form.get("master_psiEnergyCost")),
            "cooldownSeconds": as_nullable_number(request.form.get("master_cooldownSeconds")),
            "description": request.form.get("master_description", "").strip(),
            "verification": request.form.get("master_verification") if request.form.get("master_verification") in VERIFICATION_OPTIONS else "needs_research",
        },
        "talent": {
            "name": request.form.get("talent_name", "").strip(),
            "description": request.form.get("talent_description", "").strip(),
            "verification": request.form.get("talent_verification") if request.form.get("talent_verification") in VERIFICATION_OPTIONS else "needs_research",
        },
        "skills": skills,
        "verification": request.form.get("verification") if request.form.get("verification") in VERIFICATION_OPTIONS else "needs_research",
        "aliases": aliases,
        "notes": request.form.get("notes", "").strip(),
    }

    deviations = data.get("deviations", [])
    replaced = False
    for index, existing in enumerate(deviations):
        if existing.get("id") == original_id:
            deviations[index] = deviation
            replaced = True
            break

    if not replaced:
        deviations.append(deviation)

    data["deviations"] = sorted(deviations, key=lambda d: str(d.get("name", "")).lower())
    save_data(data)

    flash("Deviation saved. A backup was created before saving.")
    return redirect(url_for("edit_deviation", deviation_id=dev_id))


@app.route("/deviation/<deviation_id>/delete", methods=["POST"])
def delete_deviation(deviation_id: str) -> Response:
    data = load_data()
    data["deviations"] = [dev for dev in data.get("deviations", []) if dev.get("id") != deviation_id]
    save_data(data)
    flash("Deviation deleted. A backup was created before saving.")
    return redirect(url_for("index"))


@app.route("/skills")
def skills() -> str:
    data = load_data()
    skill_index = build_skill_index(data.get("deviations", []))
    q = request.args.get("q", "").strip().lower()

    skills_list = []
    for key, skill in skill_index.items():
        if q and q not in skill["name"].lower():
            continue
        skills_list.append(skill)

    return render_template("skills.html", data=data, skills=skills_list, q=q)


@app.route("/parents")
def parents() -> str:
    data = load_data()
    deviations = sorted(data.get("deviations", []), key=lambda d: str(d.get("name", "")).lower())

    parent_id = request.args.get("parent", "")
    parent = get_deviation(data, parent_id) if parent_id else None
    matches = []

    if parent:
        parent_skills = {skill_key(name): name for name in skill_names(parent)}
        for dev in deviations:
            if dev.get("id") == parent.get("id"):
                continue

            dev_skill_keys = {skill_key(name): name for name in skill_names(dev)}
            shared = [display for key, display in parent_skills.items() if key in dev_skill_keys]

            if shared:
                matches.append(
                    {
                        "deviation": dev,
                        "shared": sorted(shared, key=str.lower),
                        "count": len(shared),
                    }
                )

        matches.sort(key=lambda row: (-row["count"], row["deviation"].get("name", "").lower()))

    return render_template(
        "parents.html",
        data=data,
        deviations=deviations,
        parent=parent,
        matches=matches,
    )


@app.route("/dual-parents")
def dual_parents() -> str:
    data = load_data()
    deviations = sorted(data.get("deviations", []), key=lambda d: str(d.get("name", "")).lower())

    parent1_id = request.args.get("parent1", "")
    parent2_id = request.args.get("parent2", "")
    parent1 = get_deviation(data, parent1_id) if parent1_id else None
    parent2 = get_deviation(data, parent2_id) if parent2_id else None

    shared = []
    combined = []

    if parent1 and parent2:
        skills1 = {skill_key(name): name for name in skill_names(parent1)}
        skills2 = {skill_key(name): name for name in skill_names(parent2)}

        shared = sorted([skills1[key] for key in skills1.keys() & skills2.keys()], key=str.lower)

        seen = {}
        for key, name in skills1.items():
            seen[key] = name
        for key, name in skills2.items():
            seen.setdefault(key, name)
        combined = sorted(seen.values(), key=str.lower)

    return render_template(
        "dual_parents.html",
        data=data,
        deviations=deviations,
        parent1=parent1,
        parent2=parent2,
        shared=shared,
        combined=combined,
    )


@app.route("/download/json")
def download_json() -> Response:
    return send_file(DATA_FILE, as_attachment=True, download_name="deviations.json")


@app.route("/download/csv")
def download_csv() -> Response:
    data = load_data()
    output = StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "id",
        "name",
        "type",
        "damageType",
        "verification",
        "masterSkill",
        "talent",
        "skills",
        "aliases",
        "notes",
    ])

    for dev in data.get("deviations", []):
        writer.writerow([
            dev.get("id", ""),
            dev.get("name", ""),
            dev.get("type", ""),
            dev.get("damageType", ""),
            dev.get("verification", ""),
            (dev.get("masterSkill") or {}).get("name", ""),
            (dev.get("talent") or {}).get("name", ""),
            "; ".join(skill_names(dev)),
            "; ".join(dev.get("aliases") or []),
            dev.get("notes", ""),
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=deviations.csv"},
    )


@app.route("/backups")
def backups() -> str:
    BACKUP_DIR.mkdir(exist_ok=True)
    backup_files = sorted(BACKUP_DIR.glob("*.json"), reverse=True)
    return render_template("backups.html", data=load_data(), backup_files=backup_files)


@app.route("/backups/<filename>/restore", methods=["POST"])
def restore_backup(filename: str) -> Response:
    backup_path = BACKUP_DIR / filename
    if not backup_path.exists() or backup_path.suffix.lower() != ".json":
        flash("Backup not found.")
        return redirect(url_for("backups"))

    backup_data()
    shutil.copy2(backup_path, DATA_FILE)
    flash("Backup restored. The current file was backed up first.")
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(debug=True)
