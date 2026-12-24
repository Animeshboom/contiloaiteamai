"""Sectioned reports: the built-in templates and the plain-text body made from a report's sections.

A sectioned report keeps `narrative["doc"] = {template, sections: [{id, enabled, text, note}], original}`.
`text` is editable wording, `note` an optional addition, and the facts under each section are read from
the report's stored metrics snapshot, so editing never changes a figure. No database change is needed.
"""
from app.core.errors import ValidationFailed

SECTIONS = {
    "summary": "Executive Summary", "overview": "Daily Production Overview", "achievements": "Key Achievements",
    "attendance": "Team Attendance", "projects": "Project-wise Progress", "artists": "Artist-wise Performance",
    "completed": "Completed Work", "in_progress": "Work in Progress", "pending_reviews": "Pending Reviews",
    "delayed": "Delayed Assignments", "blockers": "Blockers and Risks", "remarks": "Management Remarks",
    "next_plan": "Next Working Day Plan",
}
_TEXT = {"summary", "achievements", "blockers", "remarks", "next_plan"}  # sections with editable wording

# An external reader never gets names, attendance, delays or internal risks.
CLIENT_ALLOWED = ("summary", "achievements", "projects", "completed", "remarks", "next_plan")

TEMPLATES = [
    {"id": "standard", "name": "Standard Production Report", "audience": "Management",
     "description": "Balanced daily production report.", "sections": list(SECTIONS)},
    {"id": "executive", "name": "Executive Summary", "audience": "Senior management",
     "description": "Short, high-level report.",
     "sections": ["summary", "overview", "achievements", "blockers", "remarks", "next_plan"]},
    {"id": "department", "name": "Detailed Department Report", "audience": "Department heads",
     "description": "Detailed team and artist performance.",
     "sections": ["summary", "overview", "attendance", "artists", "projects", "completed", "in_progress",
                  "pending_reviews", "delayed", "remarks"]},
    {"id": "client", "name": "Client Update", "audience": "External clients",
     "description": "Concise external update without names, attendance or internal risks.",
     "sections": ["summary", "projects", "completed", "next_plan"]},
    {"id": "risk", "name": "Production Risk Report", "audience": "Producers",
     "description": "Delays, blockers, pending reviews and risks.",
     "sections": ["summary", "delayed", "pending_reviews", "blockers", "remarks", "next_plan"]},
    {"id": "attendance", "name": "Attendance & Team Report", "audience": "Team leads and HR",
     "description": "Attendance, availability and artist performance.",
     "sections": ["summary", "attendance", "artists", "remarks"]},
    {"id": "custom", "name": "Custom Report", "audience": "Your choice",
     "description": "Start with a summary and switch on what you need.", "sections": ["summary"]},
]
_BY_ID = {t["id"]: t for t in TEMPLATES}
FOOTER = "\n\n—\n"


def template(template_id: str) -> dict:
    if template_id not in _BY_ID:
        raise ValidationFailed("Unknown report template")
    return _BY_ID[template_id]


def client_summary(m: dict) -> str:
    t = m["totals"]
    return (f"{t['scenes_submitted']} scene(s) were submitted and {t['scenes_approved']} approved "
            f"across {t['projects_worked_on']} project(s).")


def _wording(template_id: str, m: dict, narrative: dict) -> dict[str, str]:
    """The generated text for each editable section."""
    if template_id == "client":
        return {"summary": client_summary(m)}
    bullets = lambda xs: "\n".join(f"• {x}" for x in xs or [])  # noqa: E731
    return {"summary": narrative.get("summary", ""), "achievements": bullets(narrative.get("highlights")),
            "blockers": bullets(narrative.get("concerns"))}


def build(template_id: str, m: dict, narrative: dict) -> dict:
    wanted = template(template_id)["sections"]
    text = _wording(template_id, m, narrative)
    order = wanted + [s for s in SECTIONS if s not in wanted and (template_id != "client" or s in CLIENT_ALLOWED)]
    return {"template": template_id, "original": text,
            "sections": [{"id": s, "enabled": s in wanted, "text": text.get(s, ""), "note": ""} for s in order]}


def rewrite(doc: dict, m: dict, narrative: dict) -> dict:
    """New generated wording; notes, order, switches and hand-written sections stay."""
    text = _wording(doc["template"], m, narrative)
    return {**doc, "original": text,
            "sections": [{**s, "text": text.get(s["id"], s["text"])} for s in doc["sections"]]}


def edit(doc: dict, sections: list[dict] | None, template_id: str | None) -> dict:
    """Apply the editor's order, switches and text. Sections left out are kept, switched off."""
    if template_id and template_id != doc["template"]:
        template(template_id)
        if "client" in (template_id, doc["template"]):
            raise ValidationFailed("Client Update has its own wording. Generate a new report to use or leave it.")
        doc = {**doc, "template": template_id}
    if sections is None:
        return doc
    allowed = set(CLIENT_ALLOWED) if doc["template"] == "client" else set(SECTIONS)
    ids = [s["id"] for s in sections]
    if len(ids) != len(set(ids)) or not set(ids) <= allowed:
        raise ValidationFailed("Those sections are not available in this report")
    kept = [{**s, "enabled": False} for s in doc["sections"] if s["id"] not in ids]
    return {**doc, "sections": sections + kept}


def facts(section_id: str, m: dict, attendance_lines) -> list[str]:
    t = m["totals"]
    artists = m.get("artists", [])
    slot = lambda r: (f"• {r['project']} · {r['title']} — {r['artist']} "  # noqa: E731
                      f"(due {r['deadline']}, {r['status'].replace('_', ' ')})")
    if section_id == "overview":
        return [f"Assignments distributed: {t['assignments_distributed']} · Active: {t['assignments_active']} · "
                f"Projects worked on: {t['projects_worked_on']}",
                f"Scenes assigned: {t['scenes_assigned']} · Submitted: {t['scenes_submitted']} · "
                f"Approved: {t['scenes_approved']} · Rejected: {t['scenes_rejected']}",
                f"Pending reviews: {t['pending_reviews']} · Incomplete (due today): {t['incomplete_assignments']} · "
                f"Delayed: {t['delayed_assignments']}"]
    if section_id == "attendance":
        return [x[2:] for x in attendance_lines(m)[2:]]  # without the blank line and heading
    if section_id == "projects":
        return [f"• {p['code']} {p['title']}: active {p['assignments_active']}, new {p['assignments_distributed']}, "
                f"submitted {p['scenes_submitted']}, approved {p['scenes_approved']}, rejected {p['scenes_rejected']}"
                for p in m.get("projects", [])]
    if section_id == "artists":
        return [f"• {a['name']} — {a['attendance'].replace('_', ' ')}: active {a['active_assignments']}, "
                f"submitted {a['scenes_submitted']}, approved {a['scenes_approved']}, "
                f"rejected {a['scenes_rejected']}, pending {a['pending_reviews']}, delayed {a['delayed_assignments']}"
                for a in artists]
    if section_id == "completed":
        return [f"• {p['code']} {p['title']}: {p['scenes_approved']} scene(s) approved"
                for p in m.get("projects", []) if p["scenes_approved"]]
    if section_id == "in_progress":
        missed = [slot(r) for r in m.get("incomplete_assignments", [])]
        return ([f"• {a['name']}: {a['active_assignments']} open assignment(s)"
                 for a in artists if a["active_assignments"]]
                + (["Due today, not done:", *missed] if missed else []))
    if section_id == "pending_reviews":
        return [f"• {a['name']}: {a['pending_reviews']} submission(s) awaiting review"
                for a in artists if a["pending_reviews"]]
    if section_id == "delayed":
        return [slot(r) for r in m.get("delayed_assignments", [])]
    if section_id == "blockers":
        return [f"• {a['name']} (note): {a['work_note']}" for a in artists if a.get("work_note")]
    return []


def view(doc: dict, m: dict, attendance_lines) -> list[dict]:
    """What the editor and preview show: each section with its title and its facts."""
    client = doc["template"] == "client"
    return [{**s, "title": SECTIONS[s["id"]], "editable": s["id"] in _TEXT,
             "facts": [] if client and s["id"] == "blockers" else facts(s["id"], m, attendance_lines),
             "original": doc["original"].get(s["id"], "")} for s in doc["sections"]]


def render(doc: dict, m: dict, header: list[str], footer: str, attendance_lines) -> str:
    lines = list(header)
    for s in view(doc, m, attendance_lines):
        if not s["enabled"]:
            continue
        content = [s["text"].strip()] if s["text"].strip() else []
        content += [f"  {x}" for x in s["facts"]]
        content += [s["note"].strip()] if s["note"].strip() else []
        if content:  # an empty heading says nothing
            lines += ["", s["title"].upper(), *content]
    return "\n".join(lines) + FOOTER + footer
