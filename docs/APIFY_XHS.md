# 外部资源检索：Apify 小红书 (rednote) 接入

Onboarding 链路里 `search_external_resources` 的一个真实数据源，调用 Apify 的
`memo23/xiaohongshu-all-in-one-scraper` actor 按关键词搜索小红书笔记。**默认关闭**，
走的仍是 mock；开启需要显式设置环境变量。

## 怎么开启

`backend/.env`：

```
EXTERNAL_RETRIEVAL_PROVIDER=apify_xhs   # 默认 mock，改成这个才会真的调用 Apify
APIFY_API_TOKEN=你的 Apify API token     # 在 Apify 控制台 Settings → Integrations 生成
APIFY_XHS_ACTOR_ID=memo23/xiaohongshu-all-in-one-scraper
APIFY_MAX_RESULTS_PER_KEYWORD=5         # 该 actor 要求最少为 5，这里保持最小值控制成本
APIFY_MAX_TOTAL_CHARGE_USD=0.2          # 单次 run 的硬性费用上限，由 Apify 超出时自动停止
```

Token 只放在 `backend/.env` 里（git-ignored），绝不提交到仓库；传给组员或服务器走私下渠道。

## 已知限制：免费额度下这个 actor 返回不了真实数据

实测（2026-11-20）：用免费额度（`$5` usage credits，Apify 账号 `plan.isPaying: false`）的 token
调用该 actor 搜索，run 状态是 `SUCCEEDED`，但 `statusMessage` 是：

> No rows returned: on the free plan the paid-lookup allowance could not be checked.
> A paid Apify plan has no such limit.

也就是说，这个 actor 对"小红书的付费查询"做了额外的账号等级限制：**不是看你有没有剩余的 $5
额度，而是看 Apify 账号本身是不是付费订阅（`isPaying`）**。免费额度账号即使余额充足，也会直接
返回 0 条结果，只收取 `$0.005` 的单次启动费（符合"没有返回的数据不收费"的说法，启动费照收）。

这次验证只花了 `$0.005`。在账号升级为 Apify 付费计划之前，`EXTERNAL_RETRIEVAL_PROVIDER=apify_xhs`
大概率会一直返回空列表，不建议反复重试（不会有不同结果，只会继续消耗免费额度）。

后续选择（二选一）：
1. 升级 Apify 账号为付费计划（即使不额外充值，订阅本身可能解锁这个限制，需要在 Apify
   控制台确认具体规则）；
2. 换一个不做此类限制的小红书 / 内容平台 actor（在 Apify Store 搜索同类 actor 比较一下）。

代码本身已经打通、有测试覆盖；一旦账号限制解除，不需要改代码，把环境变量切到
`apify_xhs` 就能用。

## 架构：先查本地缓存，未命中才真正花钱调用

```
search_external_resources(query)
  └─ EXTERNAL_RETRIEVAL_PROVIDER=apify_xhs
        └─ resource_cache.search_xiaohongshu_cached(query)
              1. 先查 resources 表（source="xiaohongshu"），
                 命中 metadata.search_queries 包含 query 的记录就直接返回，不花钱
              2. 没命中才调用 apify_xhs.fetch_notes_raw(query)（真实 HTTP 请求，按量计费）
              3. 把新结果写入 resources 表（复用组员实现的 create_resource/update_resource），
                 同一条笔记被不同关键词命中时合并 search_queries 标签，不重复存储整行
```

- `backend/app/agents/onboarding/apify_xhs.py`：纯 HTTP 客户端，`fetch_notes_raw()` 调用
  Apify、`to_external_resource()` 做字段映射，不涉及数据库。
- `backend/app/agents/onboarding/resource_cache.py`：缓存层，复用
  `backend/app/services/resources.py` 的 CRUD（组员实现的资源表增删改查），这里不重复定义
  任何 SQL；只做「按关键词匹配」和「写入去重合并」。
- 数据库层面的 5 个 CRUD 工具（create/get/list/update/delete_resource，及对应的 LangChain
  `@tool` 封装）见 `docs/RESOURCES.md`，是组员已经实现好的部分，本次集成直接复用，没有改动
  它的 schema 或 service 代码。

## 测试

`backend/tests/test_apify_xhs.py` 全部用 `unittest.mock` 打桩 HTTP 请求和数据库操作，
不会发真实网络请求，也不会消耗 Apify 额度：

```bash
uv run --directory backend python -m unittest discover -s backend/tests -v
```

覆盖：缺 token 报错、HTTP 异常包装、字段映射（note/video）、同一关键词第二次查询命中缓存
不再调用 Apify、同一条笔记被两个不同关键词命中时合并标签而不是存成两行、
`search_external_resources` 按 `EXTERNAL_RETRIEVAL_PROVIDER` 正确分发。
