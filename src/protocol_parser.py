import json
from typing import List, Optional, Tuple


def parse_openai_sse(body: str) -> List[Tuple[str, str]]:
    results: List[Tuple[str, str]] = []
    reasoning_parts: List[str] = []
    content_parts: List[str] = []
    tool_calls: List[dict] = []

    for line in body.split("\n"):
        line = line.strip()
        if not line.startswith("data: "):
            continue
        data_str = line[6:]
        if data_str == "[DONE]":
            continue
        try:
            data = json.loads(data_str)
        except json.JSONDecodeError:
            continue

        choices = data.get("choices", [])
        for choice in choices:
            delta = choice.get("delta", {})
            rc = delta.get("reasoning_content")
            if rc:
                reasoning_parts.append(rc)
            c = delta.get("content")
            if c:
                content_parts.append(c)
            tc = delta.get("tool_calls")
            if tc:
                tool_calls.extend(tc)

    if reasoning_parts:
        results.append(("思考内容", "".join(reasoning_parts)))
    if content_parts:
        results.append(("输出内容", "".join(content_parts)))
    for tc in tool_calls:
        results.append(("工具调用", json.dumps(tc, ensure_ascii=False)))

    return results


def parse_anthropic_sse(body: str) -> List[Tuple[str, str]]:
    results: List[Tuple[str, str]] = []
    thinking_parts: List[str] = []
    text_parts: List[str] = []
    tool_uses: List[dict] = []
    current_tool: Optional[dict] = None
    input_json_parts: List[str] = []

    lines = body.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("data: "):
            data_str = line[6:]
            try:
                data = json.loads(data_str)
            except json.JSONDecodeError:
                i += 1
                continue

            msg_type = data.get("type", "")
            if msg_type == "content_block_start":
                cb = data.get("content_block", {})
                if cb.get("type") == "tool_use":
                    if current_tool:
                        current_tool["input"] = json.loads(
                            "".join(input_json_parts) or "{}")
                        tool_uses.append(current_tool)
                    current_tool = {
                        "name": cb.get("name", ""),
                        "id": cb.get("id", ""),
                    }
                    input_json_parts = []
            elif msg_type == "content_block_delta":
                delta = data.get("delta", {})
                delta_type = delta.get("type", "")
                if delta_type == "thinking":
                    t = delta.get("thinking", "")
                    if t:
                        thinking_parts.append(t)
                elif delta_type == "text_delta":
                    t = delta.get("text", "")
                    if t:
                        text_parts.append(t)
                elif delta_type == "input_json_delta":
                    pj = delta.get("partial_json", "")
                    if pj:
                        input_json_parts.append(pj)
            elif msg_type == "content_block_stop":
                if current_tool and input_json_parts:
                    try:
                        current_tool["input"] = json.loads(
                            "".join(input_json_parts))
                    except json.JSONDecodeError:
                        current_tool["input"] = "".join(input_json_parts)
                    tool_uses.append(current_tool)
                    current_tool = None
                    input_json_parts = []
        i += 1

    if current_tool:
        try:
            current_tool["input"] = json.loads(
                "".join(input_json_parts) or "{}")
        except json.JSONDecodeError:
            current_tool["input"] = "".join(input_json_parts)
        tool_uses.append(current_tool)

    if thinking_parts:
        results.append(("思考内容", "".join(thinking_parts)))
    if text_parts:
        results.append(("输出内容", "".join(text_parts)))
    for tu in tool_uses:
        results.append(("工具调用", json.dumps(tu, ensure_ascii=False)))

    return results


def parse_response_body(body: str) -> List[Tuple[str, str]]:
    if not body.strip():
        return []

    if "event: " in body:
        return parse_anthropic_sse(body)

    if "data: " in body:
        return parse_openai_sse(body)

    return []
