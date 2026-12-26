"""Purchases as entitlements: what the broker (gm-central) turns into a :class:`~.access.Caller`.

Each marketplace client reads the products a user holds and returns entitlements, the product
ids :mod:`.access` checks (``<platform>:<id>``). Nothing here runs on its own: gm-central keeps
the user's tokens, calls these, caches the result and vouches for it. A transport is injected,
so tests never touch a real endpoint.

**itch.io** (verified): ``GET https://api.itch.io/profile/owned-keys`` with an OAuth token of
scope ``profile:owned`` ("games the user has purchased or claimed"). Each key has ``game_id``,
``purchase_id`` (set only when the game was bought) and ``game {title, url, classification, type}``. Use OAuth
(authorization code with PKCE, opened in the system browser) and ask for ``profile:owned`` only:
a user's settings API key is unscoped (the whole account). ``game:view:uploads`` is needed only
to download files, which this does not do.

**DriveThruRPG**: its API lets a user's purchases be read for that user's personal use (confirmed
by the user), but its documentation could not be read from here (the site refuses automated
clients). :class:`DriveThruRPGClient` has the same shape as the itch.io client and a transport
interface; :class:`StubTransport` is the only transport shipped. Wire the real one in gm-central
once the API documentation is in hand.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Protocol
from urllib.parse import urlencode

ITCH_AUTHORIZE = "https://itch.io/user/oauth"
ITCH_OWNED_KEYS = "https://api.itch.io/profile/owned-keys"
ITCH_SCOPE = "profile:owned"


@dataclass(frozen=True)
class Product:
    platform: str
    id: str
    title: str = ""
    url: str = ""
    purchased: bool = True     # itch.io: False for a key that was claimed, not bought
    # what the store says the product is, when it says: itch.io's game.classification (game,
    # assets, tool, game_mod, physical_game, soundtrack, comic, book, other) and game.type;
    # DriveThruRPG's library API gives none today (an application may read one it is given)
    classification: str = ""
    kind: str = ""
    publisher: str = ""        # itch.io: the game's user (display name); DriveThruRPG: publisher.name

    @property
    def product_id(self) -> str:
        return f"{self.platform}:{self.id}"


class Transport(Protocol):
    def get(self, url: str, *, token: str, params: dict | None = None) -> dict: ...


@dataclass
class StubTransport:
    """Answers from a dict of url -> list of pages (each a JSON body); records every call."""

    pages: dict[str, list[dict]] = field(default_factory=dict)
    calls: list[tuple[str, dict]] = field(default_factory=list)

    def get(self, url: str, *, token: str, params: dict | None = None) -> dict:
        self.calls.append((url, dict(params or {})))
        page = int((params or {}).get("page", 1))
        bodies = self.pages.get(url, [])
        return bodies[page - 1] if page <= len(bodies) else {}


def pkce_pair() -> tuple[str, str]:
    """(code_verifier, code_challenge) for OAuth's PKCE (S256)."""
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


class ItchClient:
    """itch.io: the user's owned keys, as products."""

    platform = "itchio"

    def __init__(self, transport: Transport):
        self.transport = transport

    @staticmethod
    def authorize_url(client_id: str, redirect_uri: str, state: str, code_challenge: str) -> str:
        """Where to send the user (in the system browser) to grant ``profile:owned`` only."""
        return ITCH_AUTHORIZE + "?" + urlencode({
            "client_id": client_id, "scope": ITCH_SCOPE, "response_type": "code", "redirect_uri": redirect_uri,
            "state": state, "code_challenge": code_challenge, "code_challenge_method": "S256"})

    def products(self, token: str, *, max_pages: int = 200, per_page: int = 500) -> list[Product]:
        """Every owned key, page by page **until an empty page**: itch.io's documentation says "A
        page can contain fewer than per_page keys even when more pages follow. Keep requesting
        pages until one comes back empty." A user can own several keys of one game (a purchase
        and a bundle claim): it is one product, bought if any of its keys was."""
        best: dict[str, Product] = {}
        for page in range(1, max_pages + 1):
            body = self.transport.get(ITCH_OWNED_KEYS, token=token, params={"page": page, "per_page": per_page})
            keys = body.get("owned_keys") or []
            if not keys:
                break
            for k in keys:
                g = k.get("game") or {}
                gid = k.get("game_id") or g.get("id")
                if gid is None:
                    continue
                p = Product("itchio", str(gid), g.get("title", ""), g.get("url", ""),
                            purchased=k.get("purchase_id") is not None,
                            classification=str(g.get("classification") or ""), kind=str(g.get("type") or ""),
                            publisher=str((g.get("user") or {}).get("display_name") or (g.get("user") or {}).get("username") or ""))
                if p.product_id not in best or (p.purchased and not best[p.product_id].purchased):
                    best[p.product_id] = p
        return [best[k] for k in sorted(best)]


class DriveThruRPGClient:
    """DriveThruRPG: the user's library, as products. Same shape as :class:`ItchClient`; the
    endpoint and its JSON are to be filled in from the API documentation (``library_url``,
    ``parse``). Personal use only: what it returns opens graphs for that user alone."""

    platform = "drivethrurpg"
    library_url = "drivethrurpg:library"   # placeholder: not a real URL; set by the real transport

    def __init__(self, transport: Transport, parse: Callable[[dict], Iterable[dict]] | None = None):
        self.transport = transport
        self.parse = parse or (lambda body: body.get("products") or [])

    def products(self, token: str, *, max_pages: int = 50) -> list[Product]:
        out = []
        for page in range(1, max_pages + 1):
            items = list(self.parse(self.transport.get(self.library_url, token=token, params={"page": page})))
            if not items:
                break
            out += [Product("drivethrurpg", str(p["id"]), p.get("title", ""), p.get("url", ""),
                            classification=str(p.get("classification") or ""), kind=str(p.get("kind") or ""),
                            publisher=str(p.get("publisher") or ""))
                    for p in items]
        return sorted(set(out), key=lambda p: p.product_id)


def entitlements(products: Iterable[Product], *, purchased_only: bool = False) -> frozenset[str]:
    """The product ids a caller holds. ``purchased_only`` drops itch.io keys that were claimed
    (free or given), for products whose licence asks for a purchase."""
    return frozenset(p.product_id for p in products if p.purchased or not purchased_only)


def caller_from(user: str, products: Iterable[Product], **kw: Any):
    from .access import Caller
    return Caller.of(user=user, products=entitlements(products, **kw))
