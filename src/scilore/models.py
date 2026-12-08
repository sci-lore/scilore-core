"""Domain vocabulary: entity types, link types, statuses.

Link types are open (any snake_case string is accepted) — the list below is the
recommended vocabulary that UIs and agents are offered first.
"""

ENTITY_TYPES = ("paper", "dataset", "benchmark", "code", "project", "idea", "venue", "person")

NOTE_FOLDERS = {
    "paper": "papers",
    "dataset": "datasets",
    "benchmark": "benchmarks",
    "code": "code",
    "project": "projects",
    "idea": "ideas",
    "venue": "venues",
    "person": "people",
}

READ_STATUSES = ("to-read", "reading", "read", "cited")
REVIEW_STATES = ("accepted", "proposed")

# from -> to semantics, e.g. paper --evaluated_on--> benchmark
LINK_TYPES = {
    "in_project": "belongs to project",
    "evaluated_on": "evaluated on (data: metric, value)",
    "uses": "uses",
    "improves": "improves on",
    "refutes": "refutes",
    "cites": "cites",
    "introduces": "introduces (dataset / benchmark / code)",
    "implements": "code implements paper",
    "authored_by": "authored by person",
    "published_at": "published at venue",
    "target_venue": "project / idea targets venue",
    "inspired_by": "idea inspired by",
    "related": "related to",
    "mentions": "mentioned in a note via [[...]] (managed automatically)",
}

# Venue important dates (F13)
VENUE_DATES = ("abstract_deadline", "deadline", "notification", "camera_ready", "event_start", "event_end")

# --- per-type fields --------------------------------------------------------------
# Stored in entities.data. Drives the web form/card, CLI hints and MCP tool descriptions.
# kind: text | url | date | number | select | list | textarea
# Common columns (title, tags, note, links) exist for every type; `read_status` only for papers;
# `source` ("where did it come from") only for things you find, not things you create.

def F(key: str, label: str, kind: str = "text", options: tuple[str, ...] = (), hint: str = "") -> dict:
    return {"key": key, "label": label, "kind": kind, "options": list(options), "hint": hint}


TYPE_FIELDS: dict[str, list[dict]] = {
    "paper": [
        F("authors", "Authors", "list"),
        F("year", "Year", "number"),
        F("venue", "Venue"),
        F("url", "URL", "url"),
        F("abstract", "Abstract", "textarea"),
    ],
    "project": [
        F("status", "Status", "select", ("planning", "active", "writing", "submitted", "paused", "done")),
        F("kind", "Kind", "select", ("paper", "thesis", "supervision", "course", "grant", "tool", "other")),
        F("goal", "Goal (one line)", "text"),
        F("deadline", "Own deadline", "date"),
        F("collaborators", "Collaborators", "list", hint="names, comma separated"),
        F("repo", "Repository", "url"),
    ],
    "idea": [
        F("stage", "Stage", "select", ("raw", "exploring", "promising", "parked", "became project", "dropped")),
        F("question", "Research question", "textarea"),
        F("effort", "Effort", "select", ("S", "M", "L", "XL")),
        F("impact", "Impact", "select", ("low", "medium", "high")),
    ],
    "dataset": [
        F("url", "URL", "url"),
        F("hf_id", "Hugging Face ID", "text", hint="org/name"),
        F("languages", "Languages", "list"),
        F("size", "Size", "text", hint="e.g. 300k queries"),
        F("license", "License"),
        F("description", "Description", "textarea"),
    ],
    "benchmark": [
        F("url", "URL", "url"),
        F("metrics", "Main metrics", "list", hint="nDCG@10, Recall@100"),
        F("tasks", "Tasks", "list"),
        F("leaderboard", "Leaderboard", "url"),
        F("description", "Description", "textarea"),
    ],
    "code": [
        F("url", "Repository URL", "url"),
        F("language", "Language"),
        F("license", "License"),
        F("description", "Description", "textarea"),
    ],
    "venue": [
        F("kind", "Kind", "select", ("conference", "workshop", "journal", "summer school", "other")),
        F("url", "Website", "url"),
        F("location", "Location"),
        F("rank", "Rank", "text", hint="CORE A*, Q1…"),
        F("abstract_deadline", "Abstract deadline", "date"),
        F("deadline", "Paper deadline", "date"),
        F("notification", "Notification", "date"),
        F("camera_ready", "Camera-ready", "date"),
        F("event_start", "Event start", "date"),
        F("event_end", "Event end", "date"),
    ],
    "person": [
        F("role", "Role", "select", ("author", "colleague", "student", "supervisor", "reviewer", "other")),
        F("affiliation", "Affiliation"),
        F("homepage", "Homepage", "url"),
        F("orcid", "ORCID", "text", hint="0000-0000-0000-0000"),
        F("openalex", "OpenAlex ID", "text"),
    ],
}

HAS_SOURCE = {"paper", "dataset", "benchmark", "code"}
INBOX_BY_DEFAULT = {"paper", "dataset", "benchmark", "code"}
