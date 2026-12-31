"""KisanIQ schema — 13 core tables + 4 reserved (Phase-2) tables.

Mirrors Blueprint §8 (Database Design). Reserved tables exist in the schema
now so Phase-2 (marketplace, warehouses, analytics) needs no migration churn,
but nothing writes to them in Phase 1.
"""

from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------
# Core — reference data
# --------------------------------------------------------------------------

class Crop(Base):
    __tablename__ = "crops"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    # Exact commodity string used by the AGMARKNET / data.gov.in API.
    agmarknet_commodity: Mapped[str] = mapped_column(String(80))
    is_perishable: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Mandi(Base):
    __tablename__ = "mandis"
    __table_args__ = (UniqueConstraint("name", "district", "state"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))  # AGMARKNET market name
    district: Mapped[str] = mapped_column(String(80))
    state: Mapped[str] = mapped_column(String(80), default="Madhya Pradesh")
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)


class SupportedPair(Base):
    """The 3-5 crop x mandi pairs we serve. Hub table — everything hangs off a pair.
    Final pairs are chosen by the data-quality gate (>=60% reporting days)."""

    __tablename__ = "supported_pairs"
    __table_args__ = (UniqueConstraint("crop_id", "mandi_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    crop_id: Mapped[int] = mapped_column(ForeignKey("crops.id"))
    mandi_id: Mapped[int] = mapped_column(ForeignKey("mandis.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    reporting_pct: Mapped[float | None] = mapped_column(Float)  # data-quality gate score

    crop: Mapped[Crop] = relationship()
    mandi: Mapped[Mandi] = relationship()


# --------------------------------------------------------------------------
# Core — farmers
# --------------------------------------------------------------------------

class Farmer(Base):
    __tablename__ = "farmers"

    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True)  # phone = identity
    name: Mapped[str | None] = mapped_column(String(120))
    village: Mapped[str | None] = mapped_column(String(120))
    district: Mapped[str | None] = mapped_column(String(80))
    language: Mapped[str] = mapped_column(String(20), default="hindi")  # hindi | hinglish
    source: Mapped[str | None] = mapped_column(String(40))  # fpo | family | web | whatsapp
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)  # STOP opt-out => False
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class FarmerSubscription(Base):
    __tablename__ = "farmer_subscriptions"
    __table_args__ = (UniqueConstraint("farmer_id", "pair_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    farmer_id: Mapped[int] = mapped_column(ForeignKey("farmers.id"))
    pair_id: Mapped[int] = mapped_column(ForeignKey("supported_pairs.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# --------------------------------------------------------------------------
# Core — prices, predictions, advisories
# --------------------------------------------------------------------------

class PriceHistory(Base):
    """Daily prices per crop x mandi (wider than supported_pairs so the
    data-quality gate can evaluate candidates). Prices in Rs/quintal."""

    __tablename__ = "price_history"
    __table_args__ = (UniqueConstraint("crop_id", "mandi_id", "price_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    crop_id: Mapped[int] = mapped_column(ForeignKey("crops.id"))
    mandi_id: Mapped[int] = mapped_column(ForeignKey("mandis.id"))
    price_date: Mapped[date] = mapped_column(Date)
    min_price: Mapped[float | None] = mapped_column(Float)
    max_price: Mapped[float | None] = mapped_column(Float)
    modal_price: Mapped[float] = mapped_column(Float)
    arrivals_qtl: Mapped[float | None] = mapped_column(Float)
    variety: Mapped[str | None] = mapped_column(String(80))
    is_imputed: Mapped[bool] = mapped_column(Boolean, default=False)  # gap-fill flag
    source: Mapped[str] = mapped_column(String(20), default="agmarknet")  # agmarknet | mandi_owner
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ModelRun(Base):
    """MLflow-lite: one row per training run."""

    __tablename__ = "model_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    pair_id: Mapped[int] = mapped_column(ForeignKey("supported_pairs.id"))
    model_type: Mapped[str] = mapped_column(String(20))  # xgboost | prophet
    version: Mapped[str] = mapped_column(String(40))
    mape: Mapped[float | None] = mapped_column(Float)
    directional_accuracy: Mapped[float | None] = mapped_column(Float)
    artifact_path: Mapped[str | None] = mapped_column(String(255))
    params: Mapped[dict | None] = mapped_column(JSON)
    trained_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(primary_key=True)
    pair_id: Mapped[int] = mapped_column(ForeignKey("supported_pairs.id"))
    model_run_id: Mapped[int | None] = mapped_column(ForeignKey("model_runs.id"))
    predicted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    target_date: Mapped[date] = mapped_column(Date)
    horizon_days: Mapped[int] = mapped_column(Integer)  # 7 | 14
    predicted_min: Mapped[float] = mapped_column(Float)  # range, never a bare point
    predicted_max: Mapped[float] = mapped_column(Float)
    predicted_modal: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float | None] = mapped_column(Float)
    drivers: Mapped[dict | None] = mapped_column(JSON)  # feature-importance "why"
    # THE column: backfilled after target_date -> predicted-vs-actual funder proof.
    actual_modal_price: Mapped[float | None] = mapped_column(Float)


class Advisory(Base):
    __tablename__ = "advisories"

    id: Mapped[int] = mapped_column(primary_key=True)
    farmer_id: Mapped[int] = mapped_column(ForeignKey("farmers.id"))
    prediction_id: Mapped[int | None] = mapped_column(ForeignKey("predictions.id"))
    # SELL | WAIT | HOLD | LOW_CONFIDENCE | INSUFFICIENT_DATA
    decision: Mapped[str] = mapped_column(String(20))
    language: Mapped[str] = mapped_column(String(20), default="hindi")
    message_text: Mapped[str] = mapped_column(Text)  # exact words sent
    voice_file_ref: Mapped[str | None] = mapped_column(String(255))  # TTS voice note
    accepted: Mapped[bool | None] = mapped_column(Boolean)  # farmer followed it?
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MessageLog(Base):
    """Every message in/out (text + voice). Proves delivery; debugs the flow."""

    __tablename__ = "message_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    farmer_id: Mapped[int | None] = mapped_column(ForeignKey("farmers.id"))
    direction: Mapped[str] = mapped_column(String(3))  # in | out
    channel: Mapped[str] = mapped_column(String(10), default="text")  # text | voice
    wa_message_id: Mapped[str | None] = mapped_column(String(120))
    body: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(String(20))  # sent | delivered | read | failed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class WeatherHistory(Base):
    __tablename__ = "weather_history"
    __table_args__ = (UniqueConstraint("mandi_id", "weather_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    mandi_id: Mapped[int] = mapped_column(ForeignKey("mandis.id"))
    weather_date: Mapped[date] = mapped_column(Date)
    temp_min: Mapped[float | None] = mapped_column(Float)
    temp_max: Mapped[float | None] = mapped_column(Float)
    rainfall_mm: Mapped[float | None] = mapped_column(Float)
    humidity_pct: Mapped[float | None] = mapped_column(Float)


# --------------------------------------------------------------------------
# Core — Partner Portal (admin / mandi_owner / factory_owner)
# --------------------------------------------------------------------------

class Partner(Base):
    __tablename__ = "partners"

    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20))  # admin | mandi_owner | factory_owner
    password_hash: Mapped[str] = mapped_column(String(255))
    mandi_id: Mapped[int | None] = mapped_column(ForeignKey("mandis.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MandiPrice(Base):
    """Prices/arrivals entered by mandi owners — live data source that
    supplements AGMARKNET gaps and feeds predictions."""

    __tablename__ = "mandi_prices"
    __table_args__ = (UniqueConstraint("mandi_id", "crop_id", "price_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    mandi_id: Mapped[int] = mapped_column(ForeignKey("mandis.id"))
    crop_id: Mapped[int] = mapped_column(ForeignKey("crops.id"))
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"))
    price_date: Mapped[date] = mapped_column(Date)
    min_price: Mapped[float | None] = mapped_column(Float)
    max_price: Mapped[float | None] = mapped_column(Float)
    modal_price: Mapped[float] = mapped_column(Float)
    arrivals_qtl: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class FactoryDemand(Base):
    """Demand + buy-price posted by factory owners — early buy-side signal."""

    __tablename__ = "factory_demand"

    id: Mapped[int] = mapped_column(primary_key=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"))
    crop_id: Mapped[int] = mapped_column(ForeignKey("crops.id"))
    quantity_qtl: Mapped[float] = mapped_column(Float)
    buy_price: Mapped[float] = mapped_column(Float)  # Rs/quintal
    valid_till: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# --------------------------------------------------------------------------
# Reserved — in schema now, populated in Phase 2
# --------------------------------------------------------------------------

class MarketplaceOrder(Base):
    """Phase-2 marketplace: farmer <-> factory matches + transactions."""

    __tablename__ = "marketplace_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    farmer_id: Mapped[int] = mapped_column(ForeignKey("farmers.id"))
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"))
    crop_id: Mapped[int] = mapped_column(ForeignKey("crops.id"))
    quantity_qtl: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="proposed")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Warehouse(Base):
    __tablename__ = "warehouses"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    district: Mapped[str] = mapped_column(String(80))
    capacity_qtl: Mapped[float | None] = mapped_column(Float)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    contact: Mapped[str | None] = mapped_column(String(120))


class AuditLog(Base):
    """Who changed what — trust + compliance for portal edits."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_type: Mapped[str] = mapped_column(String(20))  # partner | system
    actor_id: Mapped[int | None] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(40))
    table_name: Mapped[str] = mapped_column(String(60))
    record_id: Mapped[int | None] = mapped_column(Integer)
    diff: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class UserEvent(Base):
    """Product analytics (opens, clicks, acceptance) for success metrics."""

    __tablename__ = "user_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    farmer_id: Mapped[int | None] = mapped_column(ForeignKey("farmers.id"))
    event_type: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# --------------------------------------------------------------------------
# Phase 2 — Farm management + Community
# --------------------------------------------------------------------------

class Field(Base):
    """A farmer's plot/field — the unit farm management hangs off."""

    __tablename__ = "fields"

    id: Mapped[int] = mapped_column(primary_key=True)
    farmer_id: Mapped[int] = mapped_column(ForeignKey("farmers.id"))
    name: Mapped[str] = mapped_column(String(80))
    crop: Mapped[str | None] = mapped_column(String(60))
    area_acres: Mapped[float | None] = mapped_column(Float)
    sowing_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LedgerEntry(Base):
    """Expense / income tracker line for a farmer (optionally tied to a field)."""

    __tablename__ = "ledger_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    farmer_id: Mapped[int] = mapped_column(ForeignKey("farmers.id"))
    field_id: Mapped[int | None] = mapped_column(ForeignKey("fields.id"))
    kind: Mapped[str] = mapped_column(String(10))  # expense | income
    category: Mapped[str | None] = mapped_column(String(40))  # seed, fertiliser, sale...
    amount: Mapped[float] = mapped_column(Float)
    entry_date: Mapped[date] = mapped_column(Date, default=date.today)
    note: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CommunityPost(Base):
    """Farmer forum post — question / tip / success story."""

    __tablename__ = "community_posts"

    id: Mapped[int] = mapped_column(primary_key=True)
    farmer_id: Mapped[int | None] = mapped_column(ForeignKey("farmers.id"))
    author_name: Mapped[str] = mapped_column(String(80), default="Kisan")
    kind: Mapped[str] = mapped_column(String(12), default="question")  # question | tip | success
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CommunityReply(Base):
    """Reply on a forum post."""

    __tablename__ = "community_replies"

    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("community_posts.id"))
    farmer_id: Mapped[int | None] = mapped_column(ForeignKey("farmers.id"))
    author_name: Mapped[str] = mapped_column(String(80), default="Kisan")
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# --------------------------------------------------------------------------
# Phase 3 — Marketplace listings + Expert consultations
# --------------------------------------------------------------------------

class ProduceListing(Base):
    """A farmer listing produce for sale (buyer-seller board)."""

    __tablename__ = "produce_listings"

    id: Mapped[int] = mapped_column(primary_key=True)
    farmer_id: Mapped[int | None] = mapped_column(ForeignKey("farmers.id"))
    seller_name: Mapped[str] = mapped_column(String(80), default="Kisan")
    crop: Mapped[str] = mapped_column(String(60))
    quantity_qtl: Mapped[float] = mapped_column(Float)
    expected_price: Mapped[float | None] = mapped_column(Float)  # Rs/qtl
    location: Mapped[str | None] = mapped_column(String(120))
    contact_phone: Mapped[str | None] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(240))
    status: Mapped[str] = mapped_column(String(12), default="open")  # open | sold
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class OtpChallenge(Base):
    """A one-time login code sent to a phone. Only the HASH of the code is stored,
    never the plaintext — so a DB leak can't reveal live codes."""

    __tablename__ = "otp_challenges"

    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))  # HMAC-SHA256 hex
    purpose: Mapped[str] = mapped_column(String(12), default="login")  # login | register
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    consumed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Consultation(Base):
    """Expert consultation request — routed to a KVK / agronomist."""

    __tablename__ = "consultations"

    id: Mapped[int] = mapped_column(primary_key=True)
    farmer_id: Mapped[int | None] = mapped_column(ForeignKey("farmers.id"))
    name: Mapped[str] = mapped_column(String(80), default="Kisan")
    phone: Mapped[str | None] = mapped_column(String(20))
    crop: Mapped[str | None] = mapped_column(String(60))
    topic: Mapped[str] = mapped_column(String(120))
    message: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(12), default="chat")  # chat | voice | video
    status: Mapped[str] = mapped_column(String(12), default="new")  # new | assigned | done
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
