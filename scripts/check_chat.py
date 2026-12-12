"""Send one short Chat Completions request using the local CHAT_* settings."""

import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from openai import APIConnectionError, APIStatusError, OpenAI


def main():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    base_url = os.getenv("CHAT_API_BASE_URL", "").strip()
    model = os.getenv("CHAT_MODEL", "").strip()
    key = os.getenv("CHAT_API_KEY", "").strip()
    if not base_url or not model or not key:
        print("请在 .env 中填写 CHAT_API_BASE_URL、CHAT_MODEL 和 CHAT_API_KEY。未发送请求。")
        return 1

    endpoint = urlsplit(base_url)
    if not endpoint.hostname or endpoint.scheme not in ("http", "https"):
        print("请检查 CHAT_API_BASE_URL，填写服务商的 API 根地址。")
        return 1

    options = {}
    if endpoint.hostname == "api.deepseek.com":
        options["extra_body"] = {"thinking": {"type": "disabled"}}

    try:
        with OpenAI(api_key=key, base_url=base_url, max_retries=0, timeout=30) as client:
            result = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": "请只回复：连接成功"}],
                max_tokens=128,
                **options,
            )
    except APIConnectionError:
        print("连接失败或超时，请检查服务地址及本机网络。")
        return 1
    except APIStatusError as exc:
        hints = {
            400: "检查模型名称和请求参数。",
            401: "检查 API Key 是否正确且属于当前服务商。",
            402: "检查 API 账户可用余额。",
            404: "检查服务商的 API 根地址和模型名称。",
            429: "请求受到限流，请稍后重试。",
        }
        print(f"HTTP {exc.status_code}，{hints.get(exc.status_code, '请查看服务商控制台。')}")
        return 1

    if not result.choices or not result.choices[0].message.content:
        print("收到了响应，但没有可显示的回复。请检查模型及输出限制。")
        return 1

    print(f"[OK] {result.model}：{result.choices[0].message.content.strip()}")
    if result.usage:
        print(f"本次共使用 {result.usage.total_tokens} tokens。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
