"""ORM 모델 레지스트리."""

from sooljang.infrastructure.database.models.ai_settings import (
    AI_PROVIDER_KINDS,
    DEFAULT_MODELS,
    SEARCH_PROVIDER_KINDS,
    AiProviderSetting,
    ProviderKind,
)
from sooljang.infrastructure.database.models.auth import Session, User
from sooljang.infrastructure.database.models.auth_enums import UserRole
from sooljang.infrastructure.database.models.category import Category, Producer, Variety
from sooljang.infrastructure.database.models.category_seed import CategorySeed
from sooljang.infrastructure.database.models.create_receipt import CreateReceipt
from sooljang.infrastructure.database.models.feedback import RecommendationFeedback
from sooljang.infrastructure.database.models.inventory import (
    IN_STOCK_STATUSES,
    Bottle,
    BottleStatus,
    Purchase,
    Vendor,
    VendorKind,
)
from sooljang.infrastructure.database.models.product import (
    MAX_RATING,
    MIN_RATING,
    BarcodeType,
    Product,
    ProductVariety,
    Sku,
)
from sooljang.infrastructure.database.models.record_event import RecordEvent
from sooljang.infrastructure.database.models.saved_view import SavedView
from sooljang.infrastructure.database.models.storage_location import StorageLocation
from sooljang.infrastructure.database.models.tag import ProductTag, Tag
from sooljang.infrastructure.database.models.tasting import (
    Attachment,
    AttachmentKind,
    TastingSession,
)
from sooljang.infrastructure.database.models.wishlist import WishlistItem

__all__ = [
    "AI_PROVIDER_KINDS",
    "DEFAULT_MODELS",
    "IN_STOCK_STATUSES",
    "MAX_RATING",
    "MIN_RATING",
    "SEARCH_PROVIDER_KINDS",
    "AiProviderSetting",
    "Attachment",
    "AttachmentKind",
    "BarcodeType",
    "Bottle",
    "BottleStatus",
    "Category",
    "CategorySeed",
    "CreateReceipt",
    "Producer",
    "Product",
    "ProductTag",
    "ProductVariety",
    "ProviderKind",
    "Purchase",
    "RecommendationFeedback",
    "RecordEvent",
    "SavedView",
    "Session",
    "Sku",
    "StorageLocation",
    "Tag",
    "TastingSession",
    "User",
    "UserRole",
    "Variety",
    "Vendor",
    "VendorKind",
    "WishlistItem",
]
