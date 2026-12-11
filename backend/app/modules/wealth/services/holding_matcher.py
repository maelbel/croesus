"""Finding which of an account's holdings a security in a broker file is: by ISIN, then symbol,
then exact name, never across two different ISINs (same ticker or name, different security)."""

from app.modules.wealth.models import Asset


class HoldingMatcher:
    """An account's holdings to match securities against. With `once`, each holding is matched at
    most once (a positions file lists each security once); without it, a holding can match many
    times (every operation on the same security)."""

    def __init__(self, assets: list[Asset], *, once: bool) -> None:
        self.assets = assets
        self.once = once
        self.taken: set[int] = set()

    def match(self, isin: str | None, symbol: str | None, name: str | None) -> tuple[Asset, str] | tuple[None, None]:
        rules = (
            ("isin", isin, lambda asset: asset.isin),
            ("symbol", symbol.upper() if symbol else None, lambda asset: (asset.symbol or "").upper() or None),
            ("name", name, lambda asset: asset.name),
        )
        for how, wanted, key in rules:
            if wanted is None:
                continue
            for asset in self.assets:
                if asset.id in self.taken or key(asset) != wanted:
                    continue
                if isin and asset.isin and asset.isin != isin:
                    continue
                if self.once:
                    self.taken.add(asset.id)
                return asset, how
        return None, None

    def unmatched(self) -> list[Asset]:
        """The holdings no security matched (only meaningful with `once`)."""
        return [asset for asset in self.assets if asset.id not in self.taken]
