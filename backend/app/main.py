"""FastAPI 入口：对外 REST API，供 Web 前端和将来的移动端共用。

本地开发：uvicorn app.main:app --reload --port 8000
"""
from datetime import date as date_cls

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from . import analysis, auth, coach, config, ratelimit, service, storage, wechat_mp, wecom

app = FastAPI(
    title="Garmin Coach API",
    version="0.1.0",
    dependencies=[Depends(auth.require_auth)],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DB = config.DB_PATH
storage.init_db(DB)
auth.DB = DB

login_limiter = ratelimit.RateLimiter(per_minute=20)
advice_limiter = ratelimit.RateLimiter(per_minute=20)


@app.post("/api/wechat/login", dependencies=[Depends(login_limiter.dependency("login"))])
def wechat_login(body: dict):
    """微信小程序登录：code 换 openid，签发 token。公开接口（白名单）。"""
    code = (body or {}).get("code", "")
    if not code:
        raise HTTPException(status_code=400, detail="缺少 code")
    openid = auth.exchange_code(code)
    auth.bind_or_check_openid(DB, openid)
    if not config.AUTH_SECRET:
        raise HTTPException(status_code=503, detail="后端未配置 AUTH_SECRET")
    return {"token": auth.issue_token(openid)}


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "last_sync": storage.get_meta(DB, "last_sync"),
        "llm_configured": coach.is_configured(),
        "garmin_configured": bool(config.GARMIN_EMAIL and config.GARMIN_PASSWORD),
        "garmin_is_cn": config.GARMIN_IS_CN,
    }


@app.get("/api/wechat/mp/callback")
def wechat_mp_verify(echostr: str = "", signature: str = "", timestamp: str = "", nonce: str = ""):
    """公众号开发者模式 URL 验证：验签后原样返回 echostr。公开接口（微信服务器调用）。"""
    if not wechat_mp.check_signature(signature, timestamp, nonce):
        raise HTTPException(status_code=403, detail="验签失败")
    return Response(content=echostr, media_type="text/plain")


@app.post("/api/wechat/mp/callback")
async def wechat_mp_callback(request: Request, signature: str = "", timestamp: str = "", nonce: str = ""):
    """公众号消息回调：被动回复须 5 秒内返回，超时微信会重试，故同步快速返回。"""
    if not wechat_mp.check_signature(signature, timestamp, nonce):
        raise HTTPException(status_code=403, detail="验签失败")
    try:
        msg = wechat_mp.parse_message(await request.body())
    except Exception:
        return Response(content="success", media_type="text/plain")
    reply = wechat_mp.handle_message(msg)
    if not reply:
        return Response(content="success", media_type="text/plain")
    xml = wechat_mp.build_text_reply(msg["FromUserName"], msg["ToUserName"], reply)
    return Response(content=xml, media_type="text/xml")


@app.get("/api/wecom/callback")
def wecom_verify(
    echostr: str = "",
    signature: str = "",
    msg_signature: str = "",
    timestamp: str = "",
    nonce: str = "",
):
    """企业微信回调 URL 验证。加密模式下 echostr 是 AES 密文，解密后原样返回。"""
    sig = signature or msg_signature
    if not wecom.check_callback_signature(sig, timestamp, nonce, echostr):
        raise HTTPException(status_code=403, detail="验签失败")
    if config.WECOM_ENCODING_AES_KEY:
        try:
            return Response(content=wecom.decrypt(echostr, check_receiveid=False), media_type="text/plain")
        except Exception:
            raise HTTPException(status_code=403, detail="echostr 解密失败")
    return Response(content=echostr, media_type="text/plain")


@app.post("/api/wecom/callback")
async def wecom_callback(
    request: Request,
    background: BackgroundTasks,
    signature: str = "",
    msg_signature: str = "",
    timestamp: str = "",
    nonce: str = "",
):
    """企业微信消息回调。加密模式：解密后回 success，回复走应用消息主动推送
    （被动响应包加密成本更高，且推送链路正是产品主路径，顺路真机验证）。
    明文模式：直接构造 XML 被动回复。"""
    body = (await request.body()).decode("utf-8", "ignore")
    if config.WECOM_ENCODING_AES_KEY:
        try:
            encrypt_b64 = wecom.parse_message(body.encode("utf-8"))["Encrypt"]
        except Exception:
            return Response(content="success", media_type="text/plain")
        sig = msg_signature or signature
        if not wecom.check_callback_signature(sig, timestamp, nonce, encrypt_b64):
            raise HTTPException(status_code=403, detail="验签失败")
        try:
            msg = wecom.parse_message(wecom.decrypt(encrypt_b64).encode("utf-8"))
        except Exception:
            return Response(content="success", media_type="text/plain")
        reply = wecom.handle_message(msg)
        if reply:
            background.add_task(wecom.send_text, msg["FromUserName"], reply)
        return Response(content="success", media_type="text/plain")
    try:
        msg = wecom.parse_message(body.encode("utf-8"))
    except Exception:
        return Response(content="success", media_type="text/plain")
    if not wecom.check_callback_signature(signature, timestamp, nonce, body):
        raise HTTPException(status_code=403, detail="验签失败")
    reply = wecom.handle_message(msg)
    if not reply:
        return Response(content="success", media_type="text/plain")
    xml = wecom.build_text_reply(msg["FromUserName"], msg["ToUserName"], reply)
    return Response(content=xml, media_type="text/xml")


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


@app.get("/api/analysis/weekly-trend")
def weekly_trend(weeks: int = Query(12, ge=1, le=26)):
    """近 N 周训练量趋势 + 最近 4 周心率区间分布（仪表盘图表数据源）。"""
    acts = storage.list_activities(DB, limit=500)
    all_weeks = analysis.weekly_volume(acts)
    return {
        "weeks": all_weeks[-weeks:],
        "zones": analysis.weekly_zone_distribution(acts, weeks=4),
    }


@app.post("/api/coach/advice", dependencies=[Depends(advice_limiter.dependency("advice"))])
def coach_advice():
    """生成 AI 建议：总是调 LLM 生成新建议并按日期存档（当天已有则覆盖）。

    每次点击都拿到基于最新数据的分析；created_at 保留首次生成时间，
    updated_at 记录最近一次生成。历史可通过 GET /api/coach/advice?date= 与日历视图检索。
    """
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
    row = storage.get_advice(DB, today)
    return {"date": today, "summary": summary, "advice": advice, "updated_at": row["updated_at"]}


@app.get("/api/coach/advice")
def get_advice_by_date(date: str):
    """取指定日期的 AI 建议。"""
    row = storage.get_advice(DB, date)
    if not row:
        raise HTTPException(status_code=404, detail="该日期暂无 AI 建议")
    return {
        "date": row["date"],
        "summary": row["summary"],
        "advice": row["content"],
        "updated_at": row["updated_at"],
    }


@app.get("/api/coach/advice/calendar")
def advice_calendar(month: str):
    """返回指定月份（YYYY-MM）有 AI 建议的日期列表。"""
    dates = storage.list_advice_dates(DB, month)
    return {"month": month, "dates": dates}
