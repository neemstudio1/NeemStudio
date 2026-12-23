"""Texte lisible d'une page HTML : le contenu principal, sans code ni répétitions."""

import json
import re
from typing import Any

from bs4 import BeautifulSoup, Tag

# Retirés avant de lire le texte : code, styles, et ce qui n'est jamais le produit.
_NOISE = ("script", "style", "noscript", "template", "svg", "iframe", "head")
_SPACES = re.compile(r"[ \t\u00a0\u200b]+")


def clean_lines(text: str) -> str:
    """Espaces réduits, lignes vides et doublons retirés (menus et boutons répétés)."""
    seen: set[str] = set()
    lines = []
    for raw in text.splitlines():
        line = _SPACES.sub(" ", raw).strip()
        if line and line.lower() not in seen:
            seen.add(line.lower())
            lines.append(line)
    return "\n".join(lines)


def _soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def page_text(html: str) -> str:
    """Texte de <main>, ou de <body> s'il n'existe pas."""
    soup = _soup(html)
    for tag in soup.find_all(_NOISE):
        tag.decompose()
    root = soup.find("main") or soup.body or soup
    return clean_lines(root.get_text("\n"))


def html_to_text(html: str | None) -> str:
    if not html:
        return ""
    soup = _soup(html)
    for tag in soup.find_all(_NOISE):
        tag.decompose()
    return clean_lines(soup.get_text("\n"))


def page_title(html: str) -> str | None:
    soup = _soup(html)
    tag = soup.find("meta", property="og:title")
    if isinstance(tag, Tag) and tag.get("content"):
        return str(tag["content"]).strip()
    return soup.title.get_text(strip=True) if soup.title else None


def page_currency(html: str) -> str | None:
    """Devise annoncée par la page : balises meta des thèmes Shopify, ou données JSON-LD."""
    soup = _soup(html)
    for name in ("og:price:currency", "product:price:currency"):
        tag = soup.find("meta", property=name)
        if isinstance(tag, Tag) and tag.get("content"):
            return _iso(str(tag["content"]))
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            found = _find_key(json.loads(script.get_text()), "priceCurrency")
        except ValueError:
            continue
        if found:
            return _iso(found)
    return None


def _iso(value: str) -> str | None:
    value = value.strip().upper()
    return value if re.fullmatch(r"[A-Z]{3}", value) else None


def _find_key(data: Any, key: str) -> str | None:
    if isinstance(data, dict):
        if isinstance(data.get(key), str):
            return str(data[key])
        data = list(data.values())
    if isinstance(data, list):
        for item in data:
            if found := _find_key(item, key):
                return found
    return None
