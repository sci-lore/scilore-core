"""Unpaywall: legal open-access PDF by DOI (needs an email in scilore.toml)."""

from __future__ import annotations

from .base import Connector


class UnpaywallConnector(Connector):
    name = "unpaywall"
    priority = 60

    def pdf_url(self, entity: dict) -> str | None:
        doi = entity["identifiers"].get("doi")
        if not doi or not self.email:
            return None
        r = self.http.get(f"https://api.unpaywall.org/v2/{doi}", params={"email": self.email})
        if r.status_code != 200:
            return None
        loc = r.json().get("best_oa_location") or {}
        return loc.get("url_for_pdf")
