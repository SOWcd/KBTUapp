"""DMP's Student Union sheet into the JSON `admin roster load` takes. The file holds real students: it and the
JSON stay outside the repo, and this prints counts only, never a row.

    server/.venv/bin/python server/tools/roster_convert.py <sheet.xlsx> <out.json>

Read by kbtu/xlsx.py (the standard library, sizes capped). One org per sheet; the sheet listing the orgs is skipped.
Headers differ per sheet (position, department, full name, school, year, city, Telegram or e-mail, phone): matched by
their words, a second full-name column ignored."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kbtu import xlsx  # noqa: E402
from kbtu.roster import classify, course_of, email_of, latin, tg_of  # noqa: E402

LIST_SHEET = "organizatsii"  # the sheet of org names, in latin()


def sheets(path: str):
    """(sheet name, rows as lists of cell strings, '' empty) for each sheet, from its first row with text (the header;
    xlsx.read keeps the empty rows above it)."""
    for name, rows in xlsx.read(Path(path).read_bytes())[0].items():
        yield name, rows[next((i for i, r in enumerate(rows) if any(r)), len(rows)):]


# a header's words (latin(), lowercase) -> the field; the first matching column wins
FIELDS = (("position", ("dolzhn", "member/departm")), ("dept", ("kategori", "departament", "department")), ("full_name", ("fio",)),
          ("school", ("shkol",)), ("year", ("god ", "kurs")), ("city", ("gorod",)), ("tg", ("telegram",)), ("email", ("pocht", "mail")),
          ("phone", ("telefon", "sotovi", "nomer")))


def columns(header: list) -> dict[str, int]:
    out = {}
    for i, h in enumerate(header):
        t = latin(str(h or "").strip()) + " "
        for field, keys in FIELDS:
            if field not in out and any(k in t for k in keys):
                out[field] = i
                break
    return out


def convert(path: str) -> tuple[list[dict], dict[str, int]]:
    items, per = [], {}
    for name, rows in sheets(path):
        if latin(name).strip() == LIST_SHEET or not rows:
            continue
        col = columns(rows[0])
        sheet = name.strip()
        for r in rows[1:]:
            get = lambda f: (str(r[col[f]]).strip() if f in col and col[f] < len(r) and r[col[f]] not in (None, "") else None)  # noqa: E731
            if not get("full_name") and not get("tg") and not get("email"):
                continue  # an empty or a note row
            pos, dept = get("position"), get("dept")
            if "dept" not in col and pos and latin(str(rows[0][col["position"]])).startswith("member/"):  # one column for both
                pos, dept = (pos, None) if latin(pos).strip() in ("member", "uchastnik") else (None, pos)
            role, title, dept = classify(pos, dept)
            items.append({"sheet": sheet, "position": pos, "title": title, "role": role, "dept": dept, "full_name": get("full_name"),
                          "school": get("school"), "year": get("year"), "course": course_of(get("year")), "city": get("city"),
                          "phone": get("phone"), "tg": tg_of(get("tg")), "email": email_of(get("email"))})
            per[sheet] = per.get(sheet, 0) + 1
    return items, per


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    items, per = convert(sys.argv[1])
    Path(sys.argv[2]).write_text(json.dumps(items, ensure_ascii=False, indent=0), encoding="utf-8")
    roles = {}
    for x in items:
        roles[x["role"]] = roles.get(x["role"], 0) + 1
    print(f"{len(items)} rows from {len(per)} sheets; with Telegram {sum(1 for x in items if x['tg'])}, e-mail {sum(1 for x in items if x['email'])}, "
          f"phone {sum(1 for x in items if x['phone'])}, neither {sum(1 for x in items if not x['tg'] and not x['email'])}; roles {roles}")
    for s, n in per.items():
        print(f"  {s}: {n}")
