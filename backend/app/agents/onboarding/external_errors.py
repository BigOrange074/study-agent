"""外部检索渠道（Apify、YouTube 等）共用的错误基类，方便上层统一捕获处理。"""


class ExternalRetrievalError(RuntimeError):
    """调用外部检索渠道失败、超预算，或返回了无法解析的数据。"""
