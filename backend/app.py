"""Local launcher only. Production uses backend.api and backend.game separately."""

import os
from contextlib import asynccontextmanager
from fastapi.staticfiles import StaticFiles
from .api import api_life, register_api
from .game import router, run_world
from .common import ROOT, application


@asynccontextmanager
async def lifespan(app):
    app.state.guests = os.getenv("BAY_GUESTS", "1") == "1"
    async with api_life(app), run_world(app.state):
        yield


app = application("Breeze Bay Local", lifespan)
register_api(app)
app.include_router(router)
app.mount("/assets", StaticFiles(directory=ROOT / "assets"))
app.mount(
    "/admin", StaticFiles(directory=ROOT / "dist/admin", html=True, check_dir=False)
)
app.mount("/", StaticFiles(directory=ROOT / "dist/game", html=True, check_dir=False))
