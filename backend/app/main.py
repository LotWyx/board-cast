from fastapi import FastAPI

from app.routes import admin, auth, board_dialog, job_events

app = FastAPI(title="BoardCast")
app.include_router(auth.router)
app.include_router(board_dialog.router)
app.include_router(job_events.router)
app.include_router(admin.router)
