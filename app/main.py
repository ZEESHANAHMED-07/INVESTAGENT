from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.graph.builder import graph

app = FastAPI(title="InvestAgent")


class ResearchRequest(BaseModel):
    query: str = Field(min_length=3, max_length=500)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/research")
def research(req: ResearchRequest):
    try:
        result = graph.invoke({"query": req.query})
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Graph execution failed: {e}")
    return result