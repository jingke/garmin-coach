"""FastAPI 入口：对外 REST API，供 Web 前端和将来的移动端共用。

本地开发：uvicorn app.main:app --reload --port 8000
"""
from datetime import date as date_cls

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from . import analysis, coach, config, service, storage

app = FastAPI(title="Garmin Coach API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DB = config.DB_PATH
storage.init_db(DB)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "last_sync": storage.get_meta(DB, "last_sync"),
        "llm_configured": coach.is_configured(),
        "garmin_configured": bool(config.GARMIN_EMAIL and config.GARMIN_PASSWORD),
        "garmin_is_cn": config.GARMIN_IS_CN,
    }


@app.post("/api/sync")
def sync(activity_limit: int = Query(50, le=200), daily_days: int = Query(14, le=60)):
    """从 Garmin 拉取最新数据落库。注意：别频繁调用（Garmin 有限流）。"""
    try:
        return service.sync_all(DB, activity_limit, daily_days)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Garmin 同步失败: {e}")


@app.get("/api/activities")
def activities(limit: int = Query(50, le=200), offset: int = Query(0, ge=0)):
    return {"items": storage.list_activities(DB, limit, offset)}


@app.get("/api/activities/{activity_id}")
def activity_detail(activity_id: int):
    raw = storage.get_activity(DB, activity_id)
    if raw is None:
        raise HTTPException(status_code=404, detail="活动不存在")
    return raw


@app.get("/api/daily")
def daily(days: int = Query(14, le=90)):
    return {"items": storage.list_daily(DB, days)}


@app.get("/api/analysis/summary")
def analysis_summary():
    acts = storage.list_activities(DB, limit=200)
    daily_rows = storage.list_daily(DB, days=30)
    return analysis.summarize(acts, daily_rows)


@app.post("/api/coach/advice")
def coach_advice():
    """生成 AI 建议。当天已有缓存则直接返回，不调用 LLM。"""
    today = date_cls.today().isoformat()
    cached = storage.get_advice(DB, today)
    if cached:
        return {"date": today, "summary": cached["summary"], "advice": cached["content"], "cached": True}

    acts = storage.list_activities(DB, limit=200)
    daily_rows = storage.list_daily(DB, days=30)
    if not acts and not daily_rows:
        raise HTTPException(status_code=400, detail="还没有数据，请先 POST /api/sync")
    summary = analysis.summarize(acts, daily_rows)
    try:
        advice = coach.get_advice(summary)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LLM 调用失败: {e}")
    storage.save_advice(DB, today, summary, advice)
    return {"date": today, "summary": summary, "advice": advice, "cached": False}


@app.post("/api/coach/advice/regenerate")
def coach_advice_regenerate():
    """强制重新生成当天建议（覆盖缓存）。"""
    today = date_cls.today().isoformat()
    acts = storage.list_activities(DB, limit=200)
    daily_rows = storage.list_daily(DB, days=30)
    if not acts and not daily_rows:
        raise HTTPException(status_code=400, detail="还没有数据，请先 POST /api/sync")
    summary = analysis.summarize(acts, daily_rows)
    try:
        advice = coach.get_advice(summary)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LLM 调用失败: {e}")
    storage.save_advice(DB, today, summary, advice)
    return {"date": today, "summary": summary, "advice": advice, "cached": False}


@app.get("/api/coach/advice")
def get_advice_by_date(date: str):
    """取指定日期的 AI 建议。"""
    row = storage.get_advice(DB, date)
    if not row:
        raise HTTPException(status_code=404, detail="该日期暂无 AI 建议")
    return {"date": row["date"], "summary": row["summary"], "advice": row["content"], "cached": True}


@app.get("/api/coach/advice/calendar")
def advice_calendar(month: str):
    """返回指定月份（YYYY-MM）有 AI 建议的日期列表。"""
    dates = storage.list_advice_dates(DB, month)
    return {"month": month, "dates": dates}
