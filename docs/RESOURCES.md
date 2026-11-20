# 网络资源存储与工具

资源表由应用启动时的 init_database() 创建，使用 SQLite，尚未提供 HTTP CRUD 接口。

## 字段

| 字段 | 含义 |
|---|---|
| id | 自增主键 |
| source | 来源平台，必填 |
| source_id | 来源原始 ID，可空，未知值使用 NULL |
| resource_type | 资源类型，必填 |
| url | 规范链接，必填且唯一，不自动改写参数 |
| title / author / description | 标题、作者、来源简介，可空 |
| content | 获取的正文、字幕或转录，可空 |
| metadata | JSON 对象，默认 {}，Python 接口接收和返回字典 |
| published_at | 来源发布时间，可空 |
| fetched_at | 最近成功抓取时间，新增时默认当前时间；更新时需调用方明确传入 |
| created_at | 首次创建时间，自动生成且不可修改 |
| summary | AI 摘要，可空 |
| summarized_at | 摘要生成时间，随摘要写入或清空自动维护 |

(source, source_id) 唯一；不同资源的 source_id 均可为 NULL。
时间输入必须带时区，持久化时归一化为 UTC ISO 8601 字符串。
更新 metadata 替换整个对象；本版不提供任意 JSON 过滤或 SQL 执行。
正文实际变化时清空旧摘要及时间；同次传入新摘要则保存新摘要。
删除为永久删除；不涉及外部文件或关联用户学习记录。

## Python CRUD

以下示例在 backend/ 工作目录下运行，应用启动之外直接调用时先初始化数据库：

```python
from app.db import init_database
from app.schemas.resource import ResourceCreate, ResourceUpdate
from app.services.resources import (
    create_resource, get_resource, list_resources,
    update_resource, delete_resource,
)

init_database()
resource = create_resource(ResourceCreate(
    source="bilibili", resource_type="video",
    url="https://www.bilibili.com/video/BV_EXAMPLE", source_id="BV_EXAMPLE",
    metadata={"duration_seconds": 120, "tags": ["学习"]},
))
get_resource(resource["id"])
list_resources(source="bilibili", resource_type="video", limit=20, offset=0)
update_resource(resource["id"], ResourceUpdate(summary="视频摘要"))
delete_resource(resource["id"])
```

不存在时读取和更新返回 None，删除返回 False。重复 URL 或平台 ID 抛出 ResourceConflictError。
分页按 id 倒序，limit 为 1–100，offset 非负。更新仅影响明确传入的字段，允许清空可空字段。

## LangChain 工具

仅使用 langchain-core，不绑定模型或启动 Agent。

```python
from app.tools.resources import RESOURCE_TOOLS, create_resource

result = create_resource.invoke({"data": {
    "source": "web", "resource_type": "article",
    "url": "https://example.com/article",
    "metadata": {"tags": ["Python"]},
}})
```

RESOURCE_TOOLS 包含 create_resource、get_resource、list_resources、update_resource、delete_resource。
更新工具参数为 resource_id 和 changes；获取及删除参数为 resource_id。
正常调用返回 {"ok": True, "data": ...}，冲突或业务参数错误返回 ok=False 和 error。
工具输入结构不合法时由 LangChain 返回校验提示文本；数据库运行故障向调用方抛出，不能伪装成成功。
工具注册不等于授权：将写入和删除工具接入 Agent 时，需要在业务流程中控制用户确认与可调用范围。

## 验证

```powershell
uv run --directory backend python -m unittest discover -s tests -v
```

测试使用临时数据库，包含中文与 JSON 往返、分页、唯一约束、更新回滚、摘要失效以及五个工具的实际调用。
