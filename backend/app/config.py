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


def get_external_retrieval_provider() -> str:
    # mock（默认、免费、测试专用）| apify_xhs（真实调用 Apify，按量计费）
    return os.environ.get("EXTERNAL_RETRIEVAL_PROVIDER", "mock").strip().lower()


def get_apify_settings() -> dict[str, str]:
    """Apify 是按量计费的第三方服务；这里的限额都应该尽量保守，避免测试时超支。"""
    return {
        "api_token": os.environ.get("APIFY_API_TOKEN", ""),
        "xhs_actor_id": os.environ.get("APIFY_XHS_ACTOR_ID", "memo23/xiaohongshu-all-in-one-scraper"),
        # 该 actor 要求 maxResultsPerKeyword 至少为 5，这里保持最小值以控制成本。
        "max_results_per_keyword": os.environ.get("APIFY_MAX_RESULTS_PER_KEYWORD", "5"),
        # 单次 run 的硬性费用上限（美元），由 Apify 在超出时自动停止，而不是我们自己估算。
        "max_total_charge_usd": os.environ.get("APIFY_MAX_TOTAL_CHARGE_USD", "0.2"),
    }
