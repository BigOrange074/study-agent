import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent
FRONTEND_DIR = PROJECT_DIR / "frontend"
ENV_FILE = BACKEND_DIR / ".env"


def load_env_file(path: Path = ENV_FILE) -> None:
    """Load KEY=VALUE lines from backend/.env (git-ignored) without overriding real env vars.

    Secrets such as DEEPSEEK_API_KEY live only in this local file or in the server's environment.
    """
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.split(" #", 1)[0].strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


load_env_file()


def get_database_path() -> Path:
    # Relative overrides are resolved against backend/, independent of the working directory.
    path = Path(os.environ.get("DATABASE_PATH", "data/app.db"))
    return path if path.is_absolute() else BACKEND_DIR / path


def get_llm_provider() -> str:
    return os.environ.get("LLM_PROVIDER", "mock").strip().lower()


def get_deepseek_settings() -> dict[str, str]:
    return {
        "api_key": os.environ.get("DEEPSEEK_API_KEY", ""),
        "base_url": os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        "model": os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
    }


def get_external_retrieval_providers() -> list[str]:
    """外部资源检索渠道，逗号分隔，可以同时启用多个：mock（默认、免费、测试专用）、
    apify_xhs（Apify 小红书爬虫，按量计费）、youtube（YouTube Data API，免费配额）。"""
    raw = os.environ.get("EXTERNAL_RETRIEVAL_PROVIDER", "mock").strip().lower()
    providers = [p.strip() for p in raw.split(",") if p.strip()]
    return providers or ["mock"]


def get_user_context_provider() -> str:
    """onboarding 的 search_user_context 用哪个实现：mock（默认，固定文案，离线不花钱）、
    profile（调用 services/learning_profile.build_profile()，真实 LLM 调用，有开销）。"""
    return os.environ.get("USER_CONTEXT_PROVIDER", "mock").strip().lower()


def get_apify_settings() -> dict[str, str]:
    """Apify 是按量计费的第三方服务；这里的限额都应该尽量保守，避免测试时超支。"""
    return {
        "api_token": os.environ.get("APIFY_API_TOKEN", ""),
        "xhs_actor_id": os.environ.get("APIFY_XHS_ACTOR_ID", "vulnv/xiaohongshu-scraper"),
        "max_results_per_keyword": os.environ.get("APIFY_MAX_RESULTS_PER_KEYWORD", "5"),
        # 单次 run 的硬性费用上限（美元），由 Apify 在超出时自动停止，而不是我们自己估算。
        "max_total_charge_usd": os.environ.get("APIFY_MAX_TOTAL_CHARGE_USD", "0.2"),
    }


def get_youtube_settings() -> dict[str, str]:
    """YouTube Data API v3：免费配额按"单位"计费（search.list 每次 100 单位，每天默认 10000 单位），
    不是金钱，但仍然有限，这里的 max_results 保持较小以节省配额。"""
    return {
        "api_key": os.environ.get("YOUTUBE_API_KEY", ""),
        "max_results": os.environ.get("YOUTUBE_MAX_RESULTS", "5"),
    }
