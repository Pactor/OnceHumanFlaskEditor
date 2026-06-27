# OnceHumanFlaskEditor

A local Flask editor and research tool for your Once Human SCP deviation JSON file.

## Install

Open Command Prompt in this folder and run:

```cmd
py -m pip install -r requirements.txt
```

If `py` does not work, try:

```cmd
python -m pip install -r requirements.txt
```

## Run

```cmd
py app.py
```

or:

```cmd
python app.py
```

Then open:

```text
http://127.0.0.1:5000
```

## Features

- Edit, add, and delete deviations.
- Dropdowns for repeated values:
  - type: DPS, Support, Tank, Territory
  - damageType: PATK, SPATK
  - verification: researched, needs_research
- Search by name, ID, notes, type, verification, and skills.
- Filter by type, damage type, verification, and required skill.
- Parent skill match search.
- Dual parent comparison.
- Skill browser.
- Research dashboard.
- JSON download.
- CSV export.
- Automatic backups before every save/delete/restore.

## Data

Main data file:

```text
data/deviations.json
```

Backups:

```text
backups/
```

## Notes

This is designed for local use. Do not put this on a public web server without adding login/security first.
