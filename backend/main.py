"""Insight Copilot API (FastAPI).  Run from the backend folder:  uvicorn main:app --reload

GET  /api/health    is the AI on, which tables exist
GET  /api/schema    tables, columns, row counts and what each table holds
GET  /api/examples  example questions for the page
POST /api/ask       Planner -> SQL Analyst -> Reporter, with the SQL, rows, chart and follow-ups
"""
import logging
import os
import re
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import agents
import dataset
import llm
import runner

API_KEY = os.environ.get("GROQ_API_KEY", "")
log = logging.getLogger("copilot")
DB = Path(os.environ.get("DATA_DB") or Path(__file__).resolve().parents[1] / "data" / "bangkok.db")
PER_MINUTE = 6                     # questions per visitor per minute (each one is ~3 AI calls)
CACHE: "OrderedDict[str, dict]" = OrderedDict()
CACHE_SIZE, CACHE_SECONDS = 300, 6 * 3600
HITS: dict = {}


def model(messages):
    """The AI call used by every agent (replaced by a script in tests)."""
    return llm.chat(messages, API_KEY)


@asynccontextmanager
async def lifespan(app):
    runner.ensure_db(DB)                          # the repo ships the database xz-compressed
    dataset.install()
    yield


app = FastAPI(title="Insight Copilot", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("ALLOWED_ORIGINS", "*").split(","),
                   allow_methods=["GET", "POST"], allow_headers=["*"])


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=400)
    history: list[list[str]] = Field(default_factory=list, max_length=3)


def visitor(request: Request):
    return (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()


@app.get("/api/health")
def health():
    return {"ok": True, "ai": bool(API_KEY), "models": llm.MODELS, "dataset": dataset.NAME,
            "tables": list(runner.schema(DB)) if DB.exists() else []}


@app.get("/api/schema")
def schema():
    return {t: {**info, "about": dataset.DESCRIBE.get(t, "")} for t, info in runner.schema(DB).items()}


@app.get("/api/examples")
def examples():
    return dataset.EXAMPLES


@app.post("/api/ask")
def ask(body: AskIn, request: Request):
    who, now = visitor(request), time.time()
    HITS[who] = [t for t in HITS.get(who, []) if now - t < 60] + [now]
    if len(HITS[who]) > PER_MINUTE:
        raise HTTPException(429, "That's a lot of questions in a minute. Wait a moment and try again.")
    question = body.question.strip()
    key = re.sub(r"\s+", " ", question.lower()) if not body.history else None
    if key and key in CACHE and now - CACHE[key]["at"] < CACHE_SECONDS:
        CACHE.move_to_end(key)
        return {**CACHE[key]["out"], "cached": True}
    if not API_KEY:
        raise HTTPException(503, "The owner hasn't added a GROQ_API_KEY yet.")
    history = [(h[0][:300], h[1][:400]) for h in body.history if len(h) == 2]     # keeps prompts small
    try:
        out = agents.ask(question, DB, model, history)
    except llm.Busy as e:
        raise HTTPException(503, str(e))
    except Exception:
        log.exception("ask failed")                       # shows up in the Render logs; the user gets a short message
        raise HTTPException(502, "The AI service didn't answer. Please try again in a moment.")
    if key and all(s.get("ok") for s in out["steps"]):
        CACHE[key] = {"at": now, "out": out}
        while len(CACHE) > CACHE_SIZE:
            CACHE.popitem(last=False)
    return {**out, "cached": False}


@app.get("/")
def root():
    return {"name": "Insight Copilot", "docs": "/docs", "health": "/api/health"}
