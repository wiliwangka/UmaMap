"""NOT CONFIGURED. Placeholders for platforms that need authorized API access.

They collect nothing. Scraping these platforms is not an option (see DECISIONS.md).
"""

from __future__ import annotations

from . import Context, Result


class InstagramAdapter:
    name = "instagram"

    def collect(self, ctx: Context) -> Result:
        return Result("skipped", "not configured: needs an approved Instagram API app")


class TikTokAdapter:
    name = "tiktok"

    def collect(self, ctx: Context) -> Result:
        return Result("skipped", "not configured: needs approved TikTok API access")
