#!/usr/bin/env python3
"""Research -> script JSON -> independent supervisor audit.

Run from the MotionStudio-YT root. Ollama is the default local OpenAI-compatible
provider at OPENAI_BASE_URL; set OPENAI_PROVIDER=openai only for an explicit remote provider.
Network access is used for source research and Edge TTS; HTTP 429 is never retried.
"""
from __future__ import annotations

import argparse
import copy
import io
import ipaddress
import json
import os
import re
import socket
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from .media_pipeline import render_media
except ImportError:  # execução direta: python agents/pipeline_runner.py
    from media_pipeline import render_media

ROOT = Path(__file__).resolve().parents[1]
AGENTS = Path(__file__).resolve().parent
LOG_PATH = ROOT / "logs" / "execucao.log"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.hyperframes_components import COMPONENT_TYPES  # noqa: E402
from agents.elevenlabs_adapter import ElevenLabsAdapter, ElevenLabsAdapterError  # noqa: E402
from agents.llm_router import ModelRouter  # noqa: E402
from agents.script_enrichment import (  # noqa: E402
    VALID_TRANSITIONS,
    adapt_script_to_shorts,
    enrich_script_components,
    review_scene_timestamps,
)


def _load_dotenv_native(path: Path) -> None:
    """Load simple KEY=VALUE dotenv entries without printing or overriding the process environment."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return
    except OSError as exc:
        raise RuntimeError("Não foi possível ler o .env da raiz do projeto.") from exc

    for line in lines:
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        if entry.startswith("export "):
            entry = entry[7:].lstrip()
        key, separator, value = entry.partition("=")
        key = key.strip()
        if not separator or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            quote = value[0]
            value = value[1:-1]
            if quote == '"':
                value = value.replace(r'\"', '"').replace(r"\\", "\\")
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()
        os.environ.setdefault(key, value)


_load_dotenv_native(ROOT / ".env")
DEFAULT_MODEL = "qwen2.5:7b"
DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434/v1"
CHANNELS = ("Tech & Chips", "Finanças Explicadas")
ASPECTS = ("9:16", "16:9")
MAX_MODEL_RETRIES = 2
RETRY_BASE_SECONDS = 1.0
ACTIVE_RUN_DIR: Path | None = None
ACTIVE_STAGE = "startup"
PROGRESS_FILE: Path | None = None
CURRENT_PROGRESS = 0
ACTIVE_RESEARCH_TOOLS: Any = None


def _report_progress(stage: str, percent: int, message: str) -> None:
    """Append a small, secret-free JSONL event for the local backend worker."""
    global CURRENT_PROGRESS
    CURRENT_PROGRESS = max(CURRENT_PROGRESS, max(0, min(100, int(percent))))
    if stage == "completed":
        CURRENT_PROGRESS = 100
    event = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "stage": stage,
        "progress_percent": CURRENT_PROGRESS,
        "message": message[:240],
    }
    if PROGRESS_FILE is None:
        return
    try:
        PROGRESS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with PROGRESS_FILE.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + "\n")
            stream.flush()
    except OSError:
        print("Não foi possível registrar progresso do worker.", file=sys.stderr)

SCRIPT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "channel": {"type": "string", "enum": list(CHANNELS)},
        "aspect_ratio": {"type": "string", "enum": list(ASPECTS)},
        "project_title": {"type": "string"},
        "fontes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"titulo": {"type": "string"}, "url": {"type": "string"}},
                "required": ["titulo", "url"],
                "additionalProperties": False,
            },
        },
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "scene_id": {"type": "string"},
                    "role": {"type": "string"},
                    "top_title": {"type": "string"},
                    "bg_theme": {"type": "string"},
                    "character_preset": {"type": "string"},
                    "analogy_visual": {"type": "string"},
                    "narration": {"type": "string"},
                    "caption_highlights": {"type": "array", "items": {"type": "string"}},
                    "duration_sec": {"type": "number", "minimum": 0.5},
                },
                "required": [
                    "scene_id", "role", "top_title", "bg_theme", "character_preset",
                    "analogy_visual", "narration", "caption_highlights", "duration_sec",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": ["channel", "aspect_ratio", "project_title", "fontes", "scenes"],
    "additionalProperties": False,
}

RESEARCH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "channel": {"type": "string", "enum": list(CHANNELS)},
        "theme_angle": {"type": "string"},
        "suggested_title": {"type": "string"},
        "verified_facts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "context": {"type": "string"},
                    "source_urls": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["claim", "context", "source_urls"],
                "additionalProperties": False,
            },
        },
        "gaps": {"type": "array", "items": {"type": "string"}},
        "research_sources": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "url": {"type": "string"},
                    "publisher": {"type": "string"},
                    "published_at": {"type": "string"},
                    "summary": {"type": "string"},
                },
                "required": ["title", "url", "publisher", "published_at", "summary"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["channel", "theme_angle", "suggested_title", "verified_facts", "gaps", "research_sources"],
    "additionalProperties": False,
}

AUDIT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "approved": {"type": "boolean"},
        "issues": {"type": "array", "items": {"type": "string"}},
        "corrected_script": copy.deepcopy(SCRIPT_SCHEMA),
    },
    "required": ["approved", "issues", "corrected_script"],
    "additionalProperties": False,
}

TOOL_DEFS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search recent news using Google News RSS. Use this for current topic discovery and source finding.",
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_page",
            "description": "Open and extract readable text from a public page URL returned by web_search or provided as a seed source. Read sources before calling a claim verified.",
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
                "additionalProperties": False,
            },
        },
    },
]

BANNED = re.compile(
    r"(?i:\bN\s*/\s*D\b|não\s+informado|\bTBD\b|\[\s*(?:PENDENTE|TODO)\s*\])|"
    r"(?<!\w)TODO(?!\w)(?=\s*(?:[:\]\[.,;!?]|$))"
)
UPPERCASE_TODO = re.compile(r"\bTODO\b")
PLACEHOLDER = re.compile(r"\[[^\]\r\n]{1,100}\]|\{\{[^{}\r\n]{1,100}\}\}|\b(?:placeholder|nome do apresentador|inserir nome)\b", re.I)
MID_VIDEO_CTA = re.compile(
    r"\b(inscreva(?:-se)?|se inscreva|assine o canal|deixe seu like|curta o vídeo|"
    r"comente(?: aqui)?|deixe um comentário|subscribe|like and subscribe)\b", re.I
)


def _load_text(name: str) -> str:
    path = AGENTS / name
    if not path.is_file():
        raise FileNotFoundError(f"Arquivo de instrução ausente: {path}")
    return path.read_text(encoding="utf-8")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _verified_source_pairs(research: dict[str, Any]) -> list[dict[str, str]]:
    """Return exact, deduplicated title/URL pairs captured in validated research."""
    pairs: list[dict[str, str]] = []
    seen: set[str] = set()
    for source in research.get("research_sources", []):
        if not isinstance(source, dict):
            continue
        title = str(source.get("title", "")).strip()
        url = str(source.get("url", "")).strip()
        if not title or not url or url in seen:
            continue
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
            continue
        pairs.append({"titulo": title, "url": url})
        seen.add(url)
    return pairs


def lock_script_sources(script: dict[str, Any], research: dict[str, Any]) -> dict[str, Any]:
    """Replace model-supplied citations with the exact source set returned by the researcher."""
    expected = _verified_source_pairs(research)
    if len(expected) < 2:
        raise RuntimeError("Não há duas fontes verificadas para anexar ao roteiro.")
    changed = script.get("fontes") != expected
    script["fontes"] = copy.deepcopy(expected)
    return {"model_sources_replaced": changed, "source_count": len(expected),
            "source_urls": [item["url"] for item in expected]}


def _short_summary(text: str, limit: int = 360) -> str:
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    boundary = max(text.rfind(". ", 0, limit), text.rfind("! ", 0, limit), text.rfind("? ", 0, limit))
    if boundary >= limit // 2:
        return text[:boundary + 1]
    return text[:limit].rsplit(" ", 1)[0].rstrip(".,;:") + "…"


def write_description(path: Path, title: str, summary: str,
                      sources: list[dict[str, str]]) -> str:
    """Write a paste-ready description using only verified source records."""
    lines = [f"Título sugerido: {title.strip()}", "", "Resumo:", _short_summary(summary), "", "Fontes:"]
    for source in sources:
        lines.extend((f"- {source['titulo']}", f"  {source['url']}"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


def _slug(text: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", text.casefold().encode("ascii", "ignore").decode()).strip("-")
    return value[:48] or "pauta-atual"


def _strip_html(value: str) -> str:
    from bs4 import BeautifulSoup
    return " ".join(BeautifulSoup(value or "", "html.parser").get_text(" ", strip=True).split())


def _publisher_domain(url: str) -> str:
    host = (urllib.parse.urlsplit(url).hostname or "").casefold().removeprefix("www.")
    labels = host.split(".")
    if len(labels) >= 3 and labels[-1] in {"br", "uk", "au", "nz", "jp", "cn"} and labels[-2] in {"com", "org", "gov", "net", "edu", "co"}:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:]) if len(labels) >= 2 else host


def _public_http_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        raise ValueError("URL não é HTTP(S) pública")
    host = parts.hostname.rstrip(".")
    try:
        addresses = {ipaddress.ip_address(host)} if re.fullmatch(r"[0-9a-fA-F:.]+", host) else {
            ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(host, None)
        }
    except (OSError, ValueError):
        raise ValueError("host não resolveu")
    if not addresses or any(not addr.is_global for addr in addresses):
        raise ValueError("host local ou não público bloqueado")
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))


class ResearchTools:
    """Narrow web-search tools; page fetches are restricted to RSS results or seed URLs."""
    def __init__(self, seed_urls: list[str] | None = None) -> None:
        self.seed_urls = [_public_http_url(url) for url in (seed_urls or [])]
        self.allowed_urls: set[str] = set(self.seed_urls)
        self.read_urls: set[str] = set()
        self.pages_read: list[dict[str, str]] = []
        self.search_count = 0
        self.search_results: list[dict[str, str]] = []
        self.pages_content: list[dict[str, str]] = []
        self.search_diagnostics: list[dict[str, Any]] = []
        self.fetch_attempt_count = 0
        self.fetch_failures: list[dict[str, Any]] = []

    @staticmethod
    def _get_requests():
        try:
            import requests
            return requests
        except ImportError as exc:
            raise RuntimeError("Instale as dependências com: python3 -m pip install -r agents/requirements.txt") from exc

    @staticmethod
    def _failure_reason(exc: BaseException, status_code: int | None = None) -> str:
        status_code = status_code or getattr(getattr(exc, "response", None), "status_code", None)
        if status_code and int(status_code) >= 400:
            return f"HTTP {int(status_code)}"
        if isinstance(exc, ValueError):
            return str(exc)[:180]
        name = type(exc).__name__
        if "Timeout" in name:
            return f"{name} (tempo esgotado)"
        if "Connection" in name:
            return f"{name} (falha de conexão)"
        return name

    def search(self, query: str) -> dict[str, Any]:
        query = query.strip()
        if not query:
            return {"error": "Consulta vazia."}
        self.search_count += 1
        try:
            requests = self._get_requests()
        except Exception as exc:
            reason = self._failure_reason(exc)
            self.search_diagnostics.append({"result_count": 0, "error": reason})
            return {"query": query, "error": f"Busca RSS falhou: {reason}", "results": []}
        params = urllib.parse.urlencode({
            "q": query, "hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419",
        })
        url = "https://news.google.com/rss/search?" + params
        response = None
        try:
            response = requests.get(url, timeout=(8, 20), headers={"User-Agent": "MotionStudioResearch/1.0"})
            response.raise_for_status()
            root = ET.fromstring(response.content)
            results = []
            seen_urls: set[str] = set()
            for item in root.findall("./channel/item"):
                if len(results) >= 8:
                    break
                raw_link = (item.findtext("link") or "").strip()
                title = _strip_html(item.findtext("title") or "")
                if not raw_link or not title:
                    continue
                try:
                    link = _public_http_url(raw_link)
                except ValueError:
                    continue
                if link in seen_urls:
                    continue
                seen_urls.add(link)
                self.allowed_urls.add(link)
                result = {
                    "title": title,
                    "url": link,
                    "publisher": _strip_html(item.findtext("source") or ""),
                    "published_at": (item.findtext("pubDate") or "").strip(),
                    "snippet": _strip_html(item.findtext("description") or "")[:1200],
                }
                results.append(result)
                self.search_results.append(result)
            self.search_diagnostics.append({"result_count": len(results), "error": None})
            return {"query": query, "results": results}
        except Exception as exc:
            reason = self._failure_reason(exc, getattr(response, "status_code", None))
            self.search_diagnostics.append({"result_count": 0, "error": reason})
            return {"query": query, "error": f"Busca RSS falhou: {reason}", "results": []}

    def fetch(self, url: str) -> dict[str, Any]:
        self.fetch_attempt_count += 1
        context: dict[str, Any] = {
            "host": (urllib.parse.urlsplit(url).hostname or "")[:160],
            "http_status": None,
            "content_type": "",
            "text_length": None,
        }
        if url not in self.allowed_urls:
            reason = "URL não veio de um resultado de busca desta execução."
            self.fetch_failures.append({**context, "reason": reason})
            return {"url": url, "error": reason}
        try:
            requests = self._get_requests()
        except Exception as exc:
            reason = self._failure_reason(exc)
            self.fetch_failures.append({**context, "reason": reason})
            return {"url": url, "error": f"Não foi possível ler a página: {reason}"}
        current = url
        response = None
        try:
            for _ in range(6):
                current = _public_http_url(current)
                context["host"] = (urllib.parse.urlsplit(current).hostname or "")[:160]
                response = None
                response = requests.get(
                    current, timeout=(8, 25), allow_redirects=False, stream=True,
                    headers={"User-Agent": "Mozilla/5.0 (compatible; MotionStudioResearch/1.0)"},
                )
                context["http_status"] = getattr(response, "status_code", None)
                if response.is_redirect or response.is_permanent_redirect:
                    location = response.headers.get("Location")
                    response.close()
                    response = None
                    if not location:
                        raise ValueError("redirect sem destino")
                    current = urllib.parse.urljoin(current, location)
                    continue
                response.raise_for_status()
                ctype = response.headers.get("Content-Type", "").lower()
                context["content_type"] = ctype[:120]
                is_pdf = "application/pdf" in ctype or urllib.parse.urlsplit(current).path.lower().endswith(".pdf")
                if ctype and not is_pdf and not any(kind in ctype for kind in ("text/html", "application/xhtml+xml", "text/plain")):
                    raise ValueError(f"tipo de conteúdo não textual: {ctype}")
                chunks, size = [], 0
                for chunk in response.iter_content(65536):
                    size += len(chunk)
                    if size > 10_000_000:
                        raise ValueError("página excede o limite de 10 MB")
                    chunks.append(chunk)
                raw = b"".join(chunks)
                response.close()
                if is_pdf:
                    try:
                        from pypdf import PdfReader
                        reader = PdfReader(io.BytesIO(raw))
                        extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
                    except Exception as exc:
                        raise ValueError(f"não foi possível extrair o PDF com pypdf: {type(exc).__name__}") from exc
                    title = Path(urllib.parse.urlsplit(current).path).name or "Documento PDF"
                    text = " ".join(extracted.split())[:10000]
                else:
                    from bs4 import BeautifulSoup
                    soup = BeautifulSoup(raw, "html.parser")
                    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "header", "form"]):
                        tag.decompose()
                    title = (soup.title.get_text(" ", strip=True) if soup.title else "")
                    main = soup.find("article") or soup.find("main") or soup.body or soup
                    text = " ".join(main.get_text(" ", strip=True).split())[:10000]
                context["text_length"] = len(text)
                if len(text) < 350:
                    raise ValueError(f"texto extraído muito curto ({len(text)} caracteres; mínimo 350)")
                self.read_urls.update((url, current))
                self.allowed_urls.add(current)
                if not any(page["resolved_url"] == current for page in self.pages_read):
                    self.pages_read.append({"url": url, "resolved_url": current})
                self.pages_content.append({
                    "url": url, "resolved_url": current,
                    "publisher": _publisher_domain(current), "title": title, "text": text,
                })
                return {"url": url, "resolved_url": current, "title": title, "text": text}
            raise ValueError("limite de redirects excedido")
        except Exception as exc:
            if response is not None:
                response.close()
            reason = self._failure_reason(exc, context.get("http_status"))
            self.fetch_failures.append({**context, "reason": reason})
            return {"url": url, "error": f"Não foi possível ler a página: {reason}"}

    def open_independent_pages(self, minimum_publishers: int = 2, max_pages: int = 6) -> list[dict[str, Any]]:
        """Open seed and search-result URLs until pages from independent publishers are read."""
        read_domains = {
            _publisher_domain(page.get("resolved_url") or page.get("url", ""))
            for page in self.pages_read
        }
        candidates = list(self.seed_urls) + [item["url"] for item in self.search_results]
        opened: list[dict[str, Any]] = []
        attempted: set[str] = set()
        for require_new_domain in (True, False):
            for url in candidates:
                if len(read_domains) >= minimum_publishers or len(opened) >= max_pages:
                    return opened
                if url in attempted or url in self.read_urls:
                    continue
                domain = _publisher_domain(url)
                if require_new_domain and domain in read_domains:
                    continue
                attempted.add(url)
                result = self.fetch(url)
                if "text" not in result:
                    continue
                opened.append(result)
                read_domains.add(_publisher_domain(result.get("resolved_url") or url))
        return opened

    @staticmethod
    def _failure_category(reason: str) -> str:
        lowered = reason.casefold()
        if lowered.startswith("texto extraído muito curto"):
            return "texto extraído abaixo do mínimo"
        if lowered.startswith("http "):
            return reason.split(" ", 2)[0] + " " + reason.split(" ", 2)[1]
        if "tempo esgotado" in lowered:
            return "timeout"
        if "falha de conexão" in lowered:
            return "falha de conexão"
        if "host local ou não público" in lowered:
            return "host não público bloqueado"
        if "tipo de conteúdo não textual" in lowered:
            return "conteúdo não textual"
        if "redirect" in lowered:
            return "redirecionamento inválido/excedido"
        return reason[:90]

    def diagnostic_summary(self) -> dict[str, Any]:
        rss_results = sum(int(item.get("result_count", 0)) for item in self.search_diagnostics)
        rss_errors = [item["error"] for item in self.search_diagnostics if item.get("error")]
        rss_empty = sum(
            1 for item in self.search_diagnostics
            if not item.get("error") and int(item.get("result_count", 0)) == 0
        )
        categories: dict[str, int] = {}
        for item in self.fetch_failures:
            category = self._failure_category(str(item.get("reason", "erro desconhecido")))
            categories[category] = categories.get(category, 0) + 1
        if categories:
            failure_summary = "falhas de leitura: " + ", ".join(
                f"{category} ({count})" for category, count in sorted(categories.items())
            )
        elif rss_errors:
            failure_summary = "requisição RSS indisponível: " + ", ".join(sorted(set(rss_errors)))
        elif rss_empty:
            failure_summary = "RSS sem resultados"
        elif self.fetch_attempt_count:
            failure_summary = "páginas tentadas, mas nenhuma legível"
        else:
            failure_summary = "nenhuma página independente foi tentada"
        hosts = sorted({str(item.get("host", "")) for item in self.fetch_failures if item.get("host")})
        return {
            "rss_searches": len(self.search_diagnostics),
            "rss_results": rss_results,
            "rss_empty_searches": rss_empty,
            "rss_errors": rss_errors,
            "fetch_attempts": self.fetch_attempt_count,
            "pages_read": len(self.pages_read),
            "fetch_failures": len(self.fetch_failures),
            "failure_categories": categories,
            "failed_hosts": hosts[:12],
            "page_failures": [
                {
                    "host": str(item.get("host", ""))[:160],
                    "http_status": item.get("http_status"),
                    "content_type": str(item.get("content_type", ""))[:120],
                    "text_length": item.get("text_length"),
                    "category": self._failure_category(str(item.get("reason", "erro desconhecido"))),
                    "reason": str(item.get("reason", "erro desconhecido"))[:180],
                }
                for item in self.fetch_failures[:12]
            ],
            "failure_summary": failure_summary[:240],
        }

    def invoke(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "web_search":
            return self.search(str(args.get("query", "")))
        if name == "fetch_page":
            return self.fetch(str(args.get("url", "")))
        return {"error": f"Ferramenta desconhecida: {name}"}


def _tool_chat(client, model: str, system: str, user: str, schema_name: str,
               schema: dict[str, Any], tools: ResearchTools, max_tokens: int = 3600) -> tuple[dict[str, Any], int]:
    """Call the model with strict JSON and bounded serial tool rounds."""
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    tool_rounds = 0
    for _ in range(8):
        message = _create_with_choice_retry(client, model, {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "tools": TOOL_DEFS,
            "tool_choice": "auto",
            "parallel_tool_calls": False,
        })
        if message.tool_calls:
            tool_rounds += 1
            messages.append(message.model_dump(exclude_none=True))
            for call in message.tool_calls:
                try:
                    args = json.loads(call.function.arguments or "{}")
                    result = tools.invoke(call.function.name, args)
                except Exception as exc:
                    result = {"error": f"Argumentos/ferramenta inválidos: {type(exc).__name__}: {exc}"}
                messages.append({
                    "role": "tool", "tool_call_id": call.id,
                    "content": json.dumps(result, ensure_ascii=False),
                })
            continue
        content = message.content
        if not content:
            raise RuntimeError(f"O modelo não retornou conteúdo estruturado (refusal={message.refusal!r}).")
        messages.append(message.model_dump(exclude_none=True))
        if isinstance(tools, ResearchTools):
            tools.open_independent_pages(minimum_publishers=2)
            opened_domains = {
                _publisher_domain(page.get("resolved_url") or page.get("url", ""))
                for page in tools.pages_read
            }
            if len(opened_domains) < 2:
                diagnostics = tools.diagnostic_summary()
                raise RuntimeError(
                    f"Pesquisa interrompida: páginas legíveis de {len(opened_domains)} de 2 publicadores independentes. "
                    f"{diagnostics['failure_summary']}; RSS={diagnostics['rss_results']} resultado(s), "
                    f"tentativas={diagnostics['fetch_attempts']}, páginas lidas={diagnostics['pages_read']}."
                )
            # Remove the preliminary model answer so unsupported claims cannot anchor the final dossier.
            if messages and messages[-1].get("role") == "assistant" and not messages[-1].get("tool_calls"):
                messages.pop()
            page_context = [
                {
                    "title": page.get("title", ""), "url": page.get("url", ""),
                    "resolved_url": page.get("resolved_url", ""),
                    "publisher": page.get("publisher", ""), "text": page.get("text", "")[:5000],
                }
                for page in tools.pages_content[:6]
            ]
            allowed_citation_urls = sorted({
                url for page in tools.pages_read for url in (page.get("url", ""), page.get("resolved_url", "")) if url
            })
            messages.append({
                "role": "user",
                "content": "Use exclusivamente as URLs exatas da lista permitida; não cite links internos, não invente nem encurte URLs. Para tema HBM, cada fato verificado deve mencionar HBM e tratar de arquitetura, memória ou largura de banda HBM; omita contagens de núcleos e benchmarks genéricos. Não invente data de publicação; use string vazia quando a página não a informar. Descarte afirmações sem apoio nos textos abertos.\nURLs permitidas: "
                + json.dumps(allowed_citation_urls, ensure_ascii=False)
                + "\nPáginas efetivamente abertas: " + json.dumps(page_context, ensure_ascii=False),
            })
        messages.append({
            "role": "user",
            "content": "Agora devolva somente o JSON final completo, obedecendo estritamente ao schema fornecido. Sem markdown ou texto extra.",
        })
        final_message = _create_with_choice_retry(client, model, {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": schema},
            },
        })
        if not final_message.content:
            raise RuntimeError(f"O modelo não finalizou JSON estruturado (refusal={final_message.refusal!r}).")
        try:
            return json.loads(final_message.content), tool_rounds
        except json.JSONDecodeError as exc:
            reason = f"JSON de pesquisa inválido ou truncado: {exc}"
            time.sleep(0.5)
            _record_model_event(
                "retry", model=model, attempt=1, max_retries=1, wait_seconds=0.5,
                retryable=True, reason=reason,
            )
            repair_messages = messages + [{
                "role": "user",
                "content": "A resposta final anterior ficou incompleta ou não era JSON válido. Recomece a resposta final do zero, mantendo todas as URLs exatas e respeitando o schema. Seja conciso: no máximo 3 fatos, 2 lacunas, claim e contexto curtos e resumo de fonte com até 180 caracteres. Retorne o objeto JSON completo, sem markdown.",
            }]
            repaired_message = _create_with_choice_retry(client, model, {
                "model": model,
                "messages": repair_messages,
                "max_tokens": max(max_tokens + 800, 3000),
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": schema_name, "strict": True, "schema": schema},
                },
            })
            if not repaired_message.content:
                raise RuntimeError("O modelo não retornou conteúdo na única recuperação de JSON.")
            try:
                return json.loads(repaired_message.content), tool_rounds
            except json.JSONDecodeError as retry_exc:
                raise RuntimeError(f"O JSON continuou inválido após uma recuperação: {retry_exc}") from retry_exc
    raise RuntimeError("Limite de 8 rodadas de ferramentas excedido sem resposta final.")


def _plain_chat(client, model: str, system: str, user: str, schema_name: str,
                schema: dict[str, Any], max_tokens: int = 3000) -> dict[str, Any]:
    message = _create_with_choice_retry(client, model, {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "max_tokens": max_tokens,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": schema_name, "strict": True, "schema": schema},
        },
    })
    if not message.content:
        raise RuntimeError(f"O modelo não retornou conteúdo estruturado (refusal={message.refusal!r}).")
    try:
        return json.loads(message.content)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"O modelo retornou JSON inválido: {exc}") from exc


def _text_fields(value: Any, prefix: str = "") -> list[tuple[str, str]]:
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            found.extend(_text_fields(item, f"{prefix}.{key}" if prefix else key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(_text_fields(item, f"{prefix}[{index}]"))
    elif isinstance(value, str):
        found.append((prefix, value))
    return found


def _spoken_words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9]+", " ", text.casefold().encode("ascii", "ignore").decode()).split()


def normalize_verified_hbm_phrases(script: dict[str, Any]) -> int:
    """Correct two known HBM wording errors using the opened Micron terminology."""
    changes = 0
    scenes = script.get("scenes", []) if isinstance(script, dict) else []
    replacements = (
        (re.compile(r"\bTrench[-\s]+Single[-\s]+Via\s+Stacks?\b", re.I), "through-silicon vias"),
        (re.compile(r"\bdesenvolvid[oa]s?\s+pela\s+Micron\b", re.I), "descrita pela Micron"),
        (re.compile(r"\bdeveloped\s+by\s+Micron\b", re.I), "described by Micron"),
    )
    for scene in scenes if isinstance(scenes, list) else []:
        if not isinstance(scene, dict):
            continue
        narration = str(scene.get("narration", ""))
        for pattern, replacement in replacements:
            narration, count = pattern.subn(replacement, narration)
            changes += count
        scene["narration"] = narration
    return changes


def align_highlights_to_narration(script: dict[str, Any]) -> int:
    """Replace mismatched highlights with the longest exact phrase found in that scene's speech."""
    changes = 0
    scenes = script.get("scenes", []) if isinstance(script, dict) else []
    stop_words = {"a", "as", "o", "os", "e", "de", "da", "do", "das", "dos", "em", "um", "uma", "para", "por", "com", "que", "no", "na", "nos", "nas", "ao", "à"}
    for scene in scenes if isinstance(scenes, list) else []:
        if not isinstance(scene, dict) or not isinstance(scene.get("caption_highlights"), list):
            continue
        narration = str(scene.get("narration", ""))
        raw_tokens = re.findall(r"\S+", narration)
        flat_words: list[str] = []
        owners: list[int] = []
        for raw_index, raw_token in enumerate(raw_tokens):
            for word in _spoken_words(raw_token):
                flat_words.append(word)
                owners.append(raw_index)
        spoken = " " + " ".join(flat_words) + " "
        for highlight_index, highlight in enumerate(scene["caption_highlights"]):
            highlight_words = _spoken_words(str(highlight))
            if not highlight_words or (" " + " ".join(highlight_words) + " ") in spoken:
                continue
            replacement = ""
            for length in range(len(highlight_words), 0, -1):
                found = False
                for h_start in range(len(highlight_words) - length + 1):
                    phrase_words = highlight_words[h_start:h_start + length]
                    if length == 1 and phrase_words[0] in stop_words:
                        continue
                    for n_start in range(len(flat_words) - length + 1):
                        if flat_words[n_start:n_start + length] != phrase_words:
                            continue
                        raw_start = owners[n_start]
                        raw_end = owners[n_start + length - 1]
                        candidate = " ".join(raw_tokens[raw_start:raw_end + 1]).strip()
                        if candidate and len(candidate) <= 32:
                            replacement = candidate
                            found = True
                            break
                    if found:
                        break
                if found:
                    break
            if not replacement:
                first_sentence = re.split(r"(?<=[.!?])\s+", narration.strip(), maxsplit=1)[0]
                sentence_tokens = re.findall(r"\S+", first_sentence)
                start = next((i for i, token in enumerate(sentence_tokens) if any(word not in stop_words for word in _spoken_words(token))), 0)
                fallback_tokens = sentence_tokens[start:start + 4]
                while fallback_tokens and len(" ".join(fallback_tokens)) > 32:
                    fallback_tokens.pop()
                replacement = " ".join(fallback_tokens).strip()
            if replacement:
                scene["caption_highlights"][highlight_index] = replacement
                changes += 1
    return changes


def validate_script_evidence(script: dict[str, Any], research: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    facts = research.get("verified_facts", []) if isinstance(research, dict) else []
    evidence = " ".join(
        f"{fact.get('claim', '')} {fact.get('context', '')}"
        for fact in facts if isinstance(fact, dict)
    )
    if not re.search(r"\bhbm(?:[234](?:e)?)?\b", evidence, re.I):
        return errors
    public_text = " ".join(text for _, text in _text_fields(script))
    if re.search(r"\bHBM\b.{0,60}\b(?:desenvolvid[ao]|inventad[ao]|criad[ao])\b.{0,40}\bMicron\b|\bMicron\b.{0,40}\b(?:developed|invented|created|desenvolveu|inventou|criou)\b.{0,30}\bHBM\b", public_text, re.I):
        errors.append("O dossiê não afirma que a Micron criou ou desenvolveu a arquitetura HBM.")
    if re.search(r"\bTrench[-\s]+Single[-\s]+Via\s+Stacks?\b", public_text, re.I):
        errors.append("Expansão de TSV sem suporte: a fonte Micron usa through-silicon vias.")
    allowed_generations = set(re.findall(r"\bhbm\s*([234])(?:e)?\b", evidence, re.I))
    for generation in sorted(set(re.findall(r"\bhbm\s*([234])(?:e)?\b", public_text, re.I))):
        if generation not in allowed_generations:
            errors.append(f"Geração HBM{generation} não está confirmada no dossiê; não associe gerações de fabricantes/produtos diferentes.")
    metric_pattern = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?\s*(?:TB\s*/\s*s|GB|GHz|%)", re.I)
    evidence_metrics = {
        re.sub(r"\s+", "", match.group(0).casefold()).replace(",", ".")
        for match in metric_pattern.finditer(evidence)
    }
    for match in metric_pattern.finditer(public_text):
        metric = re.sub(r"\s+", "", match.group(0).casefold()).replace(",", ".")
        if metric not in evidence_metrics:
            errors.append(f"Especificação numérica sem correspondência literal no dossiê: {match.group(0)}.")
    return errors


def build_verified_hbm_fallback_script(research: dict[str, Any], scene_count: int) -> dict[str, Any] | None:
    """Build one concise HBM script only when each included fact is explicitly source-verified."""
    if research.get("channel") != "Tech & Chips" or scene_count != 3:
        return None
    facts = research.get("verified_facts", [])
    micron_architecture = any(
        "micron.com" in " ".join(fact.get("source_urls", [])).casefold()
        and all(term in f"{fact.get('claim', '')} {fact.get('context', '')}".casefold()
                for term in ("dram", "empilhada em 3d", "tsv", "microbump"))
        for fact in facts if isinstance(fact, dict)
    )
    micron_interposer = any(
        "micron.com" in " ".join(fact.get("source_urls", [])).casefold()
        and "interposer de silício" in f"{fact.get('claim', '')} {fact.get('context', '')}".casefold()
        and "system-in-package" in f"{fact.get('claim', '')} {fact.get('context', '')}".casefold()
        for fact in facts if isinstance(fact, dict)
    )
    amd_mi300x = any(
        "amd.com" in " ".join(fact.get("source_urls", [])).casefold()
        and all(term in f"{fact.get('claim', '')} {fact.get('context', '')}".casefold()
                for term in ("mi300x", "hbm3", "192 gb", "5.3 tb/s", "pico"))
        for fact in facts if isinstance(fact, dict)
    )
    if not (micron_architecture and micron_interposer and amd_mi300x):
        return None
    script = {
        "channel": "Tech & Chips",
        "aspect_ratio": "9:16",
        "project_title": "Como a memória HBM funciona em aceleradores de IA",
        "scenes": [
            {
                "scene_id": "short_01", "role": "hook", "top_title": "HBM EMPILHADA EM 3D",
                "bg_theme": "paper_dark_amber_alert", "character_preset": "blocker_cutout_character",
                "analogy_visual": "stacked_hbm_memory_chip_with_tsv_microbump_connections",
                "narration": "HBM é uma arquitetura de DRAM empilhada em 3D. A Micron descreve dies conectados por TSVs, ou through-silicon vias, que atravessam o silício, além de microbumps entre as camadas.",
                "caption_highlights": ["DRAM empilhada em 3D", "through-silicon vias", "microbumps"],
                "duration_sec": 12.0,
            },
            {
                "scene_id": "short_02", "role": "explanation", "top_title": "INTERPOSER DE SILÍCIO",
                "bg_theme": "paper_slate_cyan_flow", "character_preset": "inspector_cutout_character",
                "analogy_visual": "silicon_interposer_memory_connection_with_cpu_gpu",
                "narration": "A Micron descreve a integração da HBM com um interposer de silício em um encapsulamento system-in-package, ou SiP. Assim, a memória fica próxima ao processador dentro do mesmo conjunto.",
                "caption_highlights": ["interposer de silício", "system-in-package", "SiP"],
                "duration_sec": 13.0,
            },
            {
                "scene_id": "short_03", "role": "payoff", "top_title": "HBM3 NO MI300X",
                "bg_theme": "paper_dark_amber_alert", "character_preset": "alert_pointer_cutout_character",
                "analogy_visual": "mi300x_hbm3_dedicated_memory_chip_specification",
                "narration": "A ficha oficial do AMD Instinct MI300X lista memória HBM3 e 192 GB dedicados. É um exemplo específico de configuração; a capacidade não deve ser generalizada para todos os aceleradores de IA.",
                "caption_highlights": ["HBM3", "192 GB dedicados", "exemplo específico"],
                "duration_sec": 15.0,
            },
        ],
    }
    per_scene_words = [len(_spoken_words(scene["narration"])) for scene in script["scenes"]]
    if any(not 25 <= count <= 33 for count in per_scene_words):
        return None
    return script


def build_supervisor_research_context(research: dict[str, Any]) -> dict[str, Any]:
    """Pass source-locked public facts to the auditor without internal gaps or scraped-page noise."""
    verified_facts = []
    for fact in research.get("verified_facts", []):
        if not isinstance(fact, dict):
            continue
        verified_facts.append({
            "claim": str(fact.get("claim", "")),
            "source_urls": [str(url) for url in fact.get("source_urls", []) if isinstance(url, str)],
        })
    return {
        "channel": research.get("channel", ""),
        "theme_angle": research.get("theme_angle", ""),
        "verified_facts": verified_facts,
        "research_sources": _verified_source_pairs(research),
        "audit_note": "Gaps são internos. Audite fatos e URLs; o campo fontes deve copiar exatamente os pares titulo/url de research_sources. A validação local rejeita qualquer título ou URL diferente.",
    }


def validate_script(script: dict[str, Any], channel: str, aspect: str, scene_count: int,
                    research: dict[str, Any] | None = None) -> list[str]:
    errors: list[str] = []
    required_root = {"channel", "aspect_ratio", "project_title", "scenes"}
    allowed_roots = {frozenset(required_root), frozenset(required_root | {"fontes"})}
    if frozenset(script) not in allowed_roots or (research is not None and "fontes" not in script):
        expected = sorted(required_root | ({"fontes"} if research is not None else set()))
        errors.append(f"Campos raiz inválidos; para esta execução são exigidos: {expected}")
        return errors
    if research is not None:
        expected_sources = _verified_source_pairs(research)
        provided_sources = script.get("fontes")
        if not isinstance(provided_sources, list) or len(provided_sources) < 2:
            errors.append("fontes deve conter ao menos duas fontes verificadas do Pesquisador.")
        else:
            seen_source_urls: set[str] = set()
            exact_pairs = {(item["titulo"], item["url"]) for item in expected_sources}
            for index, item in enumerate(provided_sources, start=1):
                if not isinstance(item, dict) or set(item) != {"titulo", "url"}:
                    errors.append(f"fonte {index}: estrutura deve conter exatamente titulo e url.")
                    continue
                pair = (item.get("titulo"), item.get("url"))
                if pair not in exact_pairs:
                    errors.append(f"fonte {index}: título/URL não corresponde exatamente a uma fonte real retornada pelo Pesquisador.")
                url = item.get("url")
                if isinstance(url, str) and url in seen_source_urls:
                    errors.append(f"URL de fonte duplicada: {url}")
                if isinstance(url, str):
                    seen_source_urls.add(url)
    if script["channel"] != channel:
        errors.append("Canal divergente da entrada.")
    if script["aspect_ratio"] != aspect:
        errors.append("aspect_ratio divergente da entrada.")
    if not isinstance(script["project_title"], str) or not script["project_title"].strip():
        errors.append("project_title vazio.")
    elif BANNED.search(script["project_title"]) or UPPERCASE_TODO.search(script["project_title"]) or PLACEHOLDER.search(script["project_title"]):
        errors.append("project_title: placeholder proibido; remova o token TODO em caixa alta por completo, mesmo quando usado como palavra portuguesa.")
    scenes = script["scenes"]
    if not isinstance(scenes, list) or len(scenes) != scene_count:
        errors.append(f"Esperadas exatamente {scene_count} cenas.")
        return errors
    required_scene = {
        "scene_id", "role", "top_title", "bg_theme", "character_preset",
        "analogy_visual", "narration", "caption_highlights", "duration_sec",
    }
    optional_scene = {"component_type", "component_props", "lower_third", "transition"}
    scene_ids: set[str] = set()
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict) or not required_scene.issubset(scene) or not set(scene).issubset(required_scene | optional_scene):
            errors.append(f"Cena {index}: chaves ausentes ou não previstas no schema.")
            continue
        comp_type = scene.get("component_type")
        if comp_type is not None and comp_type not in COMPONENT_TYPES:
            errors.append(f"Cena {index}: component_type inválido ({comp_type}).")
        comp_props = scene.get("component_props")
        if comp_props is not None and not isinstance(comp_props, dict):
            errors.append(f"Cena {index}: component_props deve ser um objeto JSON.")
        lower_third = scene.get("lower_third")
        if lower_third is not None and (
            not isinstance(lower_third, dict) or not str(lower_third.get("title") or "").strip()
        ):
            errors.append(f"Cena {index}: lower_third deve conter title não vazio.")
        transition = scene.get("transition")
        if transition is not None and transition not in VALID_TRANSITIONS:
            errors.append(f"Cena {index}: transition inválida ({transition}).")
        if not all(isinstance(scene[key], str) and scene[key].strip() for key in (
            "scene_id", "role", "top_title", "bg_theme", "character_preset", "analogy_visual", "narration"
        )):
            errors.append(f"Cena {index}: campos textuais obrigatórios vazios ou inválidos.")
        if scene.get("scene_id") in scene_ids:
            errors.append(f"ID de cena repetido: {scene.get('scene_id')}")
        scene_ids.add(scene.get("scene_id", ""))
        duration = scene.get("duration_sec")
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration < 0.5:
            errors.append(f"Cena {index}: duration_sec deve ser número >= 0.5.")
        highlights = scene.get("caption_highlights")
        if not isinstance(highlights, list) or not 1 <= len(highlights) <= 5 or not all(isinstance(x, str) and x.strip() for x in highlights):
            errors.append(f"Cena {index}: caption_highlights deve conter de 1 a 5 textos não vazios.")
        narration_norm = re.sub(r"[^a-z0-9]+", " ", scene.get("narration", "").casefold().encode("ascii", "ignore").decode())
        for highlight in highlights if isinstance(highlights, list) else []:
            highlight_norm = re.sub(r"[^a-z0-9]+", " ", str(highlight).casefold().encode("ascii", "ignore").decode()).strip()
            if highlight_norm and highlight_norm not in narration_norm:
                errors.append(f"Cena {index}: destaque não encontrado literalmente na narração: {highlight}")
        for field, text in _text_fields(scene):
            if UPPERCASE_TODO.search(text):
                errors.append(f"Cena {index}, {field}: o token TODO em caixa alta é proibido por completo, mesmo como palavra portuguesa; reformule sem essa sequência.")
            elif BANNED.search(text) or PLACEHOLDER.search(text):
                errors.append(f"Cena {index}, {field}: placeholder proibido.")
        if index < len(scenes) and any(MID_VIDEO_CTA.search(text) for _, text in _text_fields(scene)):
            errors.append(f"Cena {index}: chamada promocional/interrupção em texto ou locução no meio do vídeo.")
    if aspect == "9:16" and isinstance(scenes, list) and len(scenes) == scene_count:
        spoken_count = sum(len(_spoken_words(str(scene.get("narration", "")))) for scene in scenes if isinstance(scene, dict))
        declared_seconds = sum(
            float(scene["duration_sec"]) for scene in scenes
            if isinstance(scene, dict) and isinstance(scene.get("duration_sec"), (int, float)) and not isinstance(scene.get("duration_sec"), bool)
        )
        if spoken_count > 100:
            errors.append(f"Roteiro vertical longo demais: {spoken_count} palavras faladas; limite local 100 para o alvo de 35–45 segundos.")
        if spoken_count < 75:
            errors.append(f"Roteiro vertical curto demais: {spoken_count} palavras faladas; alvo local 75–95 para sustentar 35–45 segundos.")
        if not 25 <= declared_seconds <= 50:
            errors.append(f"Duração declarada vertical fora do alvo curto: {declared_seconds:.1f}s; use 25–50s no total, preferencialmente 35–45s.")
    if research is not None:
        errors.extend(validate_script_evidence(script, research))
    return errors


def validate_research(research: dict[str, Any], channel: str, tools: ResearchTools,
                      topic: str) -> list[str]:
    errors = []
    if research.get("channel") != channel:
        errors.append("Canal divergente no dossiê.")
    if not research.get("theme_angle") or not research.get("suggested_title"):
        errors.append("Ângulo ou título de pesquisa vazio.")
    if not research.get("verified_facts"):
        errors.append("Nenhum fato verificado no dossiê.")
    minimum_searches = 1 if topic.strip() else 2
    if tools.search_count < minimum_searches:
        errors.append(f"Foram feitas {tools.search_count} buscas; são necessárias ao menos {minimum_searches}.")
    opened_domains = {
        _publisher_domain(page.get("resolved_url") or page.get("url", ""))
        for page in tools.pages_read
    }
    if len(opened_domains) < 2:
        errors.append(f"Foram abertas páginas de {len(opened_domains)} publicador(es); são necessárias duas fontes independentes.")
    sources = research.get("research_sources", [])
    source_urls = {item.get("url") for item in sources if isinstance(item, dict)}
    if len(source_urls) < 2:
        errors.append("O dossiê precisa citar ao menos duas fontes distintas.")
    source_domains = {_publisher_domain(url) for url in source_urls if isinstance(url, str) and url}
    if len(source_domains) < 2:
        errors.append("O dossiê precisa citar URLs de pelo menos dois publicadores independentes.")
    opened = {url for page in tools.pages_read for url in (page["url"], page["resolved_url"])}
    for url in source_urls:
        if url not in opened:
            errors.append(f"Fonte citada não foi aberta nesta execução: {url}")
    for i, fact in enumerate(research.get("verified_facts", []), start=1):
        urls = fact.get("source_urls", []) if isinstance(fact, dict) else []
        if not urls:
            errors.append(f"Fato {i} sem fonte associada.")
        for url in urls:
            if url not in opened:
                errors.append(f"Fato {i} cita URL que não foi aberta nesta execução: {url}")
    if re.search(r"\bhbm\b|high[-\s]?bandwidth memory|memória de alta largura de banda", topic, re.I):
        hbm_pattern = re.compile(r"\bhbm(?:[234](?:e)?)?\b|high[-\s]?bandwidth memory|memória de alta largura de banda", re.I)
        if not hbm_pattern.search(f"{research.get('theme_angle', '')} {research.get('suggested_title', '')}"):
            errors.append("Ângulo e título precisam permanecer explicitamente sobre HBM.")
        page_text_by_url = {}
        for page in tools.pages_content:
            for page_url in (page.get("url", ""), page.get("resolved_url", "")):
                page_text_by_url[page_url] = page.get("text", "")
        relevant_source_urls = set()
        for source in sources:
            if not isinstance(source, dict):
                continue
            source_url = source.get("url", "")
            evidence = " ".join((source.get("title", ""), source.get("summary", ""), page_text_by_url.get(source_url, "")))
            if hbm_pattern.search(evidence):
                relevant_source_urls.add(source_url)
            else:
                errors.append(f"Fonte fora do tema HBM ou sem evidência HBM aberta: {source_url}")
        for i, fact in enumerate(research.get("verified_facts", []), start=1):
            if not isinstance(fact, dict) or not hbm_pattern.search(fact.get("claim", "")):
                errors.append(f"Fato {i} precisa mencionar HBM explicitamente para evitar desvio de tema.")
                continue
            for url in fact.get("source_urls", []):
                if url not in relevant_source_urls:
                    errors.append(f"Fato {i} está associado a uma fonte que não demonstra HBM: {url}")
    return errors


def normalize_research_dossier(research: dict[str, Any], tools: ResearchTools, topic: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Canonicalize HBM citations to opened pages and remove unsupported/off-topic facts."""
    if not re.search(r"\bhbm\b|high[-\s]?bandwidth memory|memória de alta largura de banda", topic, re.I):
        return research, {"applied": False, "reason": "topic_not_hbm"}

    hbm_pattern = re.compile(r"\bhbm(?:[234](?:e)?)?\b|high[-\s]?bandwidth memory|memória de alta largura de banda", re.I)
    pages_by_url: dict[str, dict[str, str]] = {}
    pages_by_domain: dict[str, dict[str, str]] = {}
    relevant_pages = []
    for page in tools.pages_content:
        text = page.get("text", "")
        if not hbm_pattern.search(text):
            continue
        relevant_pages.append(page)
        canonical = page.get("resolved_url") or page.get("url", "")
        domain = _publisher_domain(canonical)
        pages_by_domain.setdefault(domain, page)
        for page_url in (page.get("url", ""), page.get("resolved_url", "")):
            if page_url:
                pages_by_url[page_url] = page

    def page_for_url(url: str) -> dict[str, str] | None:
        return pages_by_url.get(url) or pages_by_domain.get(_publisher_domain(url))

    def canonical_url(page: dict[str, str]) -> str:
        return page.get("resolved_url") or page.get("url", "")

    def excerpt(text: str) -> str:
        match = hbm_pattern.search(text)
        start = max(0, match.start() - 160) if match else 0
        return " ".join(text[start:start + 720].split())

    input_facts = research.get("verified_facts", [])
    input_sources = research.get("research_sources", [])
    source_records: list[dict[str, str]] = []
    source_domains: set[str] = set()
    rewrites: dict[str, str] = {}

    def add_source(page: dict[str, str], original_url: str = "") -> None:
        url = canonical_url(page)
        domain = _publisher_domain(url)
        if not url or domain in source_domains:
            if original_url and url:
                rewrites[original_url] = url
            return
        labels = {"micron.com": "Micron", "amd.com": "AMD", "nvidia.com": "NVIDIA"}
        source_records.append({
            "title": page.get("title") or domain,
            "url": url,
            "publisher": labels.get(domain, domain),
            "published_at": "",
            "summary": excerpt(page.get("text", "")),
        })
        source_domains.add(domain)
        for page_url in (page.get("url", ""), page.get("resolved_url", "")):
            if page_url:
                rewrites[page_url] = url
        if original_url:
            rewrites[original_url] = url

    for source in input_sources:
        if not isinstance(source, dict):
            continue
        original_url = str(source.get("url", ""))
        page = page_for_url(original_url)
        if page is not None:
            add_source(page, original_url)
    for page in relevant_pages:
        add_source(page)

    retained_facts: list[dict[str, Any]] = []
    for page in relevant_pages:
        text = page.get("text", "")
        domain = _publisher_domain(canonical_url(page))
        source_url = canonical_url(page)
        if domain == "micron.com":
            if (re.search(r"3D[-\s]stacked", text, re.I)
                    and re.search(r"\bTSVs\b|through-silicon vias", text, re.I)
                    and re.search(r"microbumps", text, re.I)):
                retained_facts.append({
                    "claim": "A Micron descreve HBM como uma arquitetura DRAM empilhada em 3D, com dies interligados por TSVs e microbumps.",
                    "context": "A página chama TSVs de through-silicon vias; descreve arquitetura HBM geral e não atribui a geração HBM4 ao AMD Instinct MI300X.",
                    "source_urls": [source_url],
                })
            if re.search(r"silicon interposer", text, re.I) and re.search(r"system[- ]in[- ]package", text, re.I):
                retained_facts.append({
                    "claim": "A Micron descreve a integração de memória HBM com interposer de silício em um encapsulamento system-in-package.",
                    "context": "A página trata do conceito de integração HBM; não é uma especificação exclusiva de um acelerador específico.",
                    "source_urls": [source_url],
                })
        elif domain == "amd.com" and re.search(r"MI300X", text, re.I):
            memory_size = re.search(r"Dedicated Memory Size\s+([\d,.]+)\s*GB", text, re.I)
            memory_type = re.search(r"Dedicated Memory Type\s+(HBM[234](?:E)?)", text, re.I)
            bandwidth = re.search(r"Peak Memory Bandwidth\s+([\d,.]+)\s*TB/s", text, re.I)
            if memory_size and memory_type and bandwidth:
                size_value = memory_size.group(1).replace(",", ".")
                bandwidth_value = bandwidth.group(1).replace(",", ".")
                generation = memory_type.group(1).upper()
                retained_facts.append({
                    "claim": f"A ficha da AMD identifica o Instinct MI300X com {generation}, {size_value} GB de memória dedicada e pico de largura de banda de {bandwidth_value} TB/s.",
                    "context": "Valores da ficha de produto da AMD para o MI300X; a largura de banda é um pico publicado pelo fabricante, não um benchmark universal de aplicação.",
                    "source_urls": [source_url],
                })

    research["theme_angle"] = "Arquitetura da memória HBM e seu uso em aceleradores de IA"
    research["suggested_title"] = "Como a memória HBM aproxima dados dos aceleradores de IA"
    research["gaps"] = [
        "A AMD identifica o MI300X com HBM3; não associar a esse produto gerações HBM descritas para outros fabricantes.",
        "A página da AMD informa largura de banda de pico do MI300X, mas não converte esse valor em desempenho de aplicações específicas.",
    ]
    research["verified_facts"] = retained_facts
    research["research_sources"] = source_records
    details = {
        "applied": True,
        "scope": "HBM",
        "normalization_strategy": "source_locked_extraction_from_opened_primary_pages",
        "input_fact_count": len(input_facts) if isinstance(input_facts, list) else 0,
        "retained_fact_count": len(retained_facts),
        "model_facts_discarded_and_rebuilt_from_opened_sources": len(input_facts) if isinstance(input_facts, list) else 0,
        "input_source_count": len(input_sources) if isinstance(input_sources, list) else 0,
        "retained_source_count": len(source_records),
        "citation_rewrites": rewrites,
        "retained_source_urls": [source["url"] for source in source_records],
    }
    return research, details


def normalize_research_sources(research: dict[str, Any], tools: ResearchTools) -> dict[str, Any]:
    """Keep only unique HTTP(S) citations backed by pages actually opened in this run."""
    pages_by_url: dict[str, dict[str, str]] = {}
    for page in tools.pages_content:
        for page_url in (page.get("url", ""), page.get("resolved_url", "")):
            if page_url:
                pages_by_url[page_url] = page
    search_by_url = {item.get("url", ""): item for item in tools.search_results if item.get("url")}
    url_rewrites: dict[str, str] = {}
    source_records: list[dict[str, str]] = []
    seen: set[str] = set()
    for source in research.get("research_sources", []):
        if not isinstance(source, dict):
            continue
        requested_url = str(source.get("url", "")).strip()
        page = pages_by_url.get(requested_url)
        if page is None:
            continue
        resolved = page.get("resolved_url") or page.get("url", "")
        try:
            canonical = _public_http_url(resolved)
        except ValueError:
            continue
        url_rewrites[requested_url] = canonical
        for candidate in (page.get("url", ""), page.get("resolved_url", "")):
            if candidate:
                url_rewrites[candidate] = canonical
        if canonical in seen:
            continue
        title = " ".join((page.get("title") or "").split())
        if not title:
            title = str(search_by_url.get(requested_url, {}).get("title", "")).strip()
        if not title:
            continue
        matched_search = search_by_url.get(requested_url, {})
        page_text = " ".join(page.get("text", "").split())
        source_records.append({
            "title": title,
            "url": canonical,
            "publisher": _publisher_domain(canonical),
            "published_at": str(matched_search.get("published_at", "")),
            "summary": page_text[:180],
        })
        seen.add(canonical)
    for fact in research.get("verified_facts", []):
        if not isinstance(fact, dict):
            continue
        mapped = []
        for url in fact.get("source_urls", []):
            rewritten = url_rewrites.get(str(url))
            if rewritten and rewritten not in mapped:
                mapped.append(rewritten)
        fact["source_urls"] = mapped
    research["research_sources"] = source_records
    return research


class UnusableModelResponse(RuntimeError):
    def __init__(self, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.retryable = retryable


def _safe_error_text(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}"
    text = re.sub(r"https?://[^\s\"'<>]+", "[URL REDACTED]", text)
    for env_name in ("OPENAI_API_KEY", "OPENAI_API_BASE", "OPENAI_BASE_URL"):
        secret = os.getenv(env_name, "")
        if secret:
            text = text.replace(secret, "[REDACTED]")
    return text[:1200]


def _log_execution(event: str, details: str = "") -> None:
    safe_details = details
    for env_name in ("OPENAI_API_KEY", "OPENAI_API_BASE", "OPENAI_BASE_URL"):
        secret = os.getenv(env_name, "")
        if secret:
            safe_details = safe_details.replace(secret, "[REDACTED]")
    safe_details = " ".join(safe_details.split())[:1200]
    line = f"{datetime.now(timezone.utc).isoformat()} | {ACTIVE_STAGE} | {event} | {safe_details}\n"
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as log_file:
            log_file.write(line)
    except OSError as exc:
        print(f"Não foi possível gravar logs/execucao.log: {_safe_error_text(exc)}", file=sys.stderr)


def _record_model_event(event: str, **fields: Any) -> None:
    record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "stage": ACTIVE_STAGE,
        "event": event,
        **fields,
    }
    line = json.dumps(record, ensure_ascii=False, default=str)
    for env_name in ("OPENAI_API_KEY", "OPENAI_API_BASE", "OPENAI_BASE_URL"):
        secret = os.getenv(env_name, "")
        if secret:
            line = line.replace(secret, "[REDACTED]")
    print(f"[LLM] {line}", file=sys.stderr)
    _log_execution(
        f"model_{event}",
        f"model={fields.get('model', '')}; attempt={fields.get('attempt', '')}; reason={fields.get('reason', '')}",
    )
    if ACTIVE_RUN_DIR is not None:
        try:
            with (ACTIVE_RUN_DIR / "model_retry_log.jsonl").open("a", encoding="utf-8") as log_file:
                log_file.write(line + "\n")
        except OSError as exc:
            print(f"[LLM] Não foi possível gravar model_retry_log.jsonl: {_safe_error_text(exc)}", file=sys.stderr)


def _is_transient_model_error(exc: BaseException) -> bool:
    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int):
        if status_code == 429:
            return False
        return status_code in (408, 409) or 500 <= status_code <= 599
    name = type(exc).__name__.casefold()
    message = str(exc).casefold()
    permanent_markers = (
        "insufficient credit", "single-call budget", "you have no credits", "no credits remaining",
        "ratelimit", "rate limit", "429 too many requests", "unsupported model", "invalid api key",
    )
    if any(marker in message or marker in name for marker in permanent_markers):
        return False
    transient_markers = (
        "timeout", "connection", "ratelimit", "rate limit", "internalserver",
        "serviceunavailable", "temporarily unavailable", "temporary failure",
    )
    return any(marker in name or marker in message for marker in transient_markers)


def _response_message(response: Any, model: str):
    choices = getattr(response, "choices", None)
    if not choices:
        if hasattr(response, "model_dump"):
            details = response.model_dump(exclude_none=True)
        elif isinstance(response, dict):
            details = response
        else:
            details = repr(response)
        details_text = json.dumps(details, ensure_ascii=False, default=str)[:1600]
        for env_name in ("OPENAI_API_KEY", "OPENAI_API_BASE", "OPENAI_BASE_URL"):
            secret = os.getenv(env_name, "")
            if secret:
                details_text = details_text.replace(secret, "[REDACTED]")
        detail_code = ""
        if isinstance(details, dict):
            error_value = details.get("error", "")
            detail_code = " ".join((str(details.get("code", "")), str(error_value)))
        is_budget_error = any(token in detail_code.casefold() for token in (
            "single_call_budget", "single-call budget", "exceeds single-call",
        ))
        raise UnusableModelResponse(
            f"Modelo {model} retornou resposta sem choices: {details_text}",
            retryable=not is_budget_error,
        )
    message = getattr(choices[0], "message", None)
    if message is None:
        raise UnusableModelResponse(
            f"Modelo {model} retornou uma choice sem message.", retryable=True,
        )
    if not getattr(message, "content", None) and not getattr(message, "tool_calls", None):
        refusal = getattr(message, "refusal", None)
        raise UnusableModelResponse(
            f"Modelo {model} retornou choice sem conteúdo utilizável (refusal={refusal!r}).",
            retryable=not bool(refusal),
        )
    return message


def _create_with_choice_retry(client, model: str, payload: dict[str, Any]):
    retry_payload = dict(payload)
    for attempt in range(MAX_MODEL_RETRIES + 1):
        try:
            response = client.chat.completions.create(**retry_payload)
            return _response_message(response, model)
        except UnusableModelResponse as exc:
            last_error: BaseException = exc
            reason = _safe_error_text(exc)
            retryable = exc.retryable
        except Exception as exc:
            last_error = exc
            reason = _safe_error_text(exc)
            retryable = _is_transient_model_error(exc)

        if not retryable or attempt >= MAX_MODEL_RETRIES:
            _record_model_event(
                "failed", model=model, attempt=attempt + 1, retries_exhausted=attempt >= MAX_MODEL_RETRIES,
                retryable=retryable, reason=reason,
            )
            if isinstance(last_error, UnusableModelResponse):
                raise last_error
            raise RuntimeError(
                f"Chamada ao modelo {model} falhou após {attempt + 1} tentativa(s): {reason}"
            ) from last_error

        token_cap = retry_payload.get("max_tokens")
        if isinstance(last_error, UnusableModelResponse) and isinstance(token_cap, int) and not isinstance(token_cap, bool):
            retry_payload["max_tokens"] = max(256, token_cap // 2)
        delay = min(RETRY_BASE_SECONDS * (attempt + 1), 3.0)
        _record_model_event(
            "retry", model=model, attempt=attempt + 1, max_retries=MAX_MODEL_RETRIES,
            wait_seconds=delay, reason=reason,
            next_max_tokens=retry_payload.get("max_tokens"),
        )
        time.sleep(delay)

    raise AssertionError("unreachable")


def _make_client():
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("Instale as dependências: python3 -m pip install -r agents/requirements.txt") from exc
    provider = os.getenv("OPENAI_PROVIDER", "ollama").strip().casefold()
    if provider in {"ollama", "local"}:
        base_url = (os.getenv("OPENAI_BASE_URL") or DEFAULT_OLLAMA_BASE_URL).strip()
        if urllib.parse.urlsplit(base_url).hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise RuntimeError("O provedor Ollama deve usar um endpoint local em localhost.")
        api_key = "ollama"
    else:
        base_url = (os.getenv("OPENAI_BASE_URL") or os.getenv("OPENAI_API_BASE") or "").strip()
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key or not base_url:
            raise RuntimeError("Para um provedor remoto configure OPENAI_BASE_URL e OPENAI_API_KEY; o padrão local é Ollama.")
    return OpenAI(api_key=api_key, base_url=base_url, timeout=180, max_retries=0)


def _routed_tool_chat(
    router: ModelRouter, role: str, fallback_client: Any, fallback_model: str,
    system: str, user: str, schema_name: str, schema: dict[str, Any], tools: ResearchTools,
    max_tokens: int = 3600,
) -> tuple[dict[str, Any], int]:
    result, route = router.call_with_fallback(
        role=role,
        default_client=fallback_client,
        default_model=fallback_model,
        invoke=lambda c, r: _tool_chat(c, r.model, system, user, schema_name, schema, tools, max_tokens=max_tokens),
    )
    _record_model_event("route_used", role=role, model=route.model, tier=route.tier, provider=route.provider)
    return result


def _routed_plain_chat(
    router: ModelRouter, role: str, fallback_client: Any, fallback_model: str,
    system: str, user: str, schema_name: str, schema: dict[str, Any],
    max_tokens: int = 3000,
) -> dict[str, Any]:
    result, route = router.call_with_fallback(
        role=role,
        default_client=fallback_client,
        default_model=fallback_model,
        invoke=lambda c, r: _plain_chat(c, r.model, system, user, schema_name, schema, max_tokens=max_tokens),
    )
    _record_model_event("route_used", role=role, model=route.model, tier=route.tier, provider=route.provider)
    return result


def run(args: argparse.Namespace) -> int:
    global ACTIVE_RUN_DIR, ACTIVE_STAGE, ACTIVE_RESEARCH_TOOLS
    ACTIVE_RUN_DIR = None
    ACTIVE_STAGE = "startup"
    ACTIVE_RESEARCH_TOOLS = None
    _log_execution("run_started", f"channel={args.channel}; aspect_ratio={args.aspect_ratio}; topic={args.topic}")
    for filename in ("canais_dossie.md", "01_pesquisador.md", "02_roteirista.md", "03_supervisor.md"):
        _load_text(filename)
    if args.dry_run:
        reference_path = args.reference_script
        try:
            reference = json.loads(reference_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Não foi possível carregar o roteiro de referência do dry-run: {reference_path}") from exc
        reference_scenes = reference.get("scenes", []) if isinstance(reference, dict) else []
        if not isinstance(reference_scenes, list) or not reference_scenes:
            raise RuntimeError("O roteiro de referência do dry-run não contém cenas válidas.")
        if getattr(args, "adapt_shorts", False) and reference.get("aspect_ratio") == "16:9":
            router_dry = ModelRouter(
                routing_mode=None if args.routing_mode == "auto" else args.routing_mode,
                planner_model=args.planner_model,
                executor_model=args.executor_model,
            )
            reference = adapt_script_to_shorts(
                reference, scene_count=args.scene_count, router=router_dry,
                chat_fn=_plain_chat, script_schema=SCRIPT_SCHEMA,
            )
            args.aspect_ratio = "9:16"
            reference_scenes = reference.get("scenes", [])
        reference_errors = validate_script(
            reference, args.channel, args.aspect_ratio,
            len(reference_scenes),
        )
        if reference_errors:
            raise RuntimeError("Roteiro de referência inválido: " + "; ".join(reference_errors))
        reference = enrich_script_components(reference)
        ACTIVE_STAGE = "media_dry_run"
        dry_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _report_progress("generating_audio", 60, "Gerando áudio, legendas e cenas visuais do dry-run.")
        media_result = render_media(
            reference,
            audio_dir=ROOT / "output" / "audio",
            video_dir=ROOT / "output" / "videos" / "pilotos",
            base_name=f"dryrun_{_slug(reference['channel'])}_{dry_stamp}",
            voice=args.voice,
            voice_mode=args.modo_voz,
            audio_path=args.audio_path if args.modo_voz == "gravado" else None,
            whisper_model=args.whisper_model,
            renderer=args.renderer,
            progress_callback=_report_progress,
        )
        print("DRY RUN DE MÍDIA concluído; nenhuma busca ou chamada ao modelo de texto foi feita.")
        print(f"Referência: {reference_path}")
        print(f"MP3: {media_result['audio_path']}")
        print(f"SRT: {media_result['srt_path']}")
        print(f"MP4: {media_result['video_path']} ({media_result['resolution']}, {media_result['duration_sec']:.2f}s)")
        _log_execution("dry_run_media_passed", json.dumps(media_result, ensure_ascii=False))
        return 0

    router = ModelRouter(
        routing_mode=None if args.routing_mode == "auto" else args.routing_mode,
        planner_model=args.planner_model,
        executor_model=args.executor_model,
        event_recorder=_record_model_event,
    )
    client = _make_client() if router.routing_mode == "local" else None
    model = args.model
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    topic_slug = _slug(args.topic or "pauta-atual")
    out_dir = args.output_dir / f"{_slug(args.channel)}_{topic_slug}_{timestamp}"
    out_dir.mkdir(parents=True, exist_ok=False)
    ACTIVE_RUN_DIR = out_dir
    ACTIVE_STAGE = "research"
    _report_progress("researching", 5, "Pesquisando fontes e montando o dossiê factual.")
    _log_execution("run_directory_created", str(out_dir))
    (out_dir / "model_retry_log.jsonl").write_text("", encoding="utf-8")
    print(f"Execução: {out_dir}")
    tools = ResearchTools(args.source_url)
    ACTIVE_RESEARCH_TOOLS = tools
    initial_search = tools.search(args.topic or f"{args.channel} hardware semicondutores inteligência artificial pautas recentes")
    if initial_search.get("error"):
        _log_execution("research_search_warning", str(initial_search.get("error", "")))
    dossier = _load_text("canais_dossie.md")

    researcher_system = (
        _load_text("01_pesquisador.md") + "\n\nDOSSIÊ EDITORIAL:\n" + dossier +
        "\n\nPOLÍTICA DE FERRAMENTAS: A pauta fornecida pelo usuário é fixa: não a substitua por uma notícia diferente só porque apareceu em RSS. Faça busca obrigatória; para tema fornecido basta ao menos uma busca, e para pauta livre faça ao menos duas buscas distintas. Abra fontes primárias e duas páginas independentes; o runner abrirá URLs seed/resultados automaticamente quando necessário. Snippets e resultados RSS são pistas, nunca prova. Para tema HBM, cada fato verificado deve mencionar HBM e tratar diretamente da memória HBM; não inclua dados genéricos de núcleos, FLOPS ou notícias de chips sem ligação explícita com HBM. Use somente URLs exatas fornecidas pelo runner, nunca construa ou encurte URL. Não invente títulos, publicadores ou datas. Se as páginas não sustentarem fatos suficientes, registre a lacuna e não invente. Retorne somente o JSON do schema. LIMITE DE SAÍDA: para garantir JSON completo, use no máximo 3 fatos e 2 lacunas; mantenha cada claim/contexto curto e cada resumo de fonte com até 180 caracteres. Não repita trechos longos das páginas nem acrescente prosa fora do schema."
    )
    researcher_input = {
        "channel": args.channel,
        "topic": args.topic or "",
        "aspect_ratio": args.aspect_ratio,
        "scene_count": args.scene_count,
        "current_date_utc": datetime.now(timezone.utc).date().isoformat(),
        "search_guidance": "Priorizar fontes primárias e fontes independentes recentes; registrar datas e contextos.",
        "seed_source_urls": tools.seed_urls,
        "initial_search_results": initial_search.get("results", []),
    }
    print("[1/3] Pesquisador: pesquisando fontes e montando dossiê...")
    research, research_tool_rounds = _routed_tool_chat(
        router, "research", client, model,
        researcher_system, json.dumps(researcher_input, ensure_ascii=False),
        "research_dossier", RESEARCH_SCHEMA, tools, max_tokens=2200,
    )
    research, normalization = normalize_research_dossier(research, tools, args.topic)
    research = normalize_research_sources(research, tools)
    _write_json(out_dir / "research_normalization.json", normalization)
    _write_json(out_dir / "research.json", research)
    research_errors = validate_research(research, args.channel, tools, topic=args.topic)
    if research_errors:
        diagnostics = tools.diagnostic_summary()
        _write_json(out_dir / "research_diagnostics.json", diagnostics)
        _write_json(out_dir / "pipeline_error.json", {"stage": "research", "errors": research_errors,
                                                        "searches": tools.search_count, "pages_read": tools.pages_read,
                                                        "research_diagnostics": diagnostics})
        print("Pesquisa interrompida: o dossiê não passou pelas validações locais.", file=sys.stderr)
        for error in research_errors:
            print(f"- {error}", file=sys.stderr)
        return 2

    if args.research_only:
        sources = _verified_source_pairs(research)
        claims = [str(fact.get("claim", "")).strip() for fact in research.get("verified_facts", [])
                  if isinstance(fact, dict) and str(fact.get("claim", "")).strip()]
        summary_text = _short_summary(" ".join(claims), 360)
        description_path = out_dir / f"{out_dir.name}_descricao.txt"
        write_description(description_path, research["suggested_title"], summary_text, sources)
        print("TESTE ISOLADO DE PESQUISA concluído; roteiro, áudio e vídeo não foram gerados.")
        print(f"Pesquisa: {out_dir / 'research.json'}")
        print(f"Descrição: {description_path}")
        print("Fontes reais capturadas:")
        for source in sources:
            print(f"- {source['titulo']} — {source['url']}")
        print("Conteúdo completo do arquivo de descrição:")
        print(description_path.read_text(encoding="utf-8"))
        _log_execution("research_only_passed", f"output_dir={out_dir}; sources={len(sources)}; description={description_path}")
        return 0

    ACTIVE_STAGE = "writer"
    _report_progress("writing_script", 28, "Pesquisa validada; escrevendo o roteiro.")
    writer_system = (_load_text("02_roteirista.md") + "\n\nDOSSIÊ EDITORIAL:\n" + dossier +
                    "\n\nFONTES: inclua fontes como pares {titulo,url} copiados literalmente de research.research_sources. Não invente nem reescreva título ou URL; a validação local exige correspondência exata.")
    writer_input = {
        "research": research,
        "format": {
            "aspect_ratio": args.aspect_ratio,
            "scene_count": args.scene_count,
            "target_duration_sec": {"min": 35, "max": 45} if args.aspect_ratio == "9:16" else None,
            "target_narration_words": {"min": 75, "max": 95, "hard_max": 100} if args.aspect_ratio == "9:16" else None,
            "target_words_per_scene": {"min": 25, "max": 33} if args.aspect_ratio == "9:16" else None,
        },
        "schema_reminder": "Retorne somente JSON do schema, incluindo fontes como pares titulo/url copiados exatamente de research.research_sources.",
    }
    print("[2/3] Roteirista: convertendo o dossiê em roteiro JSON...")
    draft = _routed_plain_chat(
        router, "writer", client, model,
        writer_system, json.dumps(writer_input, ensure_ascii=False),
        "video_script", SCRIPT_SCHEMA, max_tokens=1300,
    )
    source_lock = {"draft": lock_script_sources(draft, research)}
    hbm_phrase_counts = {"draft_hbm_term_corrections": normalize_verified_hbm_phrases(draft)}
    _write_json(out_dir / "hbm_text_normalization.json", hbm_phrase_counts)
    alignment_counts = {"draft_highlights_aligned_to_spoken_text": align_highlights_to_narration(draft)}
    _write_json(out_dir / "highlight_alignment.json", alignment_counts)
    draft_errors = validate_script(draft, args.channel, args.aspect_ratio, args.scene_count, research=research)
    _write_json(out_dir / "draft_script.json", draft)
    if draft_errors:
        print("Rascunho falhou na validação local; fazendo a única revisão automática...")
        revision_system = writer_system + f"\n\nREVISÃO OBRIGATÓRIA: resolva cada erro apontado e confira todos os campos. Remova qualquer placeholder, inclusive [nome do apresentador], sem deixar colchetes ou chaves. Crie exatamente {args.scene_count} cenas. Em 9:16, mantenha 35–45 segundos declarados, 75–95 palavras faladas no total (hard max 100) e cerca de 25–33 palavras por cena. Use exclusivamente fatos do dossiê; associe MI300X a HBM3, não a HBM4. Não diga que a Micron desenvolveu ou inventou HBM: a fonte a descreve. TSV significa through-silicon vias, não Trench-Single Via Stacks. Cada destaque deve ser uma expressão curta copiada literalmente da fala da própria cena, inclusive números e unidades. Remova saudações, repetições, jargão não explicado e metáforas redundantes; não inclua pedidos promocionais. Retorne somente JSON."
        revision_input = {"research": research, "script_to_fix": draft,
                          "validation_errors": draft_errors,
                          "format": {"aspect_ratio": args.aspect_ratio, "scene_count": args.scene_count,
                                     "target_duration_sec": {"min": 35, "max": 45} if args.aspect_ratio == "9:16" else None,
                                     "target_narration_words": {"min": 75, "max": 95, "hard_max": 100} if args.aspect_ratio == "9:16" else None,
                                     "target_words_per_scene": {"min": 25, "max": 33} if args.aspect_ratio == "9:16" else None}}
        revised = _routed_plain_chat(
            router, "writer", client, model,
            revision_system, json.dumps(revision_input, ensure_ascii=False),
            "video_script", SCRIPT_SCHEMA, max_tokens=1300,
        )
        source_lock["writer_revision"] = lock_script_sources(revised, research)
        hbm_phrase_counts["writer_revision_hbm_term_corrections"] = normalize_verified_hbm_phrases(revised)
        _write_json(out_dir / "hbm_text_normalization.json", hbm_phrase_counts)
        alignment_counts["writer_revision_highlights_aligned_to_spoken_text"] = align_highlights_to_narration(revised)
        _write_json(out_dir / "highlight_alignment.json", alignment_counts)
        _write_json(out_dir / "revision_script.json", revised)
        revision_errors = validate_script(revised, args.channel, args.aspect_ratio, args.scene_count, research=research)
        if revision_errors and args.aspect_ratio == "9:16":
            print("Revisão acima do limite; executando uma única condensação local controlada...")
            compression_system = writer_system + f"\n\nAJUSTE FINAL OBRIGATÓRIO: devolva o MESMO schema e exatamente {args.scene_count} cenas. Corrija todos os erros da validação sem acrescentar fatos. Em 9:16, a narração deve ter 75–95 palavras no total, nunca acima de 100, e cerca de 25–33 palavras por cena. Se a versão recebida estiver curta, acrescente explicações breves sustentadas pelo dossiê; se estiver longa, retire repetições sem eliminar os fatos centrais. Conte as palavras antes de responder. Preserve a associação MI300X/HBM3 e só use 192 GB/5.3 TB/s como especificações da ficha AMD, chamando 5.3 TB/s de pico publicado. Não diga que a Micron inventou/desenvolveu HBM nem que componentes foram soldados sem suporte; explique TSV como through-silicon vias. Cada destaque deve ser copiado literalmente da fala da mesma cena. Prefira linguagem simples, sem jargão não explicado nem comparações que substituam a explicação técnica. Não altere canal, proporção, paleta ou schema. Retorne apenas JSON."
            compression_input = {"research": research, "script_to_compress": revised,
                                 "validation_errors": revision_errors,
                                 "format": {"aspect_ratio": args.aspect_ratio, "scene_count": args.scene_count,
                                            "target_duration_sec": {"min": 35, "max": 45},
                                            "target_narration_words": {"min": 75, "max": 95, "hard_max": 100},
                                            "target_words_per_scene": {"min": 25, "max": 33}}}
            compressed = _routed_plain_chat(
                router, "compress_script", client, model,
                compression_system, json.dumps(compression_input, ensure_ascii=False),
                "video_script", SCRIPT_SCHEMA, max_tokens=850,
            )
            source_lock["compression"] = lock_script_sources(compressed, research)
            hbm_phrase_counts["compression_hbm_term_corrections"] = normalize_verified_hbm_phrases(compressed)
            _write_json(out_dir / "hbm_text_normalization.json", hbm_phrase_counts)
            alignment_counts["compression_highlights_aligned_to_spoken_text"] = align_highlights_to_narration(compressed)
            _write_json(out_dir / "highlight_alignment.json", alignment_counts)
            _write_json(out_dir / "compression_script.json", compressed)
            compression_errors = validate_script(compressed, args.channel, args.aspect_ratio, args.scene_count, research=research)
            if compression_errors and args.aspect_ratio == "9:16":
                local_fallback = build_verified_hbm_fallback_script(research, args.scene_count)
                if local_fallback is not None:
                    source_lock["local_fallback"] = lock_script_sources(local_fallback, research)
                    normalize_verified_hbm_phrases(local_fallback)
                    align_highlights_to_narration(local_fallback)
                    fallback_errors = validate_script(local_fallback, args.channel, args.aspect_ratio, args.scene_count, research=research)
                    if not fallback_errors:
                        compressed = local_fallback
                        compression_errors = []
                        fallback_words = sum(len(_spoken_words(scene["narration"])) for scene in compressed["scenes"])
                        _write_json(out_dir / "local_condensation_fallback.json", compressed)
                        _write_json(out_dir / "local_condensation_meta.json", {
                            "used": True,
                            "reason": "A condensação do modelo não passou pelo limite local; roteiro refeito somente a partir de fatos verificados e URLs associadas.",
                            "spoken_words": fallback_words,
                            "source_urls": sorted({url for fact in research.get("verified_facts", [])
                                                    if isinstance(fact, dict) for url in fact.get("source_urls", [])}),
                            "validation_errors": [],
                        })
                        print("Condensação local factual aplicada; o roteiro ainda seguirá para auditoria do Supervisor.")
                        alignment_counts["verified_local_fallback_highlights_aligned"] = align_highlights_to_narration(compressed)
                        _write_json(out_dir / "highlight_alignment.json", alignment_counts)
            revision_errors = compression_errors
            if not compression_errors:
                revised = compressed
                _write_json(out_dir / "draft_script.json", revised)
        if revision_errors:
            _write_json(out_dir / "pipeline_error.json", {"stage": "writer_revision", "errors": revision_errors})
            print("Roteiro interrompido: a revisão ainda falhou nas validações locais.", file=sys.stderr)
            for error in revision_errors:
                print(f"- {error}", file=sys.stderr)
            return 2
        draft = revised
        _write_json(out_dir / "draft_script.json", draft)

    ACTIVE_STAGE = "supervisor"
    _report_progress("auditing", 54, "Roteiro pronto; Supervisor auditando conteúdo e fontes.")
    supervisor_system = _load_text("03_supervisor.md") + "\n\nDOSSIÊ EDITORIAL:\n" + dossier
    audit_research = build_supervisor_research_context(research)
    audit_input = {"research": audit_research, "script": draft, "constraints": {
        "channel": args.channel, "aspect_ratio": args.aspect_ratio, "scene_count": args.scene_count,
        "all_factual_claims_must_be_supported": True,
    }}
    print("[3/3] Supervisor: auditando fatos, JSON e regras editoriais...")
    audit = _routed_plain_chat(
        router, "supervisor", client, model,
        supervisor_system, json.dumps(audit_input, ensure_ascii=False),
        "supervisor_audit", AUDIT_SCHEMA, max_tokens=1800,
    )
    _write_json(out_dir / "audit.json", audit)
    candidate = audit["corrected_script"]
    source_lock["supervisor"] = lock_script_sources(candidate, research)
    local_errors = validate_script(candidate, args.channel, args.aspect_ratio, args.scene_count, research=research)

    if not audit["approved"] or local_errors:
        issues = list(audit.get("issues", [])) + local_errors
        if not issues:
            issues = ["O Supervisor reprovou sem apontar problemas específicos."]
        print("Supervisor pediu ajustes; fazendo uma única revisão automática...")
        revision_system = writer_system + f"\n\nREVISÃO OBRIGATÓRIA: corrija o roteiro somente quando houver problema objetivo, usando apenas fatos e URLs verificadas. Resolva os apontamentos que sejam compatíveis com as fontes; não converta preferências ou lacunas internas em afirmações. Remova qualquer placeholder e não deixe colchetes ou chaves. Crie exatamente {args.scene_count} cenas. Em 9:16, mantenha 35–45 segundos declarados, 75–95 palavras faladas no total (máximo 100) e 25–33 palavras por cena. Para MI300X, use apenas especificações contidas nos fatos verificados; qualquer pico publicado é especificação, não garantia de desempenho. Não atribua geração não confirmada ao produto. Não diga que a Micron desenvolveu/inventou HBM nem que componentes foram soldados sem apoio. TSV significa through-silicon vias. Cada destaque deve ser uma expressão curta copiada literalmente da fala da mesma cena. Remova repetições, jargão não explicado e metáforas longas; não inclua pedidos promocionais. Retorne apenas JSON."
        revision_input = {"research": audit_research, "script_to_fix": candidate,
                          "supervisor_issues": issues,
                          "format": {"aspect_ratio": args.aspect_ratio, "scene_count": args.scene_count,
                                     "target_duration_sec": {"min": 35, "max": 45} if args.aspect_ratio == "9:16" else None,
                                     "target_narration_words": {"min": 75, "max": 95, "hard_max": 100} if args.aspect_ratio == "9:16" else None,
                                     "target_words_per_scene": {"min": 25, "max": 33} if args.aspect_ratio == "9:16" else None}}
        revised = _routed_plain_chat(
            router, "writer", client, model,
            revision_system, json.dumps(revision_input, ensure_ascii=False),
            "video_script", SCRIPT_SCHEMA, max_tokens=1300,
        )
        source_lock["supervisor_revision"] = lock_script_sources(revised, research)
        hbm_phrase_counts["supervisor_revision_hbm_term_corrections"] = normalize_verified_hbm_phrases(revised)
        _write_json(out_dir / "hbm_text_normalization.json", hbm_phrase_counts)
        alignment_counts["supervisor_revision_highlights_aligned_to_spoken_text"] = align_highlights_to_narration(revised)
        _write_json(out_dir / "highlight_alignment.json", alignment_counts)
        _write_json(out_dir / "revision_script.json", revised)
        revision_errors = validate_script(revised, args.channel, args.aspect_ratio, args.scene_count, research=research)
        retry_input = {"research": audit_research, "script": revised,
                       "constraints": audit_input["constraints"]}
        retry_audit = _routed_plain_chat(
            router, "supervisor", client, model,
            supervisor_system, json.dumps(retry_input, ensure_ascii=False),
            "supervisor_audit", AUDIT_SCHEMA, max_tokens=1800,
        )
        _write_json(out_dir / "audit_retry.json", retry_audit)
        candidate = retry_audit["corrected_script"]
        source_lock["supervisor_retry"] = lock_script_sources(candidate, research)
        final_errors = validate_script(candidate, args.channel, args.aspect_ratio, args.scene_count, research=research)
        if revision_errors or final_errors or not retry_audit["approved"]:
            all_issues = list(retry_audit.get("issues", [])) + revision_errors + final_errors
            _write_json(out_dir / "pipeline_error.json", {"stage": "supervisor_retry", "errors": all_issues})
            print("Roteiro não aprovado; nenhum approved_script.json foi criado.", file=sys.stderr)
            for error in all_issues:
                print(f"- {error}", file=sys.stderr)
            return 2

    candidate = review_scene_timestamps(candidate)
    candidate = enrich_script_components(
        candidate, research=research, router=router, chat_fn=_plain_chat,
    )
    source_lock["approved"] = lock_script_sources(candidate, research)
    _write_json(out_dir / "sources_lock.json", source_lock)
    _write_json(out_dir / "approved_script.json", candidate)
    ACTIVE_STAGE = "media"
    _report_progress("generating_audio", 66, "Roteiro aprovado; iniciando áudio e renderização.")
    media_result = render_media(
        candidate,
        audio_dir=ROOT / "output" / "audio",
        video_dir=ROOT / "output" / "videos" / "pilotos",
        base_name=out_dir.name,
        voice=args.voice,
        voice_mode=args.modo_voz,
        audio_path=args.audio_path if args.modo_voz == "gravado" else None,
        whisper_model=args.whisper_model,
        renderer=args.renderer,
        progress_callback=_report_progress,
    )
    description_summary = " ".join(str(scene.get("narration", "")) for scene in candidate.get("scenes", []))
    video_path = Path(media_result["video_path"])
    description_path = video_path.with_name(video_path.stem + "_descricao.txt")
    description_path_text = write_description(
        description_path, candidate["project_title"], description_summary, candidate["fontes"]
    )
    media_result["description_path"] = description_path_text
    _write_json(out_dir / "media.json", media_result)
    _log_execution("media_rendered", json.dumps(media_result, ensure_ascii=False))
    retry_log = out_dir / "model_retry_log.jsonl"
    retry_count = sum(
        1 for line in retry_log.read_text(encoding="utf-8").splitlines()
        if line.strip() and json.loads(line).get("event") == "retry"
    )
    summary = {
        "approved": True,
        "channel": args.channel,
        "aspect_ratio": args.aspect_ratio,
        "scene_count": len(candidate["scenes"]),
        "approx_declared_seconds": round(sum(scene["duration_sec"] for scene in candidate["scenes"]), 2),
        "model": model,
        "research_searches": tools.search_count,
        "source_pages_read": len(tools.pages_read),
        "research_diagnostics": tools.diagnostic_summary(),
        "research_tool_rounds": research_tool_rounds,
        "model_retry_count": retry_count,
        "media": media_result,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    _write_json(out_dir / "run_summary.json", summary)
    ACTIVE_STAGE = "complete"
    print("Aprovado. Artefatos salvos:")
    _log_execution("script_approved", f"output_dir={out_dir}; scenes={len(candidate['scenes'])}")
    for name in ("research.json", "draft_script.json", "revision_script.json", "compression_script.json", "hbm_text_normalization.json", "highlight_alignment.json", "audit.json", "audit_retry.json", "approved_script.json", "run_summary.json", "model_retry_log.jsonl"):
        path = out_dir / name
        if path.exists():
            print(f"- {path}")
    print("Mídia renderizada e validada:")
    print(f"- MP3: {media_result['audio_path']}")
    print(f"- SRT: {media_result['srt_path']}")
    print(f"- MP4: {media_result['video_path']} ({media_result['resolution']}, {media_result['duration_sec']:.2f}s)")
    print(f"- Descrição: {description_path_text}")
    return 0


def _print_edge_voices(locale: str) -> None:
    try:
        import asyncio
        import edge_tts
        voices = asyncio.run(edge_tts.list_voices())
    except Exception as exc:
        raise RuntimeError("Não foi possível obter a lista pública de vozes Edge TTS; verifique a conexão.") from exc
    matches = [voice for voice in voices if str(voice.get("Locale", "")).casefold() == locale.casefold()]
    if not matches:
        raise RuntimeError(f"Nenhuma voz Edge TTS encontrada para o locale {locale}.")
    print(f"Vozes Edge TTS disponíveis para {locale}:")
    for item in matches:
        print(f"{item.get('ShortName', '')} | {item.get('Gender', '')} | {item.get('FriendlyName', '')}")


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Encadear Pesquisador -> Roteirista -> Supervisor e gerar mídia.")
    parser.add_argument("--list-voices", action="store_true", help="listar vozes Edge TTS do locale selecionado e sair")
    parser.add_argument("--voice-locale", default="pt-BR", help="locale para --list-voices (padrão: pt-BR)")
    parser.add_argument("--channel", "--canal", dest="channel", required=False, choices=CHANNELS)
    parser.add_argument("--topic", "--tema", dest="topic", default="", help="tema; omita para descobrir pauta atual")
    parser.add_argument("--aspect-ratio", default=None, choices=ASPECTS)
    parser.add_argument("--formato", choices=("vertical", "horizontal"), default=None,
                        help="alias de aspecto: vertical=9:16, horizontal=16:9")
    parser.add_argument("--scene-count", type=int, default=None)
    provider = os.getenv("OPENAI_PROVIDER", "ollama").strip().casefold()
    default_model = (os.getenv("OLLAMA_MODEL") or DEFAULT_MODEL) if provider in {"ollama", "local"} else (os.getenv("OPENAI_MODEL") or DEFAULT_MODEL)
    parser.add_argument("--model", default=default_model,
                        help=f"modelo compatível; padrão local: {default_model}")
    parser.add_argument("--source-url", action="append", default=[],
                        help="URL pública inicial para a pesquisa; repetível. PDFs públicos também são aceitos.")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output" / "roteiros_aprovados")
    parser.add_argument("--progress-file", type=Path, default=None,
                        help=argparse.SUPPRESS)
    parser.add_argument("--voice", default=os.getenv("EDGE_TTS_VOICE", "pt-BR-FranciscaNeural"),
                        help="voz Edge TTS PT-BR (padrão: pt-BR-FranciscaNeural)")
    parser.add_argument("--modo-voz", "--voice-mode", dest="modo_voz",
                        choices=("edge", "gravado", "clonado"), default="edge",
                        help="edge sintetiza localmente via Edge; gravado usa arquivo local; clonado usa ElevenLabs em nuvem")
    parser.add_argument("--audio-path", type=Path, default=None,
                        help="arquivo de narração para --modo-voz gravado; requer faster-whisper")
    parser.add_argument("--create-elevenlabs-clone", type=Path, default=None,
                        help=argparse.SUPPRESS)
    parser.add_argument("--elevenlabs-clone-name", default=None,
                        help="nome para cadastro de uma voz própria no ElevenLabs")
    parser.add_argument("--confirm-own-voice", action="store_true",
                        help="confirma que a amostra enviada é sua voz ou foi autorizada pelo titular")
    parser.add_argument("--confirm-elevenlabs-upload", action="store_true",
                        help="confirma o envio externo da amostra de voz ao ElevenLabs")
    parser.add_argument("--whisper-model", choices=("tiny", "base", "small"), default="base",
                        help="modelo local de alinhamento no modo gravado (padrão: base)")
    parser.add_argument("--reference-script", type=Path,
                        default=ROOT / "output" / "roteiros_aprovados" / "financas_exp_nuvem_aprovado_20261124T234338Z" / "approved_script.json",
                        help="JSON aprovado usado pelo --dry-run, sem chamada ao modelo de texto")
    parser.add_argument("--research-only", action="store_true",
                        help="pesquisar online e gerar research.json + *_descricao.txt sem roteirizar ou gerar mídia")
    parser.add_argument("--renderer", choices=("auto", "hyperframes", "pillow"), default="auto",
                        help="motor visual: auto (HyperFrames com fallback Pillow), hyperframes ou pillow")
    parser.add_argument("--routing-mode", choices=("auto", "hybrid", "local"), default="auto",
                        help="estratégia LLM: hybrid (externo planeja, Qwen local executa/fallback) ou local")
    parser.add_argument("--planner-model", default=None,
                        help="modelo opcional para planejamento/roteiro (Tier Plan Big)")
    parser.add_argument("--executor-model", default=None,
                        help="modelo local opcional para templates, timestamps e Shorts (Tier Execute Small)")
    parser.add_argument("--adapt-shorts", action="store_true",
                        help="adaptar roteiro 16:9 de referência para corte vertical 9:16 antes de renderizar")
    parser.add_argument("--dry-run", action="store_true",
                        help="montar TTS, SRT e MP4 com --reference-script, sem busca nem chamada ao modelo de texto")
    return parser


def main() -> None:
    global PROGRESS_FILE, CURRENT_PROGRESS
    parser = make_parser()
    args = parser.parse_args()
    if args.create_elevenlabs_clone is not None:
        if args.list_voices or args.channel or args.dry_run or args.research_only:
            parser.error("--create-elevenlabs-clone é uma operação isolada; não combine com geração/pesquisa.")
        if not args.elevenlabs_clone_name:
            parser.error("--create-elevenlabs-clone exige --elevenlabs-clone-name.")
        if not args.confirm_own_voice or not args.confirm_elevenlabs_upload:
            parser.error(
                "O upload exige --confirm-own-voice e --confirm-elevenlabs-upload; nenhuma amostra foi enviada."
            )
        try:
            adapter = ElevenLabsAdapter.from_environment(require_voice_id=False)
            result = adapter.create_instant_voice_clone(
                args.create_elevenlabs_clone,
                args.elevenlabs_clone_name,
                confirm_own_voice=args.confirm_own_voice,
                confirm_cloud_upload=args.confirm_elevenlabs_upload,
            )
        except ElevenLabsAdapterError as exc:
            parser.error(str(exc))
        print("Clone instantâneo cadastrado no ElevenLabs.")
        print(f"ELEVENLABS_VOICE_ID={result['voice_id']}")
        print(f"requires_verification={str(result['requires_verification']).lower()}")
        print("Adicione o ID ao .env local; a chave não é exibida nem gravada pelo runner.")
        return
    if args.list_voices:
        try:
            _print_edge_voices(args.voice_locale)
        except RuntimeError as exc:
            parser.error(str(exc))
        return
    if not args.channel:
        parser.error("--channel/--canal é obrigatório, exceto ao usar --list-voices")
    formato_aspect = {"vertical": "9:16", "horizontal": "16:9"}
    if args.formato:
        mapped_aspect = formato_aspect[args.formato]
        if args.aspect_ratio and args.aspect_ratio != mapped_aspect:
            parser.error("--formato e --aspect-ratio especificam aspectos diferentes")
        args.aspect_ratio = mapped_aspect
    elif args.aspect_ratio is None:
        args.aspect_ratio = "9:16"
    if args.scene_count is None:
        args.scene_count = 3 if args.aspect_ratio == "9:16" else 6
    if args.scene_count < 1 or args.scene_count > 20:
        parser.error("--scene-count deve estar entre 1 e 20")
    args.output_dir = args.output_dir.expanduser().resolve()
    args.reference_script = args.reference_script.expanduser().resolve()
    if args.audio_path is not None:
        args.audio_path = args.audio_path.expanduser().resolve()
    if args.progress_file is not None:
        args.progress_file = args.progress_file.expanduser().resolve()
    PROGRESS_FILE = args.progress_file
    CURRENT_PROGRESS = 0
    if args.modo_voz == "edge" and args.audio_path is not None:
        parser.error("--audio-path só pode ser usado com --modo-voz gravado.")
    if args.modo_voz == "gravado" and args.audio_path is None:
        parser.error("--modo-voz gravado exige --audio-path com o áudio da narração aprovada.")
    if args.modo_voz == "clonado" and args.audio_path is not None:
        parser.error("--audio-path não pode ser combinado com --modo-voz clonado.")
    if args.modo_voz == "clonado":
        try:
            ElevenLabsAdapter.from_environment()
        except ElevenLabsAdapterError as exc:
            parser.error(str(exc))
    if args.audio_path is not None and (not args.audio_path.is_file() or args.audio_path.stat().st_size == 0):
        parser.error("--audio-path precisa apontar para um arquivo existente e não vazio.")
    if args.dry_run and args.research_only:
        parser.error("--dry-run e --research-only não podem ser usados juntos")
    try:
        exit_code = run(args)
        if exit_code == 0:
            _report_progress("completed", 100, "Pipeline concluído e validado.")
        else:
            failure_message = f"Pipeline falhou na etapa {ACTIVE_STAGE}."
            if ACTIVE_STAGE == "research" and isinstance(ACTIVE_RESEARCH_TOOLS, ResearchTools):
                diagnostics = ACTIVE_RESEARCH_TOOLS.diagnostic_summary()
                failure_message = (
                    f"Falha na pesquisa: {diagnostics['failure_summary']}; "
                    f"RSS={diagnostics['rss_results']} resultado(s), "
                    f"tentativas={diagnostics['fetch_attempts']}, páginas lidas={diagnostics['pages_read']}."
                )
            _report_progress("failed", CURRENT_PROGRESS, failure_message)
        _log_execution("run_finished", f"exit_code={exit_code}")
        raise SystemExit(exit_code)
    except KeyboardInterrupt:
        print("Interrompido pelo usuário.", file=sys.stderr)
        raise SystemExit(130)
    except SystemExit:
        raise
    except Exception as exc:
        error_text = _safe_error_text(exc)
        research_diagnostics = (
            ACTIVE_RESEARCH_TOOLS.diagnostic_summary()
            if isinstance(ACTIVE_RESEARCH_TOOLS, ResearchTools) else None
        )
        progress_message = f"Falha na etapa {ACTIVE_STAGE}."
        if ACTIVE_STAGE == "research" and research_diagnostics is not None:
            progress_message = (
                f"Falha na pesquisa: {research_diagnostics['failure_summary']}; "
                f"RSS={research_diagnostics['rss_results']} resultado(s), "
                f"tentativas={research_diagnostics['fetch_attempts']}, "
                f"páginas lidas={research_diagnostics['pages_read']}."
            )
        _report_progress("failed", CURRENT_PROGRESS, progress_message)
        _log_execution("fatal_error", error_text)
        if ACTIVE_RUN_DIR is not None and ACTIVE_RUN_DIR.is_dir():
            try:
                if research_diagnostics is not None:
                    _write_json(ACTIVE_RUN_DIR / "research_diagnostics.json", research_diagnostics)
                _write_json(ACTIVE_RUN_DIR / "pipeline_error.json", {
                    "stage": ACTIVE_STAGE,
                    "error_type": type(exc).__name__,
                    "error": error_text,
                    "research_diagnostics": research_diagnostics,
                })
            except OSError:
                pass
        print(f"Erro na etapa {ACTIVE_STAGE}: {error_text}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
