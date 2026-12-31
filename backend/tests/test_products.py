"""Produits : lecture des liens (Shopify, Firecrawl), analyse, fiche, photos, étape Produit.

Sans réseau : Shopify et Firecrawl sont simulés avec respx, l'IA par StubLLM, les noms de site
résolus par fake_dns. Les tests @pytest.mark.live appellent les vrais sites (lancés à la main).
"""

import json
import os
import uuid
from collections.abc import AsyncIterator, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.main import create_app
from app.modules.ai_gateway.errors import ProviderFailed
from app.modules.ai_gateway.interfaces import LLMMessage, LLMProvider, LLMResult
from app.modules.catalog import service as catalog_service
from app.modules.catalog.rules import ModelKind
from app.modules.catalog.seed import load_catalog, seed_catalog
from app.modules.credits.models import CreditAccount
from app.modules.jobs import tasks
from app.modules.jobs.models import Job
from app.modules.jobs.runner import Tools, execute
from app.modules.media.storage import get_storage
from app.modules.media.tasks import get_thumbnail_queue
from app.modules.products import browser, fetch, handlers, readers
from app.modules.products import shopify_repository as shopify
from app.modules.products.analysis import AnalysisClaim, AnalysisPrice, ProductAnalysis, lists_of
from app.modules.products.fetch import ReadFailedError, ensure_public, normalize_url
from app.modules.products.models import Product
from app.modules.products.readers import FIRECRAWL_URL, read_page
from app.modules.products.rules import FailureReason, ItemStatus, to_minor
from tests.conftest import TokenFactory
from tests.test_media import FakeStorage, png

Sessions = async_sessionmaker[AsyncSession]
Json = dict[str, Any]
FIXTURES = Path(__file__).parent / "fixtures" / "products"
CATALOG = load_catalog()
UGC = next(str(s.id) for s in CATALOG.studios if s.name == "UGC Studio")
SHOP = "https://boutique.test/products/serum-eclat"
HONEX = "https://honex.test/products/anti-snore"
OTHER = "https://autre-site.test/produit/creme"
PUBLIC_IP = "93.184.216.34"


def fixture(name: str) -> Any:
    text = (FIXTURES / name).read_text(encoding="utf-8")
    return json.loads(text) if name.endswith(".json") else text


def firecrawl_answer(markdown: str, status: int = 200, **metadata: Any) -> Json:
    return {
        "success": True,
        "data": {
            "markdown": markdown,
            "images": ["https://cdn.autre-site.test/creme.png"],
            "metadata": {"title": "Crème", "statusCode": status, **metadata},
        },
    }


LONG_PAGE = "Crème hydratante au karité.\n" + "\n".join(
    f"Bénéfice numéro {i} : peau douce et nourrie." for i in range(20)
)


def analysis(**changes: Any) -> ProductAnalysis:
    values: Json = {
        "name": "Nom inventé par l'IA",
        "brand": "Marque IA",
        "price": AnalysisPrice(amount=10.0, currency="EUR", status="to_confirm"),
        "promise": ["Des nuits calmes"],
        "ingredients": [],
        "benefits": ["Embout confortable", "Embout confortable", "  "],
        "claims": [
            AnalysisClaim(
                text="Stops snoring from the very first night", status="verified", reason=None
            ),
            AnalysisClaim(text="Réglable à chaud", status="to_confirm", reason="Non prouvé"),
        ],
        "objections": ["Confort"],
        "reviews_summary": "Les clients dorment mieux.",
        "target_audience": "Couples",
        "category": "Sommeil",
    }
    return ProductAnalysis(**{**values, **changes})


class StubLLM(LLMProvider):
    name = "stub"

    def __init__(self) -> None:
        self.result = analysis()
        self.error: Exception | None = None
        self.calls: list[Sequence[LLMMessage]] = []

    async def complete(self, messages: Any, schema: Any = None, **_: Any) -> Any:
        self.calls.append(messages)
        if self.error:
            raise self.error
        return LLMResult(self.result, "stub-model", Decimal("0.002"))


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    async def resolve(host: str) -> list[str]:
        if host.endswith(".test"):
            return ["127.0.0.1"] if host.startswith("interne") else [PUBLIC_IP]
        raise ReadFailedError(FailureReason.INVALID_URL, "site introuvable")

    monkeypatch.setattr(fetch, "resolve", resolve)


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> StubLLM:
    stub = StubLLM()
    monkeypatch.setattr(handlers, "get_llm", lambda *_: stub)
    return stub


def settings_with(**values: Any) -> Settings:
    return get_settings().model_copy(update=values)


FIRECRAWL = settings_with(
    FIRECRAWL_API_KEY=SecretStr("fc-test"),
    FIRECRAWL_CREDIT_USD=Decimal("0.005"),
    AI_PROVIDER_MODE="fake",
)


def no_robots(router: respx.Router) -> None:
    """Pas de robots.txt : lecture permise."""
    router.get(url__regex=r"^https://[^/]+/robots\.txt$").mock(return_value=httpx.Response(404))


def mock_shopify(router: respx.Router, url: str, name: str) -> None:
    no_robots(router)
    router.get(f"{url}.json").mock(return_value=httpx.Response(200, json=fixture(f"{name}.json")))
    router.get(url).mock(return_value=httpx.Response(200, text=fixture(f"{name}.html")))


def not_shopify(router: respx.Router, url: str) -> None:
    no_robots(router)
    router.get(f"{url}.json").mock(return_value=httpx.Response(404, text="Not found"))


# ── Liens ───────────────────────────────────────────────────────────────────


def test_lien_nettoye() -> None:
    assert normalize_url(" https://Boutique.TEST/products/x/?variant=2#avis ") == (
        "https://boutique.test/products/x"
    )
    for bad in (
        "http://boutique.test/x",
        "ftp://a.test",
        "https://",
        "pas un lien",
        "https://u:p@a.test",
    ):
        with pytest.raises(ReadFailedError) as error:
            normalize_url(bad)
        assert error.value.reason is FailureReason.INVALID_URL


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1/x",
        "https://10.0.0.5/x",
        "https://192.168.1.10/x",
        "https://169.254.169.254/latest",
        "https://[::1]/x",
        "https://interne.test/x",  # nom qui mène à 127.0.0.1
    ],
)
async def test_adresses_internes_refusees(url: str) -> None:
    with pytest.raises(ReadFailedError) as error:
        await ensure_public(url)
    assert error.value.reason is FailureReason.INVALID_URL


@respx.mock
async def test_redirection_vers_une_adresse_interne_refusee() -> None:
    respx.get("https://boutique.test/piege").mock(
        return_value=httpx.Response(302, headers={"location": "https://10.0.0.1/admin"})
    )
    internal = respx.get("https://10.0.0.1/admin")
    async with fetch.new_client() as client:
        with pytest.raises(ReadFailedError):
            await fetch.fetch(client, "https://boutique.test/piege")
    assert not internal.called


# ── Shopify ─────────────────────────────────────────────────────────────────


def product_of(name: str) -> shopify.ShopifyProduct:
    return shopify.ShopifyProduct.model_validate(fixture(name)["product"])


def test_shopify_options_et_prix() -> None:
    many = product_of("shopify_variants.json")
    summary = shopify.summarize_options_for_llm(many)
    assert "Couleur : Noir, Blanc, Rouge, Bleu, Vert, Rose, Gris, Beige (+2)" in summary
    assert "60 variantes, prix de 30.00 à 40.00" in summary
    assert shopify.prices(many) == (Decimal("30.00"), None)
    simple = product_of("shopify_simple.json")
    assert shopify.summarize_options_for_llm(simple) == ""  # option fantôme « Title »
    assert shopify.prices(simple) == (Decimal("12500.00"), None)  # compare_at_price vide
    promo = shopify.ShopifyProduct.model_validate(
        {"title": "x", "variants": [{"price": "20", "compare_at_price": "25"}]}
    )
    assert shopify.prices(promo) == (Decimal(20), Decimal(25))
    assert shopify.clean_body_html(product_of("shopify_honex.json").body_html) == ""  # null
    assert shopify.clean_body_html(simple.body_html) == (
        "Sérum visage au\nbeurre de karité\net à la niacinamide.\nFlacon compte-gouttes 30 ml."
    )
    assert shopify.image_urls(simple) == [
        "https://cdn.shopify.test/serum-1.png",
        "https://cdn.shopify.test/serum-2.png",
    ]


def test_shopify_reponse_reelle_tolere_null_et_formats_varies() -> None:
    """null partout, compare_at_price "", tags en liste, option « Title », devise sur la variante,
    image seule, champs inconnus : rien ne casse."""
    real = product_of("shopify_reel.json")
    assert (real.vendor, real.product_type, real.body_html) == ("", "", "")
    assert real.tags == "minceur, best-seller"
    assert real.real_options == []
    assert shopify.summarize_options_for_llm(real) == ""
    assert shopify.prices(real) == (Decimal("29.90"), None)
    assert shopify.currency(real) == "EUR"
    assert shopify.image_urls(real) == ["https://cdn.shopify.test/gaine.jpg"]


def test_vraie_reponse_shopify_shindefender() -> None:
    """Réponse réelle de shindefender.com/fr/products/shinguardian-pro/.json (23/12/2026)."""
    real = product_of("shopify_shindefender.json")
    assert (real.title, real.vendor, real.product_type, real.tags) == (
        "ShinGuardian Elite",
        "ShinDefender",
        "",
        "",
    )
    assert shopify.prices(real) == (Decimal("39.95"), Decimal("53.00"))
    assert shopify.currency(real) == "USD"
    assert to_minor(Decimal("39.95"), "USD") == 3995
    assert shopify.summarize_options_for_llm(real).splitlines() == [
        "Couleur : Noir, *Limited Camo, *Rose Limité, Blanc, Bleu, Éd",
        "Taille : XS (3-6 ans), S (7-10 ans), M (11-13 ans), L (14 ans et plus), XL (Adulte), "
        "XXL (Adulte)",
        "36 variantes",
    ]
    images = shopify.image_urls(real)
    assert len(images) == 11 and images[0].endswith("elite-christmas-deal.webp?v=1796132285")
    text = shopify.clean_body_html(real.body_html)
    assert text.startswith("ShinGuardian Elite : Le summum du confort et de la protection")
    assert "Lavable et à séchage rapide pour un entretien facile." in text
    assert not any(tag in text for tag in ("<meta", "<img", "<!--", "font-weight"))


@respx.mock
async def test_devise_des_variantes_prioritaire() -> None:
    url = "https://gaine.test/products/gaine-sculptante"
    no_robots(respx.mock)
    respx.get(f"{url}.json").mock(
        return_value=httpx.Response(200, json=fixture("shopify_reel.json"))
    )
    respx.get(url).mock(return_value=httpx.Response(200, text=fixture("shopify_simple.html")))
    async with fetch.new_client() as client:
        page = await read_page(url, FIRECRAWL, client)
    # La page annonce XOF, la variante EUR : la variante gagne.
    assert (page.shopify["price"], page.shopify["currency"]) == ("29.90", "EUR")
    assert page.shopify["tags"] == "minceur, best-seller"
    assert page.raw_payload == fixture("shopify_reel.json")  # gardée telle quelle


@pytest.mark.parametrize(
    "body", ['{"collection": {}}', "<html>pas du json</html>", '{"product": 3}']
)
@respx.mock
async def test_reponse_qui_n_est_pas_un_produit_shopify(body: str) -> None:
    no_robots(respx.mock)
    respx.get(f"{OTHER}.json").mock(return_value=httpx.Response(200, text=body))
    async with fetch.new_client() as client:
        assert await shopify.fetch_product(client, OTHER) == shopify.Attempt()


def test_prix_dans_l_unite_de_la_devise() -> None:
    assert to_minor("39.95", "USD") == 3995
    assert to_minor("25000", "XOF") == 25000
    assert to_minor(12500.0, "XAF") == 12500
    assert to_minor("n'importe quoi", "EUR") is None


@respx.mock
async def test_shopify_sans_firecrawl() -> None:
    mock_shopify(respx.mock, SHOP, "shopify_simple")
    firecrawl = respx.post(FIRECRAWL_URL)
    async with fetch.new_client() as client:
        page = await read_page(SHOP, FIRECRAWL, client)
    assert not firecrawl.called
    assert page.method.value == "shopify"
    assert page.shopify["title"] == "Sérum Éclat Karité"
    assert (page.shopify["price"], page.shopify["currency"]) == ("12500.00", "XOF")
    # Description du JSON + texte de <main>, sans menu, script ni doublon.
    assert "beurre de karité" in page.text
    assert page.text.count("Teint plus lumineux") == 1
    assert "Hydrate sans effet gras" in page.text and "Ma peau est plus douce" in page.text
    assert (
        "dataLayer" not in page.text and "Panier" not in page.text and "Mentions" not in page.text
    )
    assert page.image_urls == [
        "https://cdn.shopify.test/serum-1.png",
        "https://cdn.shopify.test/serum-2.png",
    ]


@respx.mock
async def test_shopify_sans_description_honex() -> None:
    mock_shopify(respx.mock, HONEX, "shopify_honex")
    async with fetch.new_client() as client:
        page = await read_page(HONEX, FIRECRAWL, client)
    assert page.shopify["currency"] == "USD"  # trouvée dans les données JSON-LD
    assert page.shopify["description"] is None  # body_html: null
    for part in ("Comfortable mouthpiece", "Is it comfortable?", "My partner finally sleeps"):
        assert part in page.text  # bénéfices, FAQ et avis lus dans la page (sans <main>)


# ── Boutiques qui refusent les programmes ────────────────────────────────────

TOO_MANY = {
    "errors": [
        {
            "message": "You have sent too many requests. Try again soon.",
            "extensions": {"code": "TOO_MANY_REQUESTS"},
        }
    ]
}
SHIN = "https://shindefender.test/fr/products/shinguardian-pro"


@pytest.fixture
def browser_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Navigateur simulé : renvoie la vraie réponse ShinDefender (aucun Chromium lancé)."""
    calls: list[str] = []

    async def read(url: str, settings: Settings) -> browser.BrowserPage | None:
        calls.append(url)
        if url == SHIN:
            html = fixture("shopify_simple.html")
            return browser.BrowserPage(fixture("shopify_shindefender.json"), html, 1200)
        return None

    monkeypatch.setattr(browser, "read_shopify", read)
    return calls


@respx.mock
async def test_boutique_qui_refuse_lue_par_le_navigateur(browser_calls: list[str]) -> None:
    """429 « TOO_MANY_REQUESTS » (réponse réelle de ShinDefender) : un vrai navigateur lit le
    produit ; Firecrawl n'est pas appelé."""
    no_robots(respx.mock)
    respx.get(f"{SHIN}.json").mock(
        return_value=httpx.Response(429, json=TOO_MANY, headers={"retry-after": "60"})
    )
    page_route = respx.get(SHIN)
    firecrawl = respx.post(FIRECRAWL_URL)
    async with fetch.new_client() as client:
        page = await read_page(SHIN, FIRECRAWL, client)
    assert browser_calls == [SHIN]
    assert not firecrawl.called and not page_route.called  # le navigateur a déjà la page
    assert (page.method.value, page.title) == ("shopify", "ShinGuardian Elite")
    assert (page.shopify["price"], page.shopify["currency"]) == ("39.95", "USD")
    assert "Hydrate sans effet gras" in page.text  # texte de la page lue par le navigateur


@respx.mock
async def test_navigateur_en_echec_puis_firecrawl(browser_calls: list[str]) -> None:
    """403 (page « vérifiez que vous êtes humain ») et navigateur en échec : Firecrawl."""
    no_robots(respx.mock)
    respx.get(f"{OTHER}.json").mock(
        return_value=httpx.Response(403, text='<script id="human-signal"></script>')
    )
    firecrawl = respx.post(FIRECRAWL_URL).mock(
        return_value=httpx.Response(200, json=firecrawl_answer(LONG_PAGE))
    )
    async with fetch.new_client() as client:
        page = await read_page(OTHER, FIRECRAWL, client)
    assert browser_calls == [OTHER]
    assert firecrawl.call_count == 1 and page.method.value == "firecrawl"


@respx.mock
async def test_sans_recours_au_navigateur_si_desactive(browser_calls: list[str]) -> None:
    no_robots(respx.mock)
    respx.get(f"{SHIN}.json").mock(return_value=httpx.Response(429, json=TOO_MANY))
    respx.post(FIRECRAWL_URL).mock(
        return_value=httpx.Response(200, json=firecrawl_answer(LONG_PAGE))
    )
    settings = FIRECRAWL.model_copy(update={"BROWSER_FALLBACK": False})
    async with fetch.new_client() as client:
        page = await read_page(SHIN, settings, client)
    assert browser_calls == [] and page.method.value == "firecrawl"


@respx.mock
async def test_robots_txt_qui_interdit_est_respecte(browser_calls: list[str]) -> None:
    respx.get("https://boutique.test/robots.txt").mock(
        return_value=httpx.Response(200, text="User-agent: *\nDisallow: /products/\n")
    )
    shop_json = respx.get(f"{SHOP}.json")
    firecrawl = respx.post(FIRECRAWL_URL)
    async with fetch.new_client() as client:
        with pytest.raises(ReadFailedError) as error:
            await read_page(SHOP, FIRECRAWL, client)
    assert error.value.reason is FailureReason.BLOCKED
    assert not shop_json.called and not firecrawl.called and browser_calls == []


@respx.mock
async def test_robots_txt_qui_permet() -> None:
    respx.get("https://boutique.test/robots.txt").mock(
        return_value=httpx.Response(200, text="User-agent: *\nDisallow: /cart\nDisallow: /admin\n")
    )
    async with fetch.new_client() as client:
        assert await shopify.robots_allow(client, SHOP)


async def test_le_navigateur_ne_joint_que_des_machines_publiques() -> None:
    guard = browser._PublicOnly()
    assert await guard.allows("https://cdn.shopify.test/x.js")
    assert await guard.allows("data:image/png;base64,AAAA")
    for url in ("http://10.0.0.1/admin", "https://169.254.169.254/latest", "https://interne.test/"):
        assert not await guard.allows(url)


# ── Firecrawl ───────────────────────────────────────────────────────────────


@respx.mock
async def test_autre_site_firecrawl_une_fois() -> None:
    not_shopify(respx.mock, OTHER)
    firecrawl = respx.post(FIRECRAWL_URL).mock(
        return_value=httpx.Response(
            200, json=firecrawl_answer(LONG_PAGE + "\n![x](https://cdn.autre-site.test/2.png)")
        )
    )
    async with fetch.new_client() as client:
        page = await read_page(OTHER, FIRECRAWL, client)
    assert firecrawl.call_count == 1
    sent = json.loads(firecrawl.calls[0].request.content)
    assert sent["url"] == OTHER and sent["formats"] == ["markdown", "images"]
    assert firecrawl.calls[0].request.headers["Authorization"] == "Bearer fc-test"
    assert page.method.value == "firecrawl"
    assert page.cost_usd == Decimal("0.005")
    assert page.image_urls == [
        "https://cdn.autre-site.test/creme.png",
        "https://cdn.autre-site.test/2.png",
    ]
    assert "![x]" not in page.text


@pytest.mark.parametrize(
    ("response", "reason", "calls"),
    [
        (httpx.TimeoutException("lent"), FailureReason.TIMEOUT, 2),
        (httpx.Response(408, json={"success": False}), FailureReason.TIMEOUT, 2),
        (httpx.Response(403, json={"success": False}), FailureReason.BLOCKED, 1),
        (httpx.Response(402, json={"success": False}), FailureReason.QUOTA_EXCEEDED, 1),
        (httpx.Response(200, json=firecrawl_answer("")), FailureReason.EMPTY, 1),
        (httpx.Response(200, json=firecrawl_answer(LONG_PAGE, 403)), FailureReason.BLOCKED, 1),
        (
            httpx.Response(200, json=firecrawl_answer("Just a moment... Verify you are human")),
            FailureReason.BLOCKED,
            1,
        ),
    ],
)
async def test_firecrawl_echecs(
    response: Any, reason: FailureReason, calls: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(readers, "FIRECRAWL_RETRY_AFTER_S", 0)
    with respx.mock:
        not_shopify(respx.mock, OTHER)
        route = respx.post(FIRECRAWL_URL)
        if isinstance(response, Exception):
            route.mock(side_effect=response)
        else:
            route.mock(return_value=response)
        async with fetch.new_client() as client:
            with pytest.raises(ReadFailedError) as error:
                await read_page(OTHER, FIRECRAWL, client)
    assert error.value.reason is reason
    assert route.call_count == calls  # une seule relance, sur erreur temporaire


@respx.mock
async def test_firecrawl_relance_une_fois_puis_reussit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(readers, "FIRECRAWL_RETRY_AFTER_S", 0)
    not_shopify(respx.mock, OTHER)
    route = respx.post(FIRECRAWL_URL).mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=firecrawl_answer(LONG_PAGE))]
    )
    async with fetch.new_client() as client:
        page = await read_page(OTHER, FIRECRAWL, client)
    assert route.call_count == 2 and "Crème hydratante" in page.text


# ── Garde-fou ───────────────────────────────────────────────────────────────


def test_allegation_chiffree_ou_garantie_exclue() -> None:
    lists = lists_of(analysis())
    snoring = lists["claims"][0]
    assert snoring["status"] == "excluded" and snoring["reason"]  # l'IA l'avait dite vérifiée
    assert lists["claims"][1]["status"] == "to_confirm"
    assert [b["text"] for b in lists["benefits"]] == ["Embout confortable"]  # doublon, vide retirés
    assert lists["reviews"][0]["text"] == "Les clients dorment mieux."
    risky = lists_of(analysis(benefits=["Réduit les taches en 14 jours", "Peau douce"]))
    assert [b["status"] for b in risky["benefits"]] == ["excluded", "verified"]


# ── API et job ──────────────────────────────────────────────────────────────


@pytest.fixture
def storage(tmp_path: Path) -> FakeStorage:
    return FakeStorage(tmp_path)


@pytest.fixture
def queue(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    sent: list[uuid.UUID] = []
    monkeypatch.setattr(tasks, "send", sent.append)
    return sent


@pytest.fixture
async def client(
    sessions: Sessions, tokens: TokenFactory, storage: FakeStorage, queue: Any
) -> AsyncIterator[AsyncClient]:
    async with sessions() as db, db.begin():
        await seed_catalog(db, CATALOG)
    catalog_service.invalidate_cache()
    app = create_app()
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_thumbnail_queue] = lambda: lambda _: None
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as http:
        yield http
    catalog_service.invalidate_cache()


class User:
    def __init__(self, client: AsyncClient, tokens: TokenFactory, email: str) -> None:
        self.client, self.headers = client, tokens.headers(email)
        self.workspace = ""

    async def login(self) -> "User":
        me = (await self.client.get("/api/me", headers=self.headers)).json()
        self.workspace = me["workspaces"][0]["id"]
        self.headers["X-Workspace-Id"] = self.workspace
        return self

    async def call(self, method: str, path: str, json: Any = None) -> httpx.Response:
        return await self.client.request(method, f"/api{path}", json=json, headers=self.headers)

    async def ok(self, method: str, path: str, json: Any = None) -> Any:
        """Réponse réussie, en JSON (objet ou liste)."""
        response = await self.call(method, path, json)
        assert response.status_code < 300, response.text
        return response.json() if response.content else {}


@pytest.fixture
async def aicha(client: AsyncClient, tokens: TokenFactory) -> User:
    return await User(client, tokens, "aicha@neem.studio").login()


@pytest.fixture
async def kofi(client: AsyncClient, tokens: TokenFactory) -> User:
    return await User(client, tokens, "kofi@neem.studio").login()


@pytest.fixture
def worker(sessions: Sessions, storage: FakeStorage) -> Tools:
    return Tools(
        sessions=sessions,
        redis=None,
        storage=storage,
        settings=FIRECRAWL,
        thumbnails=lambda _: None,
    )


async def analyze(user: User, worker: Tools, product: Json, url: str, force: bool = False) -> Any:
    job = await user.ok("POST", f"/products/{product['id']}/analyze", {"url": url, "force": force})
    await execute(uuid.UUID(job["id"]), worker)
    return await user.ok("GET", f"/products/{product['id']}")


@respx.mock
async def test_lien_shopify_remplit_la_fiche(aicha: User, worker: Tools, llm: StubLLM) -> None:
    mock_shopify(respx.mock, HONEX, "shopify_honex")
    firecrawl = respx.post(FIRECRAWL_URL)
    product = await aicha.ok("POST", "/products", {})
    project = await aicha.ok("POST", "/projects", {"studio_id": UGC})
    await aicha.ok("PATCH", f"/projects/{project['id']}", {"product_id": product["id"]})
    sheet = await analyze(aicha, worker, product, HONEX + "?variant=9")
    assert not firecrawl.called
    # Le projet au nom automatique prend le nom trouvé par l'analyse.
    named = await aicha.ok("GET", f"/projects/{project['id']}")
    assert named["name"] == "Anti-Snore Pro · UGC Studio"
    # Titre, marque, prix et devise viennent du JSON, pas de l'IA.
    assert (sheet["name"], sheet["brand_name"]) == ("Anti-Snore Pro", "Honex")
    assert (sheet["price_amount"], sheet["price_currency"]) == (3995, "USD")
    assert sheet["price_status"] == "to_confirm"
    assert sheet["extraction_method"] == "shopify" and sheet["source_url"] == HONEX
    assert sheet["claims"][0]["text"] == "Stops snoring from the very first night"
    assert sheet["claims"][0]["status"] == "excluded"
    assert sheet["benefits"] and sheet["objections"] and sheet["reviews"]
    assert sheet["found_images"] == ["https://cdn.shopify.test/honex-1.jpg"]
    assert sheet["analysis_job"]["status"] == "succeeded"
    assert "page_text" not in sheet and "raw_payload" not in sheet
    # Le texte de la page est passé comme donnée, entre balises.
    sent = llm.calls[0][1].content
    assert "<shopify>" in sent and "<page>" in sent and "My partner finally sleeps" in sent
    async with worker.sessions() as db:
        job = await db.get_one(Job, uuid.UUID(sheet["analysis_job"]["id"]))
        assert job.credits_charged == 1  # le prix affiché du modèle de texte
        assert job.provider_cost_usd == Decimal("0.002")  # l'appel à l'IA

    # Le prix reste à confirmer jusqu'au clic.
    confirmed = await aicha.ok("PATCH", f"/products/{product['id']}", {"price_status": "confirmed"})
    assert confirmed["price_status"] == "confirmed"
    edited = await aicha.ok(
        "PATCH", f"/products/{product['id']}", {"price_amount": 2995, "price_currency": "USD"}
    )
    assert edited["price_status"] == "to_confirm"


async def test_choisir_le_modele_de_l_analyse(aicha: User, kofi: User, sessions: Sessions) -> None:
    models = {(m.name, m.kind): str(m.id) for m in CATALOG.models}
    flash = models["Gemini 2.5 Flash", ModelKind.LLM]
    product = await aicha.ok("POST", "/products", {})
    project = await aicha.ok("POST", "/projects", {"studio_id": UGC})
    path = f"/products/{product['id']}/analyze"
    for refused in (
        models["FLUX schnell", ModelKind.IMAGE],  # ne fait pas de texte
        str(uuid.uuid4()),  # inconnu
    ):
        response = await aicha.call("POST", path, {"url": HONEX, "model_id": refused})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "model_unavailable"

    # Le projet d'un autre espace n'est pas touché, et rien n'est lancé.
    other = await kofi.ok("POST", "/projects", {"studio_id": UGC})
    body = {"url": HONEX, "model_id": flash, "project_id": other["id"]}
    assert (await aicha.call("POST", path, body)).status_code == 404

    job = await aicha.ok("POST", path, {**body, "project_id": project["id"]})
    assert (job["model_id"], job["credits_estimated"]) == (flash, 1)
    assert (await aicha.ok("GET", "/credits/balance"))["reserved"] == 1
    # L'étape retient le dernier modèle choisi.
    saved = await aicha.ok("GET", f"/projects/{project['id']}")
    assert saved["steps"][0]["data"]["models"] == {"llm": flash}


async def test_analyse_refusee_sans_credits(aicha: User, sessions: Sessions) -> None:
    product = await aicha.ok("POST", "/products", {})
    async with sessions() as db, db.begin():
        await db.execute(update(CreditAccount).values(balance=0))
    response = await aicha.call("POST", f"/products/{product['id']}/analyze", {"url": HONEX})
    assert response.status_code == 402
    assert response.json()["error"]["details"] == {"needed": 1, "available": 0, "missing": 1}


@respx.mock
async def test_meme_lien_lu_une_seule_fois(aicha: User, worker: Tools, llm: StubLLM) -> None:
    not_shopify(respx.mock, OTHER)
    firecrawl = respx.post(FIRECRAWL_URL).mock(
        return_value=httpx.Response(200, json=firecrawl_answer(LONG_PAGE))
    )
    first = await aicha.ok("POST", "/products", {})
    second = await aicha.ok("POST", "/products", {})
    await analyze(aicha, worker, first, OTHER)
    sheet = await analyze(aicha, worker, second, OTHER)
    assert firecrawl.call_count == 1
    assert sheet["extraction_method"] == "firecrawl" and sheet["name"] == "Nom inventé par l'IA"
    await analyze(aicha, worker, second, OTHER, force=True)  # « Relancer l'analyse »
    assert firecrawl.call_count == 2


@respx.mock
async def test_nouveau_lien_jamais_confondu_avec_l_ancien(
    aicha: User, worker: Tools, llm: StubLLM
) -> None:
    mock_shopify(respx.mock, SHOP, "shopify_simple")
    mock_shopify(respx.mock, HONEX, "shopify_honex")
    product = await aicha.ok("POST", "/products", {})
    assert (await analyze(aicha, worker, product, SHOP))["name"] == "Sérum Éclat Karité"
    sheet = await analyze(aicha, worker, product, HONEX)
    assert (sheet["name"], sheet["source_url"]) == ("Anti-Snore Pro", HONEX)
    assert "Anti-Snore" in llm.calls[-1][1].content


@respx.mock
async def test_echec_de_lecture_puis_saisie_a_la_main(
    aicha: User, worker: Tools, llm: StubLLM, storage: FakeStorage
) -> None:
    not_shopify(respx.mock, OTHER)
    respx.post(FIRECRAWL_URL).mock(return_value=httpx.Response(402, json={"success": False}))
    project = await aicha.ok("POST", "/projects", {"studio_id": UGC})
    product = await aicha.ok("POST", "/products", {})
    sheet = await analyze(aicha, worker, product, OTHER)
    assert sheet["failure_reason"] == "quota_exceeded"
    assert "remplissez la fiche à la main" in sheet["failure_message"]
    job = sheet["analysis_job"]
    assert (job["status"], job["error_code"]) == ("failed", "quota_exceeded")
    assert not llm.calls

    path = f"/projects/{project['id']}/steps/product/validate"
    await aicha.ok("PATCH", f"/projects/{project['id']}", {"product_id": product["id"]})
    blocked = await aicha.call("POST", path)
    assert blocked.status_code == 422
    assert blocked.json()["error"]["details"]["missing"] == [
        "Au moins une photo du produit",
        "Nom du produit",
        "Durée de la vidéo",
    ]

    # Saisie à la main : nom, liste, photo, durée et cible.
    await aicha.ok(
        "PATCH",
        f"/products/{product['id']}",
        {"name": "Crème Karité", "lists": {"claims": [{"text": "Guérit l'eczéma"}]}},
    )
    media = await upload_image(aicha, storage)
    photos = await aicha.ok("PUT", f"/products/{product['id']}/photos", {"media_ids": [media]})
    assert photos["photos"][0]["position"] == 0 and photos["claims"][0]["status"] == "excluded"
    project = await aicha.ok(
        "PATCH",
        f"/projects/{project['id']}",
        {"target_duration_s": 30, "market": "Côte d’Ivoire", "goal": "conversion_cod"},
    )
    assert project["settings"] == {"market": "Côte d’Ivoire", "goal": "conversion_cod"}
    validated = await aicha.ok("POST", path)
    assert validated["steps"][0]["status"] == "done"


async def upload_image(user: User, storage: FakeStorage) -> str:
    data = png()
    ticket = await user.ok(
        "POST", "/media/upload-url", {"kind": "image", "mime": "image/png", "size": len(data)}
    )
    storage.put(ticket["upload"]["url"].removeprefix("https://upload.test/"), data, "image/png")
    media = await user.ok("POST", f"/media/{ticket['media']['id']}/complete")
    return str(media["id"])


def mock_images(router: respx.Router, *names: str) -> None:
    for name in names:
        router.get(f"https://cdn.shopify.test/{name}").mock(
            return_value=httpx.Response(200, content=png(), headers={"content-type": "image/png"})
        )


@respx.mock
async def test_une_seule_image_du_site_devient_la_photo(
    aicha: User, worker: Tools, llm: StubLLM, storage: FakeStorage
) -> None:
    """Lecture réussie : la première image lisible du site, et elle seule, devient la photo, copiée
    dans notre stockage. Une image illisible est passée sans faire échouer l'analyse."""
    mock_shopify(respx.mock, SHOP, "shopify_simple")
    mock_images(respx.mock, "serum-1.png", "serum-2.png")
    first = await analyze(aicha, worker, await aicha.ok("POST", "/products", {}), SHOP)
    assert len(first["found_images"]) == 2 and len(first["photos"]) == 1
    assert sum(key.endswith(".png") for key in storage.objects) == 1  # la 2e n'est pas copiée
    storage.objects.clear()
    respx.get("https://cdn.shopify.test/serum-1.png").mock(return_value=httpx.Response(404))
    product = await aicha.ok("POST", "/products", {})
    sheet = await analyze(aicha, worker, product, SHOP, force=True)
    assert sheet["analysis_job"]["status"] == "succeeded"
    [photo] = sheet["photos"]
    assert photo["position"] == 0 and photo["url"]
    assert sum(key.endswith(".png") for key in storage.objects) == 1
    assert sheet["found_images"]  # toujours proposées pour échanger


@respx.mock
async def test_la_photo_de_l_utilisateur_n_est_remplacee_que_par_lui(
    aicha: User, worker: Tools, llm: StubLLM, storage: FakeStorage
) -> None:
    mock_shopify(respx.mock, SHOP, "shopify_simple")
    mock_images(respx.mock, "serum-1.png", "serum-2.png")
    product = await aicha.ok("POST", "/products", {})
    mine = await upload_image(aicha, storage)
    await aicha.ok("PUT", f"/products/{product['id']}/photos", {"media_ids": [mine]})
    sheet = await analyze(aicha, worker, product, SHOP)
    assert [p["media_id"] for p in sheet["photos"]] == [mine]
    # Choisir ensuite une image trouvée : copiée, elle prend la place de l'ancienne.
    url = "https://cdn.shopify.test/serum-2.png"
    sheet = await aicha.ok("POST", f"/products/{product['id']}/photos/import", {"urls": [url]})
    [photo] = sheet["photos"]
    assert photo["position"] == 0 and photo["media_id"] != mine
    # Remettre la sienne, restée dans la médiathèque, puis la retirer.
    path = f"/products/{product['id']}/photos"
    sheet = await aicha.ok("PUT", path, {"media_ids": [mine]})
    assert [p["media_id"] for p in sheet["photos"]] == [mine]
    assert (await aicha.ok("PUT", path, {"media_ids": []}))["photos"] == []
    foreign = {"urls": ["https://ailleurs.test/x.png"]}
    response = await aicha.call("POST", f"/products/{product['id']}/photos/import", foreign)
    assert response.status_code == 422  # seulement les images trouvées sur la page


@respx.mock
async def test_echec_de_l_ia_garde_la_page_lue(aicha: User, worker: Tools, llm: StubLLM) -> None:
    mock_shopify(respx.mock, SHOP, "shopify_simple")
    llm.error = ProviderFailed(retryable=False, detail="refus")
    product = await aicha.ok("POST", "/products", {})
    sheet = await analyze(aicha, worker, product, SHOP)
    assert sheet["failure_reason"] == "ai_failed"
    assert sheet["analysis_job"]["error_code"] == "ai_failed"
    async with worker.sessions() as db:
        row = await db.get_one(Product, uuid.UUID(product["id"]))
        assert row.page_text and "Sérum" in row.page_text


async def test_confirmer_exclure_et_isolation(aicha: User, kofi: User, sessions: Sessions) -> None:
    product = await aicha.ok("POST", "/products", {"name": "Sérum"})
    sheet = await aicha.ok(
        "PATCH",
        f"/products/{product['id']}",
        {"lists": {"benefits": [{"text": "Peau douce"}], "claims": [{"text": "Hydrate"}]}},
    )
    claim = sheet["claims"][0]
    assert (claim["status"], claim["source"]) == ("to_confirm", "user")
    base = f"/products/{product['id']}/claims"
    confirmed = await aicha.ok("POST", f"{base}/{claim['id']}/confirm")
    assert confirmed["claims"][0]["status"] == "verified"
    excluded = await aicha.ok("POST", f"{base}/{sheet['benefits'][0]['id']}/exclude")
    assert excluded["benefits"][0]["status"] == "excluded"
    assert excluded["benefits"][0]["decided_by"]
    # Réordonner sans changer le texte garde le statut.
    kept = await aicha.ok(
        "PATCH",
        f"/products/{product['id']}",
        {"lists": {"benefits": [{"id": sheet["benefits"][0]["id"], "text": "Peau douce"}]}},
    )
    assert kept["benefits"][0]["status"] == ItemStatus.EXCLUDED
    assert (await aicha.call("POST", f"{base}/{uuid.uuid4()}/confirm")).status_code == 404

    assert await kofi.ok("GET", "/products") == []
    assert (await kofi.call("GET", f"/products/{product['id']}")).status_code == 404
    project = await kofi.ok("POST", "/projects", {"studio_id": UGC})
    foreign = await kofi.call("PATCH", f"/projects/{project['id']}", {"product_id": product["id"]})
    assert foreign.status_code == 404
    [listed] = await aicha.ok("GET", "/products?q=sér")
    assert listed["name"] == "Sérum"
    await aicha.ok("DELETE", f"/products/{product['id']}")
    assert await aicha.ok("GET", "/products") == []


async def test_lien_invalide_refuse_tout_de_suite(aicha: User) -> None:
    product = await aicha.ok("POST", "/products", {})
    response = await aicha.call(
        "POST", f"/products/{product['id']}/analyze", {"url": "http://boutique.test/x"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_url"


async def test_une_photo_n_appartient_qu_a_un_produit(aicha: User, storage: FakeStorage) -> None:
    media = await upload_image(aicha, storage)
    first = await aicha.ok("POST", "/products", {"name": "A"})
    second = await aicha.ok("POST", "/products", {"name": "B"})
    await aicha.ok("PUT", f"/products/{first['id']}/photos", {"media_ids": [media]})
    taken = await aicha.call("PUT", f"/products/{second['id']}/photos", {"media_ids": [media]})
    assert taken.status_code == 409
    two = {"media_ids": [media, await upload_image(aicha, storage)]}
    assert (await aicha.call("PUT", f"/products/{first['id']}/photos", two)).status_code == 422


# ── Vrais sites (à la main : uv run pytest -m live) ─────────────────────────


@pytest.mark.live
@pytest.mark.parametrize("variable", ["LIVE_SHOPIFY_URL", "LIVE_WOOCOMMERCE_URL", "LIVE_REACT_URL"])
async def test_vrai_site(variable: str) -> None:
    """Lit une vraie page (Firecrawl compris, 1 crédit par page hors Shopify). Adresse dans la
    variable d'environnement, ex. LIVE_SHOPIFY_URL=https://honexcompany.com/products/…"""
    url = os.environ.get(variable)
    if not url:
        pytest.skip(f"{variable} non renseignée")
    async with fetch.new_client() as client:
        page = await read_page(normalize_url(url), get_settings(), client)
    assert len(page.text) > 200
    print(page.method, page.duration_ms, "ms", page.title, page.shopify.get("price"))


@pytest.mark.live
async def test_vrai_navigateur_shindefender() -> None:
    """Lance un vrai Chromium sur la boutique ShinDefender (gratuit, ~10 s)."""
    page = await browser.read_shopify(
        "https://www.shindefender.com/fr/products/shinguardian-pro", get_settings()
    )
    assert page is not None
    found = shopify.parse(page.raw)
    assert found is not None and found.product.title == "ShinGuardian Elite"
