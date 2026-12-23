"""模型调用层：OpenAI SDK 接入 DeepSeek，附带 JSON 解析、重试与离线 Mock。"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import config


@dataclass
class LLMResult:
    text: str
    raw: Any = None
    usage: Dict[str, int] = field(default_factory=dict)
    mocked: bool = False
    error: str = ""


class LLMClient:
    """薄封装。真实调用与 Mock 共用同一接口，上层无需分支。"""

    def __init__(self, api_key: str = "", base_url: str = "", model: str = "", mock: Optional[bool] = None):
        self.api_key = api_key or config.API_KEY
        self.base_url = base_url or config.BASE_URL
        self.model = model or config.MODEL
        self.mock = config.MOCK_MODE if mock is None else mock
        self._client = None
        if not self.mock:
            from openai import OpenAI
            self._client = OpenAI(
                api_key=self.api_key,
                base_url=self.base_url,
                timeout=config.REQUEST_TIMEOUT,
                max_retries=0,  # 只由本层控制重试，避免两层重试相乘
            )

    # ------------------------------------------------------------------
    def chat(self, messages: List[Dict[str, str]], json_mode: bool = False,
             temperature: Optional[float] = None) -> LLMResult:
        if self.mock:
            return _mock_reply(messages, json_mode)

        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": config.TEMPERATURE if temperature is None else temperature,
            "max_tokens": config.MAX_TOKENS,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if config.is_deepseek_official(self.base_url) and self.model == "deepseek-flash":
            # Keep the chat model responsive and reserve the output budget for its reply.
            kwargs["extra_body"] = {"thinking": {"type": "disabled"}}

        last_err = ""
        for attempt in range(config.MAX_RETRIES + 1):
            try:
                resp = self._client.chat.completions.create(**kwargs)
                text = (resp.choices[0].message.content or "").strip()
                if getattr(resp.choices[0], "finish_reason", None) == "length":
                    return LLMResult(text="", error="输出被长度上限截断，请重试或调高 LLM_MAX_TOKENS")
                usage = {}
                if getattr(resp, "usage", None):
                    usage = {
                        "prompt_tokens": getattr(resp.usage, "prompt_tokens", 0),
                        "completion_tokens": getattr(resp.usage, "completion_tokens", 0),
                        "total_tokens": getattr(resp.usage, "total_tokens", 0),
                    }
                return LLMResult(text=text, raw=resp, usage=usage)
            except Exception as e:                      # 网络/限流/超时统一重试
                last_err = f"{type(e).__name__}: {e}"
                if attempt < config.MAX_RETRIES:
                    time.sleep(1.5 * (attempt + 1))
        return LLMResult(text="", error=last_err)


# ----------------------------------------------------------------------
def parse_json(text: str) -> Optional[Dict[str, Any]]:
    """稳健地从模型输出里取出 JSON。

    即使开了 json_object 模式，模型偶尔仍会包 ```json 或加前后缀，
    这里做三级降级，避免一次解析失败就丢掉整轮回复。
    """
    if not text:
        return None
    text = text.strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    # 去掉代码块围栏
    fenced = re.search(r"```(?:json)?\s*(.+?)\s*```", text, re.S)
    if fenced:
        try:
            return json.loads(fenced.group(1))
        except Exception:
            pass
    # 取第一个平衡的花括号块
    start = text.find("{")
    if start >= 0:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:i + 1])
                    except Exception:
                        break
    return None


# ----------------------------------------------------------------------
# 离线示例只供流程验证，所有提议仍需用户确认。
def _mock_reply(messages, json_mode):
    last = messages[-1]["content"] if messages else ""
    # 校验修复请求仍使用最近的原任务包。
    package = next((m["content"] for m in reversed(messages) if "# 用户本轮输入" in m["content"]), last)
    match = re.search(r"当前阶段：阶段 (\d)", package)
    stage = int(match.group(1)) if match else 1
    user = re.search(r'# 用户本轮输入\s*"{3}(.*?)"{3}', package, re.S)
    user_text = user.group(1) if user else "示例输入"
    memory_match = re.search(r"# 当前结构化工作记忆\s*```json\s*(.*?)\s*```", package, re.S)
    memory = parse_json(memory_match.group(1)) if memory_match else {}
    memory = memory or {}
    updates = {}
    question = "这个问题里，你最想进一步澄清的关系是什么？"
    action = "clarify"
    if stage == 1:
        if not memory.get("核心问题"):
            updates["core_problem"] = user_text
        updates.update(elements=[{"name": n, "kind": k, "origin": "ai"} for n,k in
                                  (("用户", "人"), ("AI系统", "物"), ("时间成本", "限制"))],
                       relations=[{"source": "AI系统", "target": "用户", "kind": "依赖"}],
                       confusions=["怎样让引导真正支持独立思考（离线示例）"])
    elif stage == 2:
        existing = memory.get("隐含假设", [])
        updates["assumptions"] = [{"text": "方案越完整越有用", "status": "challenged" if existing else "identified",
                                    "origin": "co" if existing else "ai", "user_quote": user_text if existing else "",
                                    **({"id": existing[0]["id"]} if existing else {})}]
        question = "如果方案的完整性反而增加理解负担，你会怎样检验原来的前提？"
        action = "challenge"
    elif stage == 3:
        existing = memory.get("类比与新视角", [])
        updates["analogies"] = [{"source_domain": "健身教练", "kind": "类比",
                                 "mapping": user_text if existing else "", "insight": user_text if existing else "",
                                 "origin": "co" if existing else "ai", "user_quote": user_text if existing else "",
                                 **({"id": existing[0]["id"]} if existing else {})}]
        question = "健身教练不替人训练，这与你的问题中的哪个关系对应？"
        action = "analogy"
    elif stage == 4:
        question = "请在右侧调整一条关系，并说明它怎样改变了你对问题的理解？"
        action = "synthesize"
        updates["reframed_problem"] = user_text
    else:
        question = "这个新结构在哪一种具体情形下可能失效？"
    payload = {"intent": "answering", "action": action, "expected_reply": "open",
               "respond": "（离线示例）右侧记录可由你逐条核对、改写和确认。", "branch": None,
               "return_note": "", "question": question, "state_updates": updates}
    return LLMResult(text=json.dumps(payload, ensure_ascii=False), mocked=True)
