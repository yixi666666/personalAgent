import json
import logging
from typing import Optional, AsyncGenerator

from openai import AsyncOpenAI, APIStatusError, APIConnectionError

from agent.services.model_service import resolve_chat_provider

logger = logging.getLogger(__name__)


class LLMClient:
    def __init__(self):
        self._clients: dict[str, AsyncOpenAI] = {}

    @staticmethod
    def _require_protocol(provider: dict) -> str:
        """获取模型显式配置的接口协议，未配置（NULL/空）直接抛错，不做任何兜底猜测"""
        protocol = (provider.get("protocol") or "").strip().lower()
        if protocol not in ("chat_completions", "responses"):
            raise RuntimeError(
                f"模型 [{provider['name']}] 未配置接口协议（protocol），"
                f"请在模型管理中编辑该模型并选择 chat_completions 或 responses"
            )
        return protocol

    def _get_client(self, provider: dict) -> AsyncOpenAI:
        """根据 provider 配置获取或创建 AsyncOpenAI 客户端"""
        provider_key = provider.get("provider", "")
        if provider_key not in self._clients:
            base_url = provider["base_url"].rstrip("/")
            api_prefix = provider.get("api_prefix", "/v1").rstrip("/")
            # 兼容用户把 /responses 写进路径前缀的情况：去掉后缀，由 SDK 自动拼接，避免 /responses/responses
            if api_prefix.endswith("/responses"):
                api_prefix = api_prefix[: -len("/responses")]
            full_base_url = f"{base_url}{api_prefix}"
            api_key = provider.get("api_key") or "not-needed"
            self._clients[provider_key] = AsyncOpenAI(
                base_url=full_base_url,
                api_key=api_key,
                timeout=180.0,
            )
        return self._clients[provider_key]

    async def close(self):
        for key, client in self._clients.items():
            await client.close()
        self._clients.clear()

    def _resolve_provider(self, model: str) -> dict:
        return resolve_chat_provider(model)

    def _build_extra_body(self, provider: dict, stream: bool, deep_thinking: bool = False) -> dict:
        """构建各模型提供商的扩展请求参数"""
        extra: dict = {}
        provider_name = provider.get("provider")
        if provider_name == "spark":
            extra["search_disable"] = True
        if stream and provider_name != "local":
            extra["stream_options"] = {"include_usage": True}
        if provider_name in ("deepseek", "glm"):
            if deep_thinking:
                extra["thinking"] = {"type": "enabled"}
            else:
                extra["thinking"] = {"type": "disabled"}
        if provider_name == "qwen":
            extra["enable_thinking"] = deep_thinking
        return extra or None

    # ------------------------------------------------------------------
    # OpenAI Responses API 协议适配层
    # 将 Chat Completions 格式的请求/响应与 Responses API 双向转换，
    # 下游调用方（chat_service / query_understanding 等）无感知。
    # ------------------------------------------------------------------

    def _messages_to_responses_input(self, messages: list[dict]) -> list[dict]:
        """Chat Completions messages → Responses API input items"""
        input_items: list[dict] = []
        for msg in messages:
            role = msg.get("role")
            if role == "tool":
                input_items.append({
                    "type": "function_call_output",
                    "call_id": msg.get("tool_call_id"),
                    "output": msg.get("content") or "",
                })
            elif role == "assistant":
                content = msg.get("content")
                if content:
                    input_items.append({"role": "assistant", "content": content})
                for tc in msg.get("tool_calls") or []:
                    fn = tc.get("function", {})
                    input_items.append({
                        "type": "function_call",
                        "call_id": tc.get("id"),
                        "name": fn.get("name"),
                        "arguments": fn.get("arguments") or "{}",
                    })
            else:
                input_items.append({"role": role, "content": msg.get("content") or ""})
        return input_items

    def _tools_to_responses_tools(self, tools: list[dict]) -> list[dict]:
        """Chat Completions tools（嵌套 function）→ Responses API tools（扁平结构）"""
        converted = []
        for t in tools:
            if t.get("type") == "function" and "function" in t:
                fn = dict(t["function"])
                fn["type"] = "function"
                converted.append(fn)
            else:
                converted.append(t)
        return converted

    def _responses_usage_to_chat(self, usage: dict) -> dict:
        input_tokens = usage.get("input_tokens") or 0
        output_tokens = usage.get("output_tokens") or 0
        return {
            "prompt_tokens": input_tokens,
            "completion_tokens": output_tokens,
            "total_tokens": usage.get("total_tokens") or (input_tokens + output_tokens),
        }

    def _responses_to_chat_result(self, resp: dict) -> dict:
        """Responses API 非流式响应 → Chat Completions 响应格式"""
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls: list[dict] = []
        for item in resp.get("output") or []:
            item_type = item.get("type")
            if item_type == "message":
                for part in item.get("content") or []:
                    if part.get("type") in ("output_text", "text"):
                        content_parts.append(part.get("text") or "")
            elif item_type == "function_call":
                tool_calls.append({
                    "id": item.get("call_id") or item.get("id"),
                    "type": "function",
                    "function": {
                        "name": item.get("name") or "",
                        "arguments": item.get("arguments") or "",
                    },
                })
            elif item_type == "reasoning":
                for part in (item.get("summary") or []) + (item.get("content") or []):
                    text = part.get("text") if isinstance(part, dict) else None
                    if text:
                        reasoning_parts.append(text)

        message: dict = {"role": "assistant", "content": "".join(content_parts) or None}
        if reasoning_parts:
            message["reasoning_content"] = "".join(reasoning_parts)
        finish_reason = "stop"
        if tool_calls:
            message["tool_calls"] = tool_calls
            finish_reason = "tool_calls"
        elif resp.get("status") == "incomplete":
            finish_reason = "length"

        return {
            "id": resp.get("id"),
            "model": resp.get("model"),
            "choices": [{"index": 0, "finish_reason": finish_reason, "message": message}],
            "usage": self._responses_usage_to_chat(resp.get("usage") or {}),
        }

    def _responses_event_to_chunk(self, event: dict, tool_counter: dict) -> Optional[dict]:
        """Responses API 流式事件 → Chat Completions 流式 chunk"""
        etype = event.get("type")
        if etype == "response.output_text.delta":
            return {"choices": [{"index": 0, "delta": {"content": event.get("delta") or ""}}]}
        if etype in ("response.reasoning_text.delta", "response.reasoning_summary_text.delta"):
            return {"choices": [{"index": 0, "delta": {"reasoning_content": event.get("delta") or ""}}]}
        if etype == "response.output_item.added":
            item = event.get("item") or {}
            if item.get("type") == "function_call":
                idx = tool_counter["next"]
                tool_counter["next"] += 1
                tool_counter["current"] = idx
                return {"choices": [{"index": 0, "delta": {"tool_calls": [{
                    "index": idx,
                    "id": item.get("call_id") or item.get("id"),
                    "type": "function",
                    "function": {"name": item.get("name") or "", "arguments": ""},
                }]}}]}
        if etype == "response.function_call_arguments.delta":
            idx = tool_counter.get("current") or 0
            return {"choices": [{"index": 0, "delta": {"tool_calls": [{
                "index": idx,
                "function": {"arguments": event.get("delta") or ""},
            }]}}]}
        if etype in ("response.completed", "response.incomplete"):
            resp = event.get("response") or {}
            has_calls = any(
                it.get("type") == "function_call" for it in (resp.get("output") or [])
            )
            finish_reason = "tool_calls" if has_calls else (
                "length" if etype == "response.incomplete" else "stop"
            )
            return {
                "id": resp.get("id"),
                "model": resp.get("model"),
                "choices": [{"index": 0, "delta": {}, "finish_reason": finish_reason}],
                "usage": self._responses_usage_to_chat(resp.get("usage") or {}),
            }
        if etype == "error":
            raise RuntimeError(f"Responses API 流式错误: {event.get('message') or event}")
        return None

    def _build_responses_params(self, kwargs: dict, stream: bool) -> dict:
        """Chat Completions 请求参数 → Responses API 请求参数"""
        params: dict = {
            "model": kwargs["model"],
            "input": self._messages_to_responses_input(kwargs["messages"]),
            "max_output_tokens": kwargs.get("max_tokens"),
            "temperature": kwargs.get("temperature"),
            "stream": stream,
        }
        if kwargs.get("tools"):
            params["tools"] = self._tools_to_responses_tools(kwargs["tools"])
            params["tool_choice"] = "auto"
        return params

    async def chat_completion(
        self,
        messages: list[dict],
        model: str,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        tools: Optional[list[dict]] = None,
        supports_tools: bool = True,
        deep_thinking: bool = False,
        round_num: int = 1,
        agent_name: str = "聊天Agent",
    ) -> dict:
        """非流式调用LLM（用于本地模型 stream=false + tools）"""
        provider = self._resolve_provider(model)
        client = self._get_client(provider)

        kwargs: dict = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens or provider.get("max_tokens", 2048),
            "temperature": temperature if temperature is not None else provider.get("temperature", 0.7),
            "stream": False,
        }
        if tools and supports_tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        extra_body = self._build_extra_body(provider, stream=False, deep_thinking=deep_thinking)
        if extra_body:
            kwargs["extra_body"] = extra_body

        round_prefix = f"[{agent_name}][第{round_num}轮]"
        logger.info(f"{round_prefix} 模型调用(非流式) >>> {json.dumps(kwargs, ensure_ascii=False)}")

        try:
            if self._require_protocol(provider) == "responses":
                result = await self._responses_completion(client, kwargs, round_prefix)
            else:
                response = await client.chat.completions.create(**kwargs)
                result = response.model_dump()
            logger.info(f"{round_prefix} 模型返回(非流式) <<< {json.dumps(result, ensure_ascii=False)}")
            return result
        except APIStatusError as e:
            logger.error(f"LLM非流式调用失败 [{provider['name']}]: {e.status_code}")
            raise RuntimeError(f"LLM非流式调用失败 [{provider['name']}]: {e.status_code}") from e
        except APIConnectionError as e:
            logger.error(f"LLM非流式调用失败 [{provider['name']}]: {e}")
            if provider.get("provider") == "local":
                raise RuntimeError(f"本地模型 [{provider['name']}] 不可用，请确认模型服务是否已启动（{provider.get('base_url', '')}）") from e
            raise RuntimeError(f"LLM非流式调用失败 [{provider['name']}]: {e}") from e

    async def chat_stream(
        self,
        messages: list[dict],
        model: str,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        tools: Optional[list[dict]] = None,
        supports_tools: bool = True,
        deep_thinking: bool = False,
        round_num: int = 1,
        agent_name: str = "聊天Agent",
    ) -> AsyncGenerator[dict, None]:
        """流式调用LLM，yield SDK 解析后的 chunk dict"""
        provider = self._resolve_provider(model)
        client = self._get_client(provider)

        kwargs: dict = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens or provider.get("max_tokens", 2048),
            "temperature": temperature if temperature is not None else provider.get("temperature", 0.7),
            "stream": True,
        }
        # 仅当模型支持function calling时才发送tools参数
        if tools and supports_tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        extra_body = self._build_extra_body(provider, stream=True, deep_thinking=deep_thinking)
        if extra_body:
            kwargs["extra_body"] = extra_body

        round_prefix = f"[{agent_name}][第{round_num}轮]"
        logger.info(f"{round_prefix} 模型调用(流式) >>> {json.dumps(kwargs, ensure_ascii=False)}")

        try:
            if self._require_protocol(provider) == "responses":
                async for chunk in self._responses_stream(client, kwargs, round_prefix):
                    yield chunk
                return

            stream = await client.chat.completions.create(**kwargs)
            async for chunk in stream:
                chunk_dict = chunk.model_dump()
                yield chunk_dict
        except APIStatusError as e:
            logger.error(f"LLM流式调用失败 [{provider['name']}]: {e.status_code}")
            raise RuntimeError(f"LLM流式调用失败 [{provider['name']}]: {e.status_code}") from e
        except APIConnectionError as e:
            logger.error(f"LLM流式调用失败 [{provider['name']}]: {e}")
            if provider.get("provider") == "local":
                raise RuntimeError(f"本地模型 [{provider['name']}] 不可用，请确认模型服务是否已启动（{provider.get('base_url', '')}）") from e
            raise RuntimeError(f"LLM流式调用失败 [{provider['name']}]: {e}") from e

    async def _responses_completion(self, client: AsyncOpenAI, kwargs: dict, round_prefix: str) -> dict:
        """Responses API 非流式调用，返回 Chat Completions 格式结果"""
        params = self._build_responses_params(kwargs, stream=False)
        response = await client.responses.create(**params)
        return self._responses_to_chat_result(response.model_dump())

    async def _responses_stream(
        self, client: AsyncOpenAI, kwargs: dict, round_prefix: str
    ) -> AsyncGenerator[dict, None]:
        """Responses API 流式调用，yield Chat Completions 格式 chunk"""
        params = self._build_responses_params(kwargs, stream=True)
        stream = await client.responses.create(**params)
        tool_counter = {"next": 0, "current": None}
        async for event in stream:
            chunk = self._responses_event_to_chunk(event.model_dump(), tool_counter)
            if chunk is not None:
                yield chunk


_llm_client: Optional[LLMClient] = None


def get_llm_client() -> LLMClient:
    global _llm_client
    if _llm_client is None:
        _llm_client = LLMClient()
    return _llm_client
