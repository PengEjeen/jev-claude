"""Builds the single NinjaAPI and mounts every module router. Feature work never edits this file."""
from ninja import NinjaAPI

from core.api import router as core_router
from core.auth import SessionAuth
from core.errors import register_handlers
from edms.api import router as edms_router
from meetings.api import router as meetings_router
from safety.api import router as safety_router
from schedule.api import router as schedule_router

api = NinjaAPI(auth=SessionAuth(), docs_url=None)
register_handlers(api)
for _router in (core_router, edms_router, schedule_router, safety_router, meetings_router):
    api.add_router("", _router)
