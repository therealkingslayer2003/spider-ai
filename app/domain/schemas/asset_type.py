from enum import Enum


class AssetType(str, Enum):  # noqa: UP042 - str() keeps the member name
    """Supported asset types."""

    STOCK = "stock"
    CRYPTO = "crypto"
    ETF = "etf"
    COMMODITY = "commodity"
    INDEX = "index"
    FX = "fx"
