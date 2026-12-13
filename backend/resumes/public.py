from django.db.models import Prefetch

from .models import ResumeEntry, ResumeSection

LANGUAGES = ("es", "ru", "uk", "en", "de")


def resume_language(value):
    base = value.lower().split("-")[0]
    return base if base in LANGUAGES else LANGUAGES[0]


def localized(obj, field, language):
    for code in dict.fromkeys((language, *LANGUAGES)):
        value = (getattr(obj, f"{field}_{code}") or "").strip()
        if value:
            return value
    return ""


def public_entry(entry, language, layout):
    title = localized(entry, "title", language)
    description = localized(entry, "description", language)
    if layout in {"list", "tags", "levels"}:
        if not title:
            return None
        return {"id": entry.pk, "title": title, "subtitle": localized(entry, "subtitle", language)}
    if layout in {"text", "note"}:
        return {"id": entry.pk, "description": description or title} if description or title else None
    record = {
        "title": title,
        "subtitle": localized(entry, "subtitle", language),
        "period": localized(entry, "period", language),
        "description": description,
        "bullets": [line.strip() for line in localized(entry, "bullets", language).splitlines() if line.strip()],
    }
    return {"id": entry.pk, **record} if any(record.values()) else None


def public_resume(profile, language):
    sections = ResumeSection.objects.filter(visible=True).prefetch_related(
        Prefetch("entries", queryset=ResumeEntry.objects.filter(visible=True))
    )
    blocks = []
    for section in sections:
        entries = [
            record for entry in section.entries.all()
            if (record := public_entry(entry, language, section.layout))
        ]
        if entries:
            blocks.append({
                "id": section.pk,
                "heading": localized(section, "heading", language),
                "column": section.column,
                "layout": section.layout,
                "entries": entries,
            })

    return {
        "available": True,
        "language": language,
        "name": localized(profile, "name", language),
        "role": localized(profile, "role", language),
        "location": localized(profile, "location", language),
        "email": profile.email,
        "phone": profile.phone,
        "hasPhoto": bool(profile.photo_type),
        "sections": blocks,
    }
