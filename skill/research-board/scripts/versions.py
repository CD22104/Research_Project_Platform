"""Which version a record belongs to, and which versions the user has set aside.

A project moves from one version of its plan to the next (versions/<id>.md). The documents, attempts,
questions and claim cards of an earlier version stay, but the user can set a version aside in the console
("版本存档"): its records are folded away on the pages, and a claim card of it that goes out of date is no
longer something to act on. This is only about what is shown and asked for: no record is changed, the
project's own status (project.json) and its standing entry have nothing to do with it.

A record's version comes from the links the records already have:
    document, figure   its own "version" field; else its "about": v:<version>, t:<track> (the track's
                       from_version), a:<attempt> (the attempt's track)
    track              from_version
    attempt            its track's
    question           its "about" (as a document's); else its parent question's
    claim card         its question's; else the one version all its evidence runs' attempts belong to
A record with none of these belongs to the whole project and is never set aside with a version.

Pure: nothing here reads files or raises on badly written records.
"""

ARCHIVE = "存档"                 # the mark a version gets in marks.jsonl ({"version", "mark": "存档" | null})
KINDS = ("docs", "figures", "tracks", "attempts", "questions", "claims")   # what annotate() gives a "version"


def _meta(rec):
    m = rec.get("meta") if isinstance(rec, dict) else None
    return m if isinstance(m, dict) else {}


def _id(rec):
    i = _meta(rec).get("id")
    return i if isinstance(i, str) and i else None


def archived_versions(d):
    """The ids of the versions set aside: marked 存档 in the console (d["version_marks"]), with a version file,
    and not the project's current version (a mark on it, or on a version that is gone, does nothing)."""
    marks = d.get("version_marks") if isinstance(d.get("version_marks"), dict) else {}
    known = {_id(v) for v in d.get("versions") or []}
    current = (d.get("project") or {}).get("current_version") if isinstance(d.get("project"), dict) else None
    return {i for i in marks if i in known and i != current}


def version_index(d):
    """What version_of() looks things up in: {"versions": ids, "track", "attempt", "run", "question": {id: version}}."""
    versions = {_id(v) for v in d.get("versions") or []} - {None}
    track = {}
    for t in d.get("tracks") or []:
        v = _meta(t).get("from_version")
        if _id(t) and isinstance(v, str) and v in versions:
            track[_id(t)] = v
    attempt, run = {}, {}
    for a in d.get("attempts") or []:
        v = track.get(_meta(a).get("track")) if isinstance(_meta(a).get("track"), str) else None
        if _id(a) and v:
            attempt[_id(a)] = v
            listed = _meta(a).get("runs")
            for r in listed if isinstance(listed, list) else []:
                run[str(r)] = v
    for r in d.get("runs") or []:
        rr = r.get("run") if isinstance(r.get("run"), dict) else {}
        if isinstance(rr.get("attempt"), str) and rr["attempt"] in attempt:
            run[str(rr.get("id") or r.get("id"))] = attempt[rr["attempt"]]
    ix = {"versions": versions, "track": track, "attempt": attempt, "run": run, "question": {}}
    questions = {_id(q): q for q in d.get("questions") or [] if _id(q)}
    for qid in questions:
        seen, q = set(), questions[qid]
        while q is not None and _id(q) not in seen:   # its own about, else the nearest parent's
            seen.add(_id(q))
            v = about_version(_meta(q).get("about"), ix)
            if v:
                ix["question"][qid] = v
                break
            parent = _meta(q).get("parent")
            q = questions.get(parent) if isinstance(parent, str) else None
    return ix


def about_version(about, ix):
    """The version an "about" reference leads to: v:<version>, t:<track>, a:<attempt>; None for the others
    (method steps, task cards, decisions and the whole project belong to no version)."""
    if not isinstance(about, str) or ":" not in about:
        return None
    kind, ref = about.split(":", 1)
    ref = ref.strip()
    if kind == "v":
        return ref if ref in ix["versions"] else None
    return {"t": ix["track"], "a": ix["attempt"]}.get(kind, {}).get(ref)


def version_of(d, kind, rec, ix=None):
    """The id of the version a record belongs to, or None (see the module text).
    kind: "docs", "figures", "tracks", "attempts", "questions" or "claims" (the keys of a scanned project)."""
    ix = ix or version_index(d)
    m = _meta(rec)
    if kind in ("docs", "figures"):
        own = m.get("version")
        if isinstance(own, str) and own.strip():
            return own.strip() if own.strip() in ix["versions"] else None
        return about_version(m.get("about"), ix)
    if kind == "tracks":
        return ix["track"].get(_id(rec))
    if kind == "attempts":
        return ix["attempt"].get(_id(rec))
    if kind == "questions":
        return ix["question"].get(_id(rec))
    if kind == "claims":
        q = m.get("question")
        if isinstance(q, str) and q in ix["question"]:
            return ix["question"][q]
        evidence = [e for e in (m.get("evidence") if isinstance(m.get("evidence"), list) else []) if isinstance(e, str)]
        found = {ix["run"].get(e) for e in evidence}
        return found.pop() if evidence and len(found) == 1 and None not in found else None
    return None


def annotate(d):
    """Give every record of KINDS its "version" (None when it has none). Done once per scan; whether that
    version is set aside is asked when it is needed (archived_versions), since the user can change it between scans."""
    ix = version_index(d)
    for kind in KINDS:
        for rec in d.get(kind) or []:
            if isinstance(rec, dict):
                rec["version"] = version_of(d, kind, rec, ix)
    return d


def is_archived(d, rec, archived=None):
    """Whether a record belongs to a version that is set aside."""
    v = rec.get("version") if isinstance(rec, dict) else None
    return v is not None and v in (archived_versions(d) if archived is None else archived)
