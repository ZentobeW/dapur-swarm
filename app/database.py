"""Database layer for DAPUR-SWARM MVP.

Implements atomic persistence for:
- kitchen_hubs (per-hub shrinkage multipliers)
- inventory_fifo_batches (perishable FIFO lots)
- pos_channel_sku_caps (virtual brand SKU caps & channel fees)
- shift_negotiation_logs (immutable 3-round transcripts + HITL override diffs)
- supplier_webhooks (HMAC-SHA256 signed reorder payloads)
- shift_variance_logs (15-second end-of-shift shrinkage calibration)
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "dapur_swarm.db"
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DB_PATH}")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


class KitchenHub(Base):
    __tablename__ = "kitchen_hubs"

    hub_id = Column(String(32), primary_key=True)
    name = Column(String(120), nullable=False)
    city = Column(String(64), nullable=False)
    fryer_max_orders_per_hr = Column(Integer, nullable=False, default=95)
    shift_hours = Column(Float, nullable=False, default=3.5)
    shrinkage_buffer_pct = Column(Float, nullable=False, default=8.0)
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class InventoryFifoBatch(Base):
    __tablename__ = "inventory_fifo_batches"

    batch_id = Column(String(40), primary_key=True)
    hub_id = Column(String(32), nullable=False, index=True)
    ingredient_code = Column(String(40), nullable=False)
    ingredient_name = Column(String(120), nullable=False)
    qty_kg = Column(Float, nullable=False)
    reserved_kg = Column(Float, nullable=False, default=0.0)
    hours_to_expiry = Column(Float, nullable=False)
    unit_cost_idr_per_kg = Column(Integer, nullable=False)
    status = Column(String(24), nullable=False, default="AVAILABLE")  # AVAILABLE | LOCKED_FIFO
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class PosChannelSkuCap(Base):
    __tablename__ = "pos_channel_sku_caps"

    sku_code = Column(String(40), primary_key=True)
    hub_id = Column(String(32), nullable=False, index=True)
    brand_name = Column(String(100), nullable=False)
    menu_name = Column(String(140), nullable=False)
    channel_name = Column(String(64), nullable=False)
    commission_pct = Column(Float, nullable=False)
    gross_price_idr = Column(Integer, nullable=False)
    packaging_and_other_idr = Column(Integer, nullable=False)
    chicken_kg_per_unit = Column(Float, nullable=False)
    sambal_kg_per_unit = Column(Float, nullable=False)
    fryer_load_units = Column(Float, nullable=False, default=1.0)
    is_rescue_bundle = Column(Integer, nullable=False, default=0)
    base_demand_units = Column(Integer, nullable=False)
    current_pos_cap_units = Column(Integer, nullable=False, default=0)
    active_discount_pct = Column(Float, nullable=False, default=0.0)
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class ShiftNegotiationLog(Base):
    __tablename__ = "shift_negotiation_logs"

    run_id = Column(String(40), primary_key=True)
    hub_id = Column(String(32), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    shift_note = Column(Text, nullable=False)
    weather_condition = Column(String(64), nullable=False)
    parsed_constraints_json = Column(Text, nullable=False)
    rounds_transcript_json = Column(Text, nullable=False)
    agent_params_json = Column(Text, nullable=False)
    human_params_json = Column(Text, nullable=False)
    human_override_diff_json = Column(Text, nullable=False)
    allocation_result_json = Column(Text, nullable=False)
    projected_net_profit_idr = Column(Integer, nullable=False)
    baseline_net_profit_idr = Column(Integer, nullable=False)
    profit_lift_idr = Column(Integer, nullable=False)
    spoilage_kg = Column(Float, nullable=False)
    co2e_avoided_kg = Column(Float, nullable=False)
    status = Column(String(24), nullable=False, default="COMMITTED")


class SupplierWebhook(Base):
    __tablename__ = "supplier_webhooks"

    webhook_id = Column(String(40), primary_key=True)
    run_id = Column(String(40), nullable=False, index=True)
    target_url = Column(String(200), nullable=False)
    hmac_signature = Column(String(128), nullable=False)
    payload_json = Column(Text, nullable=False)
    delivery_status = Column(String(32), nullable=False, default="DISPATCHED_MOCK")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class ShiftVarianceLog(Base):
    __tablename__ = "shift_variance_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    hub_id = Column(String(32), nullable=False, index=True)
    expected_remaining_kg = Column(Float, nullable=False)
    actual_remaining_kg = Column(Float, nullable=False)
    variance_kg = Column(Float, nullable=False)
    old_shrinkage_pct = Column(Float, nullable=False)
    new_shrinkage_pct = Column(Float, nullable=False)
    note = Column(String(240), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class LiveOrderLog(Base):
    __tablename__ = "live_order_logs"

    order_id = Column(String(40), primary_key=True)
    hub_id = Column(String(32), nullable=False, index=True)
    sku_code = Column(String(40), nullable=False)
    brand_name = Column(String(100), nullable=False)
    channel_name = Column(String(64), nullable=False)
    qty_units = Column(Integer, nullable=False, default=1)
    net_revenue_idr = Column(Integer, nullable=False)
    net_profit_idr = Column(Integer, nullable=False)
    chicken_used_kg = Column(Float, nullable=False)
    sambal_used_kg = Column(Float, nullable=False)
    fefo_batches_used_json = Column(Text, nullable=False, default="[]")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class WebhookDeliveryLog(Base):
    __tablename__ = "webhook_delivery_logs"

    delivery_id = Column(String(40), primary_key=True)
    hub_id = Column(String(32), nullable=False, index=True)
    run_id = Column(String(40), nullable=False)
    target_url = Column(String(240), nullable=False)
    http_status = Column(Integer, nullable=False)
    hmac_verified = Column(Integer, nullable=False, default=1)
    latency_ms = Column(Float, nullable=False, default=0.0)
    hmac_signature = Column(String(128), nullable=False)
    response_snippet = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


def init_db() -> None:
    """Create tables and seed synthetic Kemang Hub demo data if empty."""
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if db.query(KitchenHub).filter_by(hub_id="HUB-KEMANG-01").first() is None:
            seed_kemang_hub(db)


def seed_kemang_hub(db: Session) -> None:
    """Seed Kemang Hub with the exact Tech League 2026 synthetic dataset."""
    now = datetime.now(timezone.utc)

    db.query(KitchenHub).filter_by(hub_id="HUB-KEMANG-01").delete()
    db.query(InventoryFifoBatch).filter_by(hub_id="HUB-KEMANG-01").delete()
    db.query(PosChannelSkuCap).filter_by(hub_id="HUB-KEMANG-01").delete()
    db.query(LiveOrderLog).filter_by(hub_id="HUB-KEMANG-01").delete()

    hub = KitchenHub(
        hub_id="HUB-KEMANG-01",
        name="Kemang Hub - Jakarta Selatan",
        city="Jakarta Selatan",
        fryer_max_orders_per_hr=95,
        shift_hours=2.5,
        shrinkage_buffer_pct=8.0,
        updated_at=now,
    )
    db.add(hub)

    batches = [
        InventoryFifoBatch(
            batch_id="FIFO-AYM-01",
            hub_id="HUB-KEMANG-01",
            ingredient_code="CHICKEN_THIGH",
            ingredient_name="Paha Ayam Fillet (Batch Kritis)",
            qty_kg=14.0,
            reserved_kg=0.0,
            hours_to_expiry=16.0,
            unit_cost_idr_per_kg=46000,
            status="AVAILABLE",
            updated_at=now,
        ),
        InventoryFifoBatch(
            batch_id="FIFO-AYM-02",
            hub_id="HUB-KEMANG-01",
            ingredient_code="CHICKEN_THIGH",
            ingredient_name="Paha Ayam Fillet (Batch Segar)",
            qty_kg=28.0,
            reserved_kg=0.0,
            hours_to_expiry=48.0,
            unit_cost_idr_per_kg=46000,
            status="AVAILABLE",
            updated_at=now,
        ),
        InventoryFifoBatch(
            batch_id="FIFO-SBL-01",
            hub_id="HUB-KEMANG-01",
            ingredient_code="SAMBAL_BASE",
            ingredient_name="Sambal Dasar Bawang & Cabai",
            qty_kg=28.0,
            reserved_kg=0.0,
            hours_to_expiry=36.0,
            unit_cost_idr_per_kg=32000,
            status="AVAILABLE",
            updated_at=now,
        ),
    ]
    db.add_all(batches)

    # Unit economics calibrated so net margin/unit after commission + PPN on fee + COGS matches spec:
    # 1. Ayam Geprek Kilat (ShopeeFood 28% fee): ~Rp 4,200/bowl
    # 2. RiceBowl Bento (GrabFood 24% fee): ~Rp 8,900/bowl
    # 3. Dapur Direct (Web/WA D2C 4% fee): ~Rp 14,500/bowl
    # 4. Hujan Hemat 2-Pack (D2C Rescue Bundle, 4% fee, 2x chicken = 0.30 kg): ~Rp 16,200/pack at 15% discount
    skus = [
        PosChannelSkuCap(
            sku_code="GEPREK-KILAT",
            hub_id="HUB-KEMANG-01",
            brand_name="Ayam Geprek Kilat",
            menu_name="Paket Geprek Sambal Bawang",
            channel_name="ShopeeFood",
            commission_pct=28.0,
            gross_price_idr=27500,
            packaging_and_other_idr=5933,
            chicken_kg_per_unit=0.15,
            sambal_kg_per_unit=0.06,
            fryer_load_units=1.0,
            is_rescue_bundle=0,
            base_demand_units=175,
            current_pos_cap_units=140,
            active_discount_pct=0.0,
            updated_at=now,
        ),
        PosChannelSkuCap(
            sku_code="RICEBOWL-BENTO",
            hub_id="HUB-KEMANG-01",
            brand_name="RiceBowl Bento",
            menu_name="Chicken Teriyaki RiceBowl",
            channel_name="GrabFood",
            commission_pct=24.0,
            gross_price_idr=38500,
            packaging_and_other_idr=11164,
            chicken_kg_per_unit=0.15,
            sambal_kg_per_unit=0.04,
            fryer_load_units=1.0,
            is_rescue_bundle=0,
            base_demand_units=165,
            current_pos_cap_units=110,
            active_discount_pct=0.0,
            updated_at=now,
        ),
        PosChannelSkuCap(
            sku_code="DAPUR-DIRECT",
            hub_id="HUB-KEMANG-01",
            brand_name="Dapur Direct",
            menu_name="Ayam Crispy Signature Box",
            channel_name="Web/WA D2C",
            commission_pct=4.0,
            gross_price_idr=35500,
            packaging_and_other_idr=10620,
            chicken_kg_per_unit=0.16,
            sambal_kg_per_unit=0.05,
            fryer_load_units=1.0,
            is_rescue_bundle=0,
            base_demand_units=65,
            current_pos_cap_units=50,
            active_discount_pct=0.0,
            updated_at=now,
        ),
        PosChannelSkuCap(
            sku_code="HUJAN-HEMAT-2PACK",
            hub_id="HUB-KEMANG-01",
            brand_name="Dapur Direct (Rescue)",
            menu_name="Hujan Hemat 2-Pack (FIFO Rescue)",
            channel_name="Web/WA D2C",
            commission_pct=4.0,
            gross_price_idr=68000,
            packaging_and_other_idr=22288,
            chicken_kg_per_unit=0.30,
            sambal_kg_per_unit=0.10,
            fryer_load_units=1.4,
            is_rescue_bundle=1,
            base_demand_units=55,
            current_pos_cap_units=0,
            active_discount_pct=15.0,
            updated_at=now,
        ),
    ]
    db.add_all(skus)
    db.commit()


def serialize_state(db: Session, hub_id: str = "HUB-KEMANG-01") -> dict[str, Any]:
    hub = db.query(KitchenHub).filter_by(hub_id=hub_id).first()
    batches = (
        db.query(InventoryFifoBatch)
        .filter_by(hub_id=hub_id)
        .order_by(InventoryFifoBatch.hours_to_expiry.asc())
        .all()
    )
    skus = db.query(PosChannelSkuCap).filter_by(hub_id=hub_id).all()
    recent_runs = (
        db.query(ShiftNegotiationLog)
        .filter_by(hub_id=hub_id)
        .order_by(ShiftNegotiationLog.created_at.desc())
        .limit(8)
        .all()
    )
    variance_logs = (
        db.query(ShiftVarianceLog)
        .filter_by(hub_id=hub_id)
        .order_by(ShiftVarianceLog.created_at.desc())
        .limit(5)
        .all()
    )
    live_orders = (
        db.query(LiveOrderLog)
        .filter_by(hub_id=hub_id)
        .order_by(LiveOrderLog.created_at.desc())
        .limit(12)
        .all()
    )
    all_live_orders = db.query(LiveOrderLog).filter_by(hub_id=hub_id).all()
    webhook_deliveries = (
        db.query(WebhookDeliveryLog)
        .filter_by(hub_id=hub_id)
        .order_by(WebhookDeliveryLog.created_at.desc())
        .limit(6)
        .all()
    )

    return {
        "hub": {
            "hub_id": hub.hub_id,
            "name": hub.name,
            "city": hub.city,
            "fryer_max_orders_per_hr": hub.fryer_max_orders_per_hr,
            "shift_hours": hub.shift_hours,
            "shrinkage_buffer_pct": round(hub.shrinkage_buffer_pct, 2),
        },
        "batches": [
            {
                "batch_id": b.batch_id,
                "ingredient_code": b.ingredient_code,
                "ingredient_name": b.ingredient_name,
                "qty_kg": round(b.qty_kg, 2),
                "reserved_kg": round(b.reserved_kg, 2),
                "hours_to_expiry": b.hours_to_expiry,
                "unit_cost_idr_per_kg": b.unit_cost_idr_per_kg,
                "status": b.status,
            }
            for b in batches
        ],
        "skus": [
            {
                "sku_code": s.sku_code,
                "brand_name": s.brand_name,
                "menu_name": s.menu_name,
                "channel_name": s.channel_name,
                "commission_pct": s.commission_pct,
                "gross_price_idr": s.gross_price_idr,
                "packaging_and_other_idr": s.packaging_and_other_idr,
                "chicken_kg_per_unit": s.chicken_kg_per_unit,
                "sambal_kg_per_unit": s.sambal_kg_per_unit,
                "fryer_load_units": s.fryer_load_units,
                "is_rescue_bundle": bool(s.is_rescue_bundle),
                "base_demand_units": s.base_demand_units,
                "current_pos_cap_units": s.current_pos_cap_units,
                "active_discount_pct": s.active_discount_pct,
            }
            for s in skus
        ],
        "recent_runs": [
            {
                "run_id": r.run_id,
                "created_at": r.created_at.isoformat(),
                "weather_condition": r.weather_condition,
                "projected_net_profit_idr": r.projected_net_profit_idr,
                "baseline_net_profit_idr": r.baseline_net_profit_idr,
                "profit_lift_idr": r.profit_lift_idr,
                "spoilage_kg": r.spoilage_kg,
                "co2e_avoided_kg": r.co2e_avoided_kg,
                "status": r.status,
                "human_override_diff": json.loads(r.human_override_diff_json),
            }
            for r in recent_runs
        ],
        "variance_logs": [
            {
                "id": v.id,
                "expected_remaining_kg": v.expected_remaining_kg,
                "actual_remaining_kg": v.actual_remaining_kg,
                "variance_kg": v.variance_kg,
                "old_shrinkage_pct": v.old_shrinkage_pct,
                "new_shrinkage_pct": v.new_shrinkage_pct,
                "note": v.note,
                "created_at": v.created_at.isoformat(),
            }
            for v in variance_logs
        ],
        "live_orders_summary": {
            "total_orders": len(all_live_orders),
            "total_units": sum(o.qty_units for o in all_live_orders),
            "total_revenue_idr": sum(o.net_revenue_idr for o in all_live_orders),
            "total_profit_idr": sum(o.net_profit_idr for o in all_live_orders),
            "total_chicken_kg": round(sum(o.chicken_used_kg for o in all_live_orders), 2),
        },
        "live_orders": [
            {
                "order_id": o.order_id,
                "sku_code": o.sku_code,
                "brand_name": o.brand_name,
                "channel_name": o.channel_name,
                "qty_units": o.qty_units,
                "net_revenue_idr": o.net_revenue_idr,
                "net_profit_idr": o.net_profit_idr,
                "chicken_used_kg": o.chicken_used_kg,
                "sambal_used_kg": o.sambal_used_kg,
                "fefo_batches_used": json.loads(o.fefo_batches_used_json),
                "created_at": o.created_at.isoformat(),
            }
            for o in live_orders
        ],
        "webhook_deliveries": [
            {
                "delivery_id": w.delivery_id,
                "run_id": w.run_id,
                "target_url": w.target_url,
                "http_status": w.http_status,
                "hmac_verified": bool(w.hmac_verified),
                "latency_ms": w.latency_ms,
                "hmac_signature": w.hmac_signature,
                "response_snippet": w.response_snippet,
                "created_at": w.created_at.isoformat(),
            }
            for w in webhook_deliveries
        ],
    }
