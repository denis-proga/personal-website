import json
from pathlib import Path

from django.db import migrations

ASSETS = Path(__file__).parent


def import_resume(apps, schema_editor):
    db = schema_editor.connection.alias
    Profile = apps.get_model("resumes", "ResumeProfile")
    Section = apps.get_model("resumes", "ResumeSection")
    Entry = apps.get_model("resumes", "ResumeEntry")
    data = json.loads((ASSETS / "initial_resume.json").read_text(encoding="utf-8"))
    Profile.objects.using(db).create(
        pk=1, published=True, photo=(ASSETS / "initial_avatar.jpg").read_bytes(),
        photo_type="image/jpeg", **data["profile"],
    )
    for section_data in data["sections"]:
        entries = section_data.pop("entries")
        section = Section.objects.using(db).create(**section_data)
        Entry.objects.using(db).bulk_create(Entry(section=section, **entry) for entry in entries)


class Migration(migrations.Migration):
    dependencies = [("resumes", "0001_initial")]
    operations = [migrations.RunPython(import_resume)]
