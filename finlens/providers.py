"""Local Ollama and explicitly enabled hosted text providers. No automatic fallback."""
from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import json
import os

OLLAMA = "127.0.0.1:11434"
HOSTED = {
    "claude": ("ANTHROPIC_API_KEY", "ANTHROPIC_MODEL"),
    "gpt": ("OPENAI_API_KEY", "OPENAI_MODEL"),
}
MAX_OUTPUT = 768


class ProviderError(RuntimeError):
    """An error safe to display without credentials, request bodies or response text."""


@dataclass(frozen=True)
class Provider:
    name: str
    model: str
    key: str = field(default="", repr=False)


def configure(name="local", allow_paid=False, *, local_model=None):
    if name == "local":
        model = (local_model if local_model is not None else os.getenv("OLLAMA_MODEL", "mistral:latest")).strip()
        if not model or "cloud" in model.lower():
            raise ProviderError("Choose a locally installed Ollama model.")
        return [Provider(name, model)]
    if not allow_paid:
        raise ProviderError("Hosted inference disabled. Use local mode for zero API cost. "
                            "Hosted requests require --allow-paid and can incur charges.")
    names = list(HOSTED) if name == "compare" else [name]
    providers = []
    for item in names:
        key_var, model_var = HOSTED[item]
        key, model = os.getenv(key_var, "").strip(), os.getenv(model_var, "").strip()
        if not key or not model:
            raise ProviderError(f"Set both {key_var} and {model_var} for {item}.")
        providers.append(Provider(item, model, key))
    return providers


def installed_models():
    """List local Ollama candidates. Generation still checks the weights via /api/show."""
    connection = HTTPConnection(OLLAMA, timeout=2)
    try:
        connection.request("GET", "/api/tags")
        response = connection.getresponse()
        if response.status != 200:
            raise ProviderError("Ollama model discovery failed.")
        models = json.loads(response.read())["models"]
        return sorted({m["name"] for m in models if not m.get("remote_host")
                       and not m.get("remote_model") and "cloud" not in m["name"].lower()})
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError) as error:
        raise ProviderError("Unable to list models. Check local Ollama.") from error
    finally:
        connection.close()


def post(host, path, body, headers=None):
    """Fixed endpoints only. Do not follow redirects or send local prompts via a proxy."""
    connection = (HTTPConnection(host, timeout=240) if host == OLLAMA
                  else HTTPSConnection(host, timeout=120))
    try:
        connection.request("POST", path, json.dumps(body).encode(),
                           {"Content-Type": "application/json", **(headers or {})})
        response = connection.getresponse()
        if response.status != 200:
            hint = " Check ollama list and available memory." if host == OLLAMA else ""
            raise ProviderError(f"{host} returned HTTP {response.status}.{hint}")
        return json.loads(response.read())
    except (OSError, HTTPException, ValueError) as error:
        hint = " Start Ollama and check ollama list." if host == OLLAMA else ""
        raise ProviderError(f"Request to {host} failed ({type(error).__name__}).{hint}") from None
    finally:
        connection.close()


def generate(provider, instructions, prompt, schema):
    """Return generated text and reported token counts for a single model."""
    model = provider.model
    user = {"role": "user", "content": prompt}
    try:
        if provider.name == "local":
            info = post(OLLAMA, "/api/show", {"model": model})
            if info.get("remote_host") or info.get("remote_model") or not info.get("model_info"):
                raise ProviderError("Expected a local Ollama model with installed weights.")
            result = post(OLLAMA, "/api/chat", {
                "model": model, "stream": False, "think": False, "keep_alive": 0,
                "messages": [{"role": "system", "content": instructions}, user],
                "format": schema,
                "options": {"temperature": 0, "num_ctx": 4096, "num_predict": MAX_OUTPUT},
            })
            if not result.get("done") or result.get("done_reason") == "length":
                raise ProviderError("Incomplete local response.")
            return result["message"]["content"], {
                "input_tokens": result.get("prompt_eval_count"),
                "output_tokens": result.get("eval_count"),
            }
        if provider.name == "gpt":
            result = post("api.openai.com", "/v1/responses", {
                "model": model, "instructions": instructions, "input": prompt, "store": False,
                "max_output_tokens": MAX_OUTPUT,
                "text": {"format": {"type": "json_schema", "name": "grounded_answer",
                                    "strict": True, "schema": schema}},
            }, {"Authorization": f"Bearer {provider.key}"})
            if result.get("status") != "completed":
                raise ProviderError("Incomplete GPT response.")
            blocks = [part["text"] for item in result["output"] if item["type"] == "message"
                      for part in item["content"] if part["type"] == "output_text"]
        elif provider.name == "claude":
            result = post("api.anthropic.com", "/v1/messages", {
                "model": model, "system": instructions, "messages": [user],
                "max_tokens": MAX_OUTPUT,
                "output_config": {"format": {"type": "json_schema", "schema": schema}},
            }, {"x-api-key": provider.key, "anthropic-version": "2023-06-01"})
            if result.get("stop_reason") != "end_turn":
                raise ProviderError("Incomplete Claude response.")
            blocks = [part["text"] for part in result["content"] if part["type"] == "text"]
        else:
            raise ProviderError("Unknown provider.")
        if not blocks:
            raise ProviderError("No answer content returned.")
        usage = result.get("usage") or {}
        return "".join(blocks), {k: usage.get(k) for k in ("input_tokens", "output_tokens")}
    except (TypeError, KeyError, AttributeError) as error:
        raise ProviderError(f"Unexpected response from {provider.name}.") from error
