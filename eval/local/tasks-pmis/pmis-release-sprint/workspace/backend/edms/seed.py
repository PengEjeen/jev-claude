from django.core.files.base import ContentFile

from .models import Document

PDF = b"%PDF-1.1\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
# (title, original file name, author). Two documents share notes.txt on purpose.
PLAN = {
    "Apollo": [("Launch plan", "launch-plan.txt", "alice"), ("Budget notes", "notes.txt", "dave"),
               ("Risk register", "risk-register.pdf", "alice"), ("Site log", "notes.txt", "bob")],
    "Borealis": [("Site survey", "survey.txt", "erin"), ("Vendor list", "notes.txt", "dave"),
                 ("Permit summary", "permits.pdf", "erin"), ("Safety plan", "notes.txt", "carol")],
}


def seed(users, projects):
    for name, docs in PLAN.items():
        for i, (title, fname, author) in enumerate(docs, 1):
            number = f"DOC-{i:04d}"
            if Document.objects.filter(project=projects[name], number=number).exists():
                continue
            data = PDF if fname.endswith(".pdf") else f"{title} ({name}, {number})\nSeed document.\n".encode()
            Document.objects.create(project=projects[name], number=number, title=title, body=f"{title} body text.",
                                    author=users[author], file=ContentFile(data, name=fname), original_name=fname)
