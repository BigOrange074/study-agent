# 外部资源检索：本地小红书 + Apify 小红书 + YouTube

Onboarding 链路里 `search_external_resources` 的真实数据源。**默认关闭**，走的仍是 mock；
开启需要显式设置环境变量。现在优先推荐 `local_xhs`：使用本机 Chrome 读取搜索结果和笔记
正文，不调用 Apify 或其他付费接口。所有渠道都先查本地 `resources` 表缓存，缓存未命中才访问
平台，见下方「架构」一节。

## 怎么开启

`backend/.env`：

```
# 只使用本机小红书抓取
EXTERNAL_RETRIEVAL_PROVIDER=local_xhs

# 也可以同时保留 YouTube 免费配额搜索
# EXTERNAL_RETRIEVAL_PROVIDER=local_xhs,youtube

# --- local_xhs：本机 Chrome，不调用付费接口 ---
XHS_BROWSER_CHANNEL=chrome
XHS_USER_DATA_DIR=data/xhs-browser-profile
XHS_HEADLESS=true
XHS_MAX_RESULTS=5
XHS_PAGE_DELAY_MS=1500
XHS_REQUEST_INTERVAL_SECONDS=1.5

# --- apify_xhs：按量计费 ---
APIFY_API_TOKEN=你的 Apify API token          # Apify 控制台 Settings → Integrations
APIFY_XHS_ACTOR_ID=vulnv/xiaohongshu-scraper
APIFY_MAX_RESULTS_PER_KEYWORD=5               # 目前这个 actor 不读这个参数，见下文
APIFY_MAX_TOTAL_CHARGE_USD=0.2                # 单次 run 的硬性费用上限，超出自动停止

# --- youtube：免费配额（不是金钱，但仍然有限） ---
YOUTUBE_API_KEY=你的 YouTube Data API key      # Google Cloud Console 开通 YouTube Data API v3
YOUTUBE_MAX_RESULTS=5
```

Token/Key 只放在 `backend/.env` 里（git-ignored），绝不提交到仓库；传给组员或服务器走私下渠道。

## 渠道一：本机 Chrome 小红书抓取（`local_xhs`，推荐）

不需要 API token，也不会产生第三方接口费用。实现位于
`backend/app/agents/onboarding/local_xhs.py`，工作方式如下：

1. 使用 Playwright 启动本机 Chrome，并使用独立的 `backend/data/xhs-browser-profile` 保存登录态；
2. 打开小红书网页搜索，优先读取页面自己发出的搜索/详情 JSON 响应；
3. 逐条打开少量笔记详情，补充标题、作者、正文、标签和互动数，DOM 仅作为兜底；
4. 正文写入 `resources.content`，最长 1200 字同时进入推荐摘要，供 RecommenderAgent 判断是否适合学习目标；
5. 结果进入现有缓存，相同关键词再次规划时不重新抓取。

首次使用先安装依赖并手动登录一次：

```bash
# macOS / Linux，在仓库根目录
source .toolchain/env.sh
uv sync --project backend
uv run --directory backend python -m app.agents.onboarding.local_xhs login
```

```powershell
# Windows PowerShell，在仓库根目录
uv sync --project backend
uv run --directory backend python -m app.agents.onboarding.local_xhs login
```

命令会打开一个独立 Chrome 窗口。手动完成登录、确认首页能正常浏览，再回到终端按 Enter。
代码不会读取或打印 Cookie。登录后可先单独验证抓取：

```bash
uv run --directory backend python -m app.agents.onboarding.local_xhs search "Python 数据分析" --headed
```

确认能返回正文后，把 `backend/.env` 中的 `EXTERNAL_RETRIEVAL_PROVIDER` 改为 `local_xhs`
（或 `local_xhs,youtube`）并重启后端，规划页面就会自动使用这些笔记。

限制与边界：

- 只抓取当前账号可以正常看到的公开笔记，不抓评论、私信、用户关系或受限内容；
- 默认每个关键词最多 5 条，详情串行访问且间隔 1.5 秒，不做高并发；
- 不处理验证码、不绕过安全验证；出现验证页时会报错并要求手动处理；
- 小红书前端结构可能变化，代码同时使用网页响应和 DOM 兜底，但后续仍可能需要维护选择器；
- 独立浏览器 profile 可能包含登录态，已放在 git-ignored 的 `backend/data/`，不要复制或提交。

## 渠道二：Apify 小红书爬虫（`apify_xhs`，付费备选）

用官方 `apify-client` SDK（不是手写 HTTP）调用 `vulnv/xiaohongshu-scraper` 这个 actor，按
`run_input={"keywords": [query]}` 搜索。

**已知限制：免费计划每天只有 10 条结果的全局配额，用完当天会返回 0 条（不报错）。**

实测（2026-11-21）：这个 actor 对免费账号是**真的能用**的——不像之前试过的另一个 actor
（`memo23/xiaohongshu-all-in-one-scraper`，见本文件的 git 历史）对免费计划固定返回空结果。
但免费计划有"每天 10 条结果"的全局限额，**跨所有 run 共享**，用完之后当天再调用会返回 0
条（run 状态仍是 `SUCCEEDED`，日志显示 `Free plan limit of 10 results reached`），不是错误，
代码里按"没有命中到数据"处理，不会抛异常。限额每天重置（具体重置时间以 Apify 为准）。

两次真实验证总共花费 `$0.045`（第一次 `$0.005` 启动费 + 一次 `$0.04` 实际抓到 10 条笔记）。
该 actor 似乎不读 `maxResultsPerKeyword` 之类的输入参数（只认 `keywords`），所以
`APIFY_MAX_RESULTS_PER_KEYWORD` 目前只是预留的配置项，暂时不生效。

## 渠道三：YouTube Data API（`youtube`）

直接用 `requests` 调用官方 REST 接口 `search.list`（没有引入 `google-api-python-client`
这种重量级依赖，一个 GET 请求就够）。

配额按"单位"计费，不是金钱：每次 `search.list` 固定消耗 100 单位，Google Cloud 项目默认每天
10,000 单位配额，所以每天大约能搜 100 次。实测（2026-11-21）一次真实搜索正常返回 5 个视频
结果（标题、链接、频道、简介都是真实数据）。

## 架构：先查本地缓存，未命中才真正调用

```
search_external_resources(query)
  └─ EXTERNAL_RETRIEVAL_PROVIDER（逗号分隔，可同时启用多个渠道，结果合并返回）
        ├─ local_xhs → resource_cache.search_with_cache("xiaohongshu", query, local_xhs.fetch)
        ├─ apify_xhs → resource_cache.search_with_cache("xiaohongshu", query, apify_xhs.fetch)
        └─ youtube   → resource_cache.search_with_cache("youtube", query, youtube.fetch)

search_with_cache(source, query, fetch):
  1. 先查 resources 表（按 source 过滤），命中 metadata.search_queries 包含 query 的记录
     就直接返回，不花钱/不耗配额
  2. 没命中才调用 fetch(query)（local_xhs 访问网页、apify_xhs 按量计费、youtube 消耗每日配额）
  3. 把新结果写入 resources 表（复用组员实现的 create_resource/update_resource），
     同一条数据被不同关键词命中时合并 search_queries 标签，不重复存储整行
```

- `backend/app/agents/onboarding/local_xhs.py`、`apify_xhs.py`、`youtube.py`：各渠道客户端，
  `fetch_*_raw()` 调用外部接口、`to_external_resource()` 做字段映射、`fetch()` 适配成
  `resource_cache.CacheableItem` 给缓存层用，互相之间不感知对方的存在。
- `backend/app/agents/onboarding/resource_cache.py`：通用缓存层，`CacheableItem` +
  `search_with_cache()` 对任何渠道都一样，增加新渠道不需要重复实现缓存逻辑。复用
  `backend/app/services/resources.py` 的 CRUD（组员实现的资源表增删改查），这里不重复定义
  任何 SQL。
- `backend/app/agents/onboarding/external_errors.py`：`ExternalRetrievalError` 基类，
  `LocalXhsError`/`ApifyError`/`YoutubeError` 都继承它，`api/onboarding.py` 统一捕获并返回 502。
- 数据库层面的 5 个 CRUD 工具（create/get/list/update/delete_resource，及对应的 LangChain
  `@tool` 封装）见 `docs/RESOURCES.md`，是组员已经实现好的通用资源表，被 Apify、YouTube 和
  另一位组员的"材料上传"功能（`source="upload"`）共用，用 `source` 字段区分，互不冲突。

## 前端

`/onboarding` 学习规划页已经接入这条检索链路：输入目标并完成追问后，会展示小红书笔记标题、
来源、摘要、推荐理由和原链接，用户勾选后再生成学习计划。

## 测试

全部用 `unittest.mock` 打桩 HTTP/SDK 调用和数据库操作，不会发真实网络请求，也不会消耗
Apify 预算或 YouTube 配额：

```bash
uv run --directory backend python -m unittest discover -s backend/tests -v
```

覆盖：
- `test_local_xhs.py`：搜索/详情响应解析、正文合并、URL/字段映射和缓存适配；
- `test_apify_xhs.py`：缺 token 报错、`apify_client` 异常包装、字段映射（note/video）、
  `run is None` 报错、适配成 `CacheableItem`。
- `test_youtube.py`：缺 key 报错、HTTP 异常包装、字段映射、适配成 `CacheableItem`。
- `test_resource_cache.py`：通用缓存逻辑（与具体渠道无关）——二次查询命中缓存不再调用
  `fetch`、同一条数据被两个关键词命中时合并标签而不是存成两行、不同 `source` 的数据互不干扰。
- `test_retrieval_dispatch.py`：`search_external_resources` 按 `EXTERNAL_RETRIEVAL_PROVIDER`
  正确分发（单个渠道、多个渠道合并、未知渠道报错、默认 mock）。
