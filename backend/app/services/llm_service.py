"""LLM服务模块."""

import os
from typing import Any

from ..config import get_settings

# 全局LLM实例
_llm_instance: Any = None


def get_llm() -> Any:
    """
    获取LangChain ChatOpenAI实例(单例模式).

    Returns:
        LangChain ChatOpenAI实例
    """
    global _llm_instance

    if _llm_instance is None:
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as exc:
            raise RuntimeError(
                "缺少LangChain依赖,请在backend conda环境中安装: "
                "pip install langchain langchain-openai langgraph"
            ) from exc

        settings = get_settings()
        api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or settings.openai_api_key
        base_url = os.getenv("LLM_BASE_URL") or os.getenv("OPENAI_BASE_URL") or settings.openai_base_url
        model = os.getenv("LLM_MODEL_ID") or os.getenv("OPENAI_MODEL") or settings.openai_model

        if not api_key:
            raise RuntimeError("LLM_API_KEY或OPENAI_API_KEY未配置,无法初始化LangChain LLM")

        kwargs = {
            "model": model,
            "temperature": 0.3,
            "timeout": 120,
        }
        if api_key:
            kwargs["api_key"] = api_key
        if base_url:
            kwargs["base_url"] = base_url

        try:
            _llm_instance = ChatOpenAI(**kwargs)
        except TypeError:
            # 兼容较旧版本langchain-openai的参数名.
            legacy_kwargs = {
                "model_name": model,
                "temperature": 0.3,
                "request_timeout": 120,
                "openai_api_key": api_key,
                "openai_api_base": base_url,
            }
            _llm_instance = ChatOpenAI(**legacy_kwargs)

        print("✅ LangChain LLM服务初始化成功")
        print(f"   模型: {model}")
        print(f"   Base URL: {base_url}")

    return _llm_instance


def reset_llm():
    """重置LLM实例(用于测试或重新配置)"""
    global _llm_instance
    _llm_instance = None

