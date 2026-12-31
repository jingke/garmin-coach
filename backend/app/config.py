"""应用配置：全部从环境变量读取，密钥不入代码库。"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
# 显式加载 backend/.env，不依赖启动时的工作目录；
# 容器里环境变量由 compose 注入，load_dotenv 不会覆盖已有变量
load_dotenv(BASE_DIR / ".env")
DATA_DIR = Path(os.getenv("GARMIN_COACH_DATA", BASE_DIR / "data"))
DB_PATH = DATA_DIR / "garmin.db"

GARMIN_EMAIL = os.getenv("GARMIN_EMAIL", "")
GARMIN_PASSWORD = os.getenv("GARMIN_PASSWORD", "")
GARMIN_IS_CN = os.getenv("GARMIN_IS_CN", "false").lower() == "true"
GARMIN_TOKEN_DIR = Path(
    os.path.expanduser(os.getenv("GARMIN_TOKEN_DIR", "~/.garmin-coach/tokens"))
)
# 二期多用户：每个微信用户一个 token 子目录 <root>/<openid>；
# AUTH_ENABLED=false 的本地/Web 场景统一归入匿名用户
GARMIN_TOKENS_ROOT = Path(
    os.path.expanduser(os.getenv("GARMIN_TOKENS_ROOT", "~/.garmin-coach/tokens"))
)
ANON_USER = "local-user"

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")
# 可选；留空则不在请求里发送该参数（有的模型只接受固定值，如 Kimi k3 仅允许 1）
LLM_TEMPERATURE = os.getenv("LLM_TEMPERATURE", "")

# 微信小程序鉴权（AUTH_ENABLED=false 时全部放行，本地开发与 Web 端不受影响）
WECHAT_APPID = os.getenv("WECHAT_APPID", "")
WECHAT_SECRET = os.getenv("WECHAT_SECRET", "")
AUTH_SECRET = os.getenv("AUTH_SECRET", "")
AUTH_ENABLED = os.getenv("AUTH_ENABLED", "false").lower() == "true"

# 微信公众号（订阅号）对话通道：Token 为开发者模式自定义验签串，AppID/Secret 在
# 公众平台「设置与开发-基本配置」获取；只填本地 .env
WECHAT_MP_TOKEN = os.getenv("WECHAT_MP_TOKEN", "")
WECHAT_MP_APPID = os.getenv("WECHAT_MP_APPID", "")
WECHAT_MP_SECRET = os.getenv("WECHAT_MP_SECRET", "")

# 企业微信自建应用对话通道：CorpID 在「我的企业」查看；应用 Secret/AgentID 在
# 自建应用详情页；Token 为接收消息里自定义的验签串。只填本地 .env
WECOM_CORP_ID = os.getenv("WECOM_CORP_ID", "")
WECOM_APP_SECRET = os.getenv("WECOM_APP_SECRET", "")
WECOM_AGENT_ID = os.getenv("WECOM_AGENT_ID", "")
WECOM_TOKEN = os.getenv("WECOM_TOKEN", "")
# 消息加密密钥（43 字符）。配置了则回调按 AES 加密模式处理；留空则明文模式
WECOM_ENCODING_AES_KEY = os.getenv("WECOM_ENCODING_AES_KEY", "")

# 定时推送（三期）：开关默认关；OWNER_ID 是企业微信成员 userid（与 mp openid 不同体系）
WECOM_DAILY_PUSH = os.getenv("WECOM_DAILY_PUSH", "false").lower() == "true"

# 四期：课表重新生成配额钩子（商业化前按用户按日限流，默认宽松）
PLAN_REGEN_LIMIT_PER_DAY = int(os.getenv("PLAN_REGEN_LIMIT_PER_DAY", "10"))
# 五期：教练追问按用户按日上限（配额钩子，商业化预留）
CHAT_DAILY_LIMIT = int(os.getenv("CHAT_DAILY_LIMIT", "50"))
WECOM_OWNER_ID = os.getenv("WECOM_OWNER_ID", "")
