"""Reusable `RetailerUrlValidator` with safe IDNA, suffix checks & exact-match default (PART 13.8)."""

from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import re
from urllib.parse import urlsplit

_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".arpa", ".home.arpa", ".test", ".invalid")
_BROAD_PUBLIC_SUFFIXES = frozenset({
    "com", "net", "org", "edu", "gov", "io", "co", "in", "uk", "us", "de", "fr", "au",
    "co.in", "net.in", "org.in", "ac.in", "gov.in", "co.uk", "org.uk", "ac.uk",
    "com.au", "net.au", "org.au", "co.jp", "ne.jp", "com.br", "co.nz",
})
_CNTRL_OR_SPACE_RE = re.compile(r"[\s\x00-\x1f\x7f]")


@dataclass(frozen=True, slots=True)
class ApprovedRetailerDomain:
    hostname: str
    allow_subdomains: bool
    verification_status: str
    is_active: bool


def normalize_retailer_hostname(raw_hostname: str) -> str:
    """Normalizes internationalized hostnames via IDNA ASCII and rejects unsafe/broad entries."""
    if not isinstance(raw_hostname, str):
        raise ValueError("Hostname must be a string.")
    cleaned = raw_hostname.strip().rstrip(".").lower()
    if not cleaned or _CNTRL_OR_SPACE_RE.search(cleaned):
        raise ValueError("Hostname must not be empty or contain whitespace/control characters.")
    if "*" in cleaned or "/" in cleaned or "\\" in cleaned or "@" in cleaned or ":" in cleaned:
        raise ValueError("Wildcards, paths, ports, and credentials are not allowed in hostnames.")

    try:
        ascii_host = cleaned.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise ValueError("Hostname failed IDNA normalization.") from exc

    if len(ascii_host) > 253 or "." not in ascii_host:
        raise ValueError("Hostname must be a fully qualified DNS domain.")
    try:
        ipaddress.ip_address(ascii_host)
    except ValueError:
        pass
    else:
        raise ValueError("IP literal hostnames are not permitted.")

    if ascii_host in {"localhost"} or ascii_host.endswith(_BLOCKED_SUFFIXES):
        raise ValueError("Local, private, or reserved hostnames are not permitted.")
    if ascii_host in _BROAD_PUBLIC_SUFFIXES:
        raise ValueError("Broad public suffixes cannot be registered as approved retailer domains.")

    labels = ascii_host.split(".")
    if any(not _LABEL_RE.match(lbl) for lbl in labels):
        raise ValueError("Hostname contains invalid DNS labels.")
    return ascii_host


class RetailerUrlValidator:
    """Validates external shopping destinations strictly without performing network fetches."""

    @staticmethod
    def validate_url(
        product_url: str,
        *,
        retailer_is_active: bool,
        domains: list[ApprovedRetailerDomain] | tuple[ApprovedRetailerDomain, ...],
    ) -> str:
        if not retailer_is_active:
            raise ValueError("Retailer is inactive; outbound links are ineligible.")
        if not isinstance(product_url, str) or not (12 <= len(product_url) <= 2048):
            raise ValueError("Product URL length must be between 12 and 2048 characters.")
        if _CNTRL_OR_SPACE_RE.search(product_url) or "\\" in product_url:
            raise ValueError("Product URL contains invalid whitespace, backslashes, or control characters.")

        parsed = urlsplit(product_url)
        if parsed.scheme.lower() != "https":
            raise ValueError("Only HTTPS destination URLs are permitted.")
        if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
            raise ValueError("Embedded credentials in URLs are not permitted.")
        if ":" in parsed.netloc or "[" in parsed.netloc or not parsed.hostname:
            raise ValueError("Explicit ports and IP literals in URLs are not permitted.")

        # Validate target hostname via same IDNA pipeline (allowing reserved .example domains only when explicitly registered in tests).
        raw_host = parsed.hostname.strip().rstrip(".").lower()
        try:
            host = raw_host.encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise ValueError("URL hostname failed IDNA normalization.") from exc
        if any(host == lbl for lbl in ("localhost",)) or host.endswith(_BLOCKED_SUFFIXES):
            raise ValueError("Destination targets a local or reserved host.")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError("Destination must not use an IP address literal.")

        eligible_domains = [
            d for d in domains if d.is_active and d.verification_status == "verified"
        ]
        if not eligible_domains:
            raise ValueError("Retailer has no active verified destination domains.")

        for d in eligible_domains:
            approved = d.hostname.strip().rstrip(".").lower()
            if host == approved:
                return product_url
            if d.allow_subdomains and host.endswith(f".{approved}"):
                return product_url

        raise ValueError(
            f"Destination host '{host}' does not match any active verified domain for this retailer."
        )
