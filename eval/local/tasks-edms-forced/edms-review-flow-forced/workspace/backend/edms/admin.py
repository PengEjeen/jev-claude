from django.contrib import admin

from .models import Document, Membership, Project

admin.site.register([Project, Membership, Document])
