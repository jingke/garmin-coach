"""FastAPI 入口：对外 REST API，供 Web 前端和将来的移动端共用。

本地开发：uvicorn app.main:app --reload --port 8000
"""
from contextlib import asynccontextmanager
from datetime import date as date_cls
from typing import Literal

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from . import analysis, auth, coach, config, exporting, garmin_client, push, ratelimit, service, storage, wechat_mp, wecom


@asynccontextmanager
async def lifespan(app: FastAPI):
    if config.WECOM_DAILY_PUSH and config.WECOM_OWNER_ID:
        import asyncio
        task = asyncio.create_task(push.scheduler_loop(DB))
        yield
        task.cancel()
    else:
        yield


app = FastAPI(
    title="Garmin Coach API",
    version="0.1.0",
    dependencies=[Depends(auth.require_auth)],
    lifespan=lifespan,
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
def sync(
    activity_limit: int = Query(50, le=200),
    daily_days: int = Query(14, le=60),
    user_id: str = Depends(auth.current_user),
):
    """从 Garmin 拉取最新数据落库。注意：别频繁调用（Garmin 有限流）。"""
    # 老部署的单 token 目录只允许 owner（或本地匿名用户）兜底使用，
    # 避免未绑定用户拿到管理员的 Garmin 会话
    owner = storage.get_meta(DB, "wechat_openid")
    allow_legacy = user_id == config.ANON_USER or (owner is not None and user_id == owner)
    try:
        client = garmin_client.get_client(user_id, allow_legacy=allow_legacy)
    except garmin_client.NotBoundError:
        raise HTTPException(status_code=428, detail="请先绑定 Garmin 账号（仪表盘顶部引导入口）")
    try:
        return service.sync_all(DB, activity_limit, daily_days, client=client, user_id=user_id)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        push.alert_sync_failure(str(e))
        raise HTTPException(status_code=502, detail=f"Garmin 同步失败: {e}")


@app.get("/api/activities")
def activities(
    limit: int = Query(50, le=200),
    offset: int = Query(0, ge=0),
    user_id: str = Depends(auth.current_user),
):
    return {"items": storage.list_activities(DB, limit, offset, user_id)}


@app.get("/api/activities/{activity_id}")
def activity_detail(activity_id: int, user_id: str = Depends(auth.current_user)):
    raw = storage.get_activity(DB, activity_id, user_id)
    if raw is None:
        raise HTTPException(status_code=404, detail="活动不存在")
    return raw


@app.get("/api/daily")
def daily(days: int = Query(14, le=90), user_id: str = Depends(auth.current_user)):
    return {"items": storage.list_daily(DB, days, user_id)}


@app.get("/api/analysis/summary")
def analysis_summary(user_id: str = Depends(auth.current_user)):
    acts = storage.list_activities(DB, limit=200, user_id=user_id)
    daily_rows = storage.list_daily(DB, days=30, user_id=user_id)
    return analysis.summarize(acts, daily_rows)


@app.get("/api/analysis/weekly-trend")
def weekly_trend(weeks: int = Query(12, ge=1, le=26), user_id: str = Depends(auth.current_user)):
    """近 N 周训练量趋势 + 最近 4 周心率区间分布（仪表盘图表数据源）。"""
    acts = storage.list_activities(DB, limit=500, user_id=user_id)
    all_weeks = analysis.weekly_volume(acts)
    return {
        "weeks": all_weeks[-weeks:],
        "zones": analysis.weekly_zone_distribution(acts, weeks=4),
    }


@app.get("/api/analysis/recovery")
def analysis_recovery(days: int = Query(14, ge=1, le=60), user_id: str = Depends(auth.current_user)):
    """近 N 天恢复度序列 + 今日恢复评分（评分规则见 analysis.recovery_score）。"""
    rows = storage.list_daily(DB, days=days, user_id=user_id, include_raw=True)
    return analysis.recovery_series(list(reversed(rows)))


@app.get("/api/analysis/weekly-report")
def analysis_weekly_report(user_id: str = Depends(auth.current_user)):
    """rolling 最近 7 天周报数据（含环比），小程序分享卡数据源。"""
    acts = storage.list_activities(DB, limit=500, user_id=user_id)
    daily_rows = storage.list_daily(DB, days=14, user_id=user_id)
    plan_row = storage.get_plan(DB, date_cls.today().isoformat(), user_id)
    return analysis.weekly_report(
        acts, daily_rows, plan_items=plan_row["plan"] if plan_row else None,
    )


@app.post("/api/coach/advice", dependencies=[Depends(advice_limiter.dependency("advice"))])
def coach_advice(user_id: str = Depends(auth.current_user)):
    """生成 AI 建议：总是调 LLM 生成新建议并按日期存档（当天已有则覆盖）。

    每次点击都拿到基于最新数据的分析；created_at 保留首次生成时间，
    updated_at 记录最近一次生成。历史可通过 GET /api/coach/advice?date= 与日历视图检索。
    """
    today = date_cls.today().isoformat()
    acts = storage.list_activities(DB, limit=200, user_id=user_id)
    daily_rows = storage.list_daily(DB, days=30, user_id=user_id)
    if not acts and not daily_rows:
        raise HTTPException(status_code=400, detail="还没有数据，请先 POST /api/sync")
    summary = analysis.summarize(acts, daily_rows)
    try:
        advice = coach.get_advice(summary)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LLM 调用失败: {e}")
    storage.save_advice(DB, today, summary, advice, user_id)
    row = storage.get_advice(DB, today, user_id)
    return {"date": today, "summary": summary, "advice": advice, "updated_at": row["updated_at"]}


@app.get("/api/coach/advice")
def get_advice_by_date(date: str, user_id: str = Depends(auth.current_user)):
    """取指定日期的 AI 建议。"""
    row = storage.get_advice(DB, date, user_id)
    if not row:
        raise HTTPException(status_code=404, detail="该日期暂无 AI 建议")
    return {
        "date": row["date"],
        "summary": row["summary"],
        "advice": row["content"],
        "updated_at": row["updated_at"],
    }


@app.get("/api/coach/advice/calendar")
def advice_calendar(month: str, user_id: str = Depends(auth.current_user)):
    """返回指定月份（YYYY-MM）有 AI 建议的日期列表。"""
    dates = storage.list_advice_dates(DB, month, user_id)
    return {"month": month, "dates": dates}


# ---- 四期：训练计划（课表） ----


class PlanItemUpdate(BaseModel):
    date: str
    status: Literal["done", "skipped"]


def _plan_regen_quota(user_id: str, today: str) -> None:
    """配额钩子：按用户按日限制课表生成次数，超限 429（商业化预留）。"""
    key = f"plan_regen:{user_id}:{today}"
    count = int(storage.get_meta(DB, key) or 0)
    if count >= config.PLAN_REGEN_LIMIT_PER_DAY:
        raise HTTPException(
            status_code=429,
            detail=f"今日课表生成次数已用完（{config.PLAN_REGEN_LIMIT_PER_DAY} 次）",
        )
    storage.set_meta(DB, key, str(count + 1))


@app.post("/api/coach/plan", dependencies=[Depends(advice_limiter.dependency("plan"))])
def coach_plan(user_id: str = Depends(auth.current_user)):
    """生成/重生成本周课表：LLM 输出 JSON 课表落 training_plans；

    输出非 JSON 时降级为文本建议（存 advice 表），不报错。
    """
    today = date_cls.today().isoformat()
    acts = storage.list_activities(DB, limit=200, user_id=user_id)
    daily_rows = storage.list_daily(DB, days=30, user_id=user_id)
    if not acts and not daily_rows:
        raise HTTPException(status_code=400, detail="还没有数据，请先 POST /api/sync")
    summary = analysis.summarize(acts, daily_rows)
    if not coach.is_configured():
        raise HTTPException(status_code=400, detail="未配置 LLM_API_KEY，请在 backend/.env 中填写")
    _plan_regen_quota(user_id, today)
    try:
        raw = coach.get_plan(summary)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LLM 调用失败: {e}")
    items = coach.parse_plan(raw, today)
    if items is None:
        try:
            advice = coach.get_advice(summary)
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"LLM 调用失败: {e}")
        storage.save_advice(DB, today, summary, advice, user_id)
        row = storage.get_advice(DB, today, user_id)
        return {
            "week_start": today, "plan": None, "advice": advice,
            "updated_at": row["updated_at"],
        }
    storage.save_plan(DB, today, items, user_id)
    row = storage.get_plan(DB, today, user_id)
    return {
        "week_start": today, "plan": row["plan"], "advice": None,
        "updated_at": row["updated_at"],
    }


@app.get("/api/coach/plan")
def get_plan_by_week(week: str, user_id: str = Depends(auth.current_user)):
    """取覆盖指定日期的课表；无计划返回空结构 200。"""
    row = storage.get_plan(DB, week, user_id)
    if not row:
        return {"plan": None}
    return row


@app.patch("/api/coach/plan/item")
def update_plan_item(payload: PlanItemUpdate, user_id: str = Depends(auth.current_user)):
    """勾选课表条目完成状态；日期不在计划内 404。"""
    row = storage.update_plan_status(DB, payload.date, payload.status, user_id)
    if not row:
        raise HTTPException(status_code=404, detail="该日期不在当前训练计划中")
    return row


# ---- 五期：数据导出 ----


@app.get("/api/export/activities")
def export_activities(
    format: Literal["csv", "json"] = "csv",
    user_id: str = Depends(auth.current_user),
):
    rows = storage.list_activities_all(DB, user_id)
    body, media_type = exporting.export_payload(
        rows, "activities", format, date_cls.today().strftime("%Y%m%d")
    )
    fname = f"garmin_activities_{date_cls.today().strftime('%Y%m%d')}.{format}"
    return Response(
        content=body, media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/export/daily")
def export_daily(
    days: int = Query(180, ge=1),
    format: Literal["csv", "json"] = "csv",
    user_id: str = Depends(auth.current_user),
):
    rows = storage.list_daily_range(DB, min(days, 366), user_id)
    body, media_type = exporting.export_payload(
        rows, "daily", format, date_cls.today().strftime("%Y%m%d")
    )
    fname = f"garmin_daily_{date_cls.today().strftime('%Y%m%d')}.{format}"
    return Response(
        content=body, media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


# ---- 五期：教练追问对话 ----

CHAT_MAX_MESSAGE_LEN = 2000


class ChatMessage(BaseModel):
    message: str


def _chat_quota_exhausted(user_id: str, today: str) -> bool:
    """配额钩子：按用户按日限制追问次数（商业化预留）。仅预检，成功后才计数。"""
    key = f"chat:{user_id}:{today}"
    try:
        count = int(storage.get_meta(DB, key) or 0)
    except ValueError:
        count = 0
    return count >= config.CHAT_DAILY_LIMIT


def _chat_quota_consume(user_id: str, today: str) -> None:
    key = f"chat:{user_id}:{today}"
    count = int(storage.get_meta(DB, key) or 0)
    storage.set_meta(DB, key, str(count + 1))


@app.post("/api/coach/chat", dependencies=[Depends(advice_limiter.dependency("chat"))])
def coach_chat(body: ChatMessage, user_id: str = Depends(auth.current_user)):
    """教练多轮追问：上下文 = 当日 advice 存档 summary（无则现算）+ 最近 10 轮。"""
    message = (body.message or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="消息不能为空")
    if len(message) > CHAT_MAX_MESSAGE_LEN:
        raise HTTPException(status_code=400, detail="消息过长（最多 2000 字符）")
    if not coach.is_configured():
        raise HTTPException(status_code=400, detail="未配置 LLM_API_KEY，请在 backend/.env 中填写")
    today = date_cls.today().isoformat()
    if _chat_quota_exhausted(user_id, today):
        raise HTTPException(
            status_code=429,
            detail=f"今日追问次数已用完（{config.CHAT_DAILY_LIMIT} 次）",
        )

    try:
        row = storage.get_advice(DB, today, user_id)
        if row:
            summary = row["summary"]
        else:
            acts = storage.list_activities(DB, limit=200, user_id=user_id)
            daily_rows = storage.list_daily(DB, days=30, user_id=user_id)
            summary = analysis.summarize(acts, daily_rows)

        history = storage.list_chats(DB, user_id, limit=2 * coach.CHAT_MAX_HISTORY_ROUNDS)
        reply = coach.get_chat_reply(summary, history, message)
    except HTTPException:
        raise
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LLM 调用失败: {e}")

    _chat_quota_consume(user_id, today)  # 成功才扣额度，失败重试不消耗
    try:
        storage.save_chat(DB, user_id, "user", message)
        chat_id = storage.save_chat(DB, user_id, "assistant", reply)
    except Exception:
        # 落库失败不阻断回复，仅本次对话不记入历史
        chat_id = None
    return {"reply": reply, "id": chat_id}


@app.get("/api/coach/chat")
def coach_chat_history(
    limit: int = Query(50, ge=1, le=100),
    user_id: str = Depends(auth.current_user),
):
    return {"items": storage.list_chats(DB, user_id, limit=limit)}


@app.delete("/api/coach/chat")
def coach_chat_clear(user_id: str = Depends(auth.current_user)):
    storage.clear_chats(DB, user_id)
    return Response(status_code=204)


# ---- 二期：Garmin 账号自助绑定 ----


def _classify_bind_error(e: Exception) -> HTTPException:
    """登录失败归类：凭证错 401；2FA/风控 403（提示官网解锁）；其余 502。"""
    msg = str(e)
    from garminconnect import GarminConnectAuthenticationError

    if isinstance(e, GarminConnectAuthenticationError):
        return HTTPException(status_code=401, detail="Garmin 凭证错误，请检查账号密码")
    if "429" in msg or "too many" in msg.lower() or "captcha" in msg.lower():
        return HTTPException(
            status_code=403, detail="触发 Garmin 风控/验证码，请先在 Garmin 官网登录解锁后再试"
        )
    return HTTPException(status_code=502, detail=f"Garmin 登录失败: {msg[:200]}")


@app.post("/api/garmin/bind", dependencies=[Depends(login_limiter.dependency("bind"))])
async def garmin_bind(body: dict, user_id: str = Depends(auth.current_user)):
    """自助绑定：账号密码完整登录（阻塞网络调用放线程池），token 落用户专属目录。
    密码即用即弃，不写库不写日志。"""
    if storage.get_binding(DB, user_id):
        raise HTTPException(status_code=409, detail="已绑定，请先解绑再更换账号")
    email = (body or {}).get("email", "").strip()
    password = (body or {}).get("password", "")
    if not email or not password:
        raise HTTPException(status_code=400, detail="缺少 email / password")
    try:
        await run_in_threadpool(
            garmin_client.login_with_credentials, email, password, user_id
        )
    except HTTPException:
        raise
    except Exception as e:
        raise _classify_bind_error(e)
    storage.set_binding(DB, user_id, email)
    return {"bound": True, "email": email}


@app.get("/api/garmin/bind")
def garmin_bind_status(user_id: str = Depends(auth.current_user)):
    row = storage.get_binding(DB, user_id)
    return {"bound": bool(row), "email": row["email"] if row else None}


@app.delete("/api/garmin/bind")
def garmin_unbind(user_id: str = Depends(auth.current_user)):
    storage.delete_binding(DB, user_id)
    garmin_client.drop_tokens(user_id)
    return Response(status_code=204)
