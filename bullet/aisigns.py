"""Where code meets a model or an agent, read from imports, names and text. No model is asked.

Three kinds of sign:
  2  calls a model (uses a model SDK, a provider's address, a cloud model client), or carries what a model
     reads (a prompt, a model's name, a tool an agent can call);
  1  one import away: uses one of this repo's own files that calls a model.

The lists below are data. A repo adds its own in local/<repo>.toml under [ai], with no change to the code.
"""

from __future__ import annotations

import ast
import re

SDKS = {
    "anthropic", "openai", "google.generativeai", "google.genai", "vertexai", "mistralai", "cohere", "groq",
    "litellm", "langchain", "langchain_core", "langchain_community", "langchain_openai", "langchain_anthropic",
    "langgraph", "llama_index", "transformers", "sentence_transformers", "ollama", "instructor", "dspy",
    "pydantic_ai", "claude_agent_sdk", "agents", "autogen", "crewai", "semantic_kernel", "voyageai", "replicate",
    "together", "huggingface_hub", "tiktoken", "mcp", "fastmcp",
}  # fmt: skip
# the same for JavaScript and TypeScript: a package's name, or a scope ending in "/"
JS_SDKS = {
    "@anthropic-ai/sdk", "@anthropic-ai/claude-agent-sdk", "@anthropic-ai/bedrock-sdk", "@anthropic-ai/vertex-sdk",
    "openai", "@google/generative-ai", "@google/genai", "@mistralai/mistralai", "cohere-ai", "groq-sdk", "ai",
    "@ai-sdk/", "langchain", "@langchain/", "llamaindex", "ollama", "replicate", "together-ai", "voyageai",
    "@huggingface/inference", "@huggingface/transformers", "@xenova/transformers", "@modelcontextprotocol/sdk",
    "@aws-sdk/client-bedrock-runtime", "@aws-sdk/client-bedrock-agent-runtime", "tiktoken", "js-tiktoken",
}  # fmt: skip
JS_TOOL = re.compile(r"tool|registerTool")  # the call that declares a tool an agent can use
HOSTS = (
    "api.anthropic.com", "api.openai.com", "generativelanguage.googleapis.com", "api.mistral.ai", "api.groq.com",
    "api.cohere.com", "api.x.ai", "openrouter.ai", "api.voyageai.com", "api.together.xyz", "bedrock-runtime",
    "bedrock-agent", "aiplatform.googleapis.com", "openai.azure.com",
)  # fmt: skip
MODEL_ID = re.compile(
    r"\b(claude-[a-z0-9.\-]+|gpt-[0-9][0-9a-z.\-]*|o[134]-(?:mini|preview|pro)|gemini-[0-9a-z.\-]+|grok-[0-9a-z.\-]+"
    r"|amazon\.titan[a-z0-9.\-:]*|anthropic\.claude[a-z0-9.\-:]*|text-embedding-[a-z0-9\-]+|voyage-[a-z0-9\-]+"
    r"|mistral-[a-z0-9\-]+|llama-?[0-9][a-z0-9.\-]*|deepseek-[a-z0-9\-]+)\b"
)
TOOL = re.compile(r"(^|_)tool$")
HINT = re.compile(
    r"prompt|bedrock|tool|claude-|gpt-|gemini-|grok-|titan|text-embedding-|voyage-|mistral-|llama|deepseek-"
    r"|api\.[a-z]+\.(?:com|ai|xyz)|openrouter|aiplatform|openai\.azure",
    re.IGNORECASE,
)
# an address of a model service makes a file a caller only when the file also brings in something to call it with
CLIENTS = {"boto3", "botocore", "aioboto3", "aiobotocore", "httpx", "requests", "aiohttp", "urllib3", "urllib"}
CALLS, MODEL, PROMPT, AGENT_TOOL, NEAR = "calls a model", "names a model", "prompt", "agent tool", "uses a model through this repo's own code"


def is_sdk(dotted: str, sdks: set[str]) -> bool:
    return any(dotted == s or dotted.startswith(s + ".") for s in sdks)


def is_js_sdk(spec: str, sdks: set[str]) -> bool:
    return any(spec.startswith(s) if s.endswith("/") else spec == s or spec.startswith(s + "/") for s in sdks)


def _decorator_tail(node: ast.expr) -> str:
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def hits(tree: ast.AST, sdk_names: set[str], near_names: set[str], hosts: tuple[str, ...]) -> list[tuple[int, int, int, str]]:
    """(first line, last line, level, what) for every sign in one file."""
    out: list[tuple[int, int, int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load):
                if node.id in sdk_names:
                    out.append((node.lineno, node.lineno, 2, CALLS))
                elif "prompt" in node.id.lower():
                    out.append((node.lineno, node.lineno, 2, PROMPT))
                elif node.id in near_names:
                    out.append((node.lineno, node.lineno, 1, NEAR))
        elif isinstance(node, ast.Constant):
            value = node.value
            if isinstance(value, str) and 3 < len(value) <= 300:
                last = node.end_lineno or node.lineno
                if any(host in value for host in hosts):
                    out.append((node.lineno, last, 2, CALLS))
                elif len(value) <= 120 and MODEL_ID.search(value):
                    out.append((node.lineno, last, 2, MODEL))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and "prompt" in t.id.lower() for t in targets):
                out.append((node.lineno, node.end_lineno or node.lineno, 2, PROMPT))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            last = node.end_lineno or node.lineno
            if "prompt" in node.name.lower():
                out.append((node.lineno, last, 2, PROMPT))
            if any(TOOL.search(_decorator_tail(d)) for d in node.decorator_list):
                out.append((node.lineno, last, 2, AGENT_TOOL))
        elif isinstance(node, ast.keyword):
            if node.arg and "prompt" in node.arg.lower():
                out.append((node.value.lineno, node.value.end_lineno or node.value.lineno, 2, PROMPT))
    return out
