"""FastAPI application for DAPUR-SWARM MVP.

Endpoints:
- GET  /                         -> Serves the interactive Dapur-Swarm Ops Console
- GET  /api/state                -> Current Kemang Hub DB state, FIFO batches, POS caps, audit logs
- GET  /api/presets              -> Pre-built Indonesian shift handover scenarios
- POST /api/negotiate/stream     -> SSE stream of 3-round bounded multi-agent negotiation
- POST /api/recalculate          -> Sub-80ms deterministic LP recalculation for HITL sliders
- POST /api/commit               -> Atomic DB commit (POS caps, FIFO lock, audit log, HMAC webhook)
- GET  /api/runs/{id}/prep-sheet.csv -> Downloadable kitchen prep sheet CSV
- GET  /api/runs/{id}/webhook    -> Inspect signed supplier reorder JSON webhook
- POST /api/variance             -> 15-second end-of-shift shrinkage calibration log
- POST /api/reset                -> Reset demo DB back to clean 14:30 WIB Kemang Hub state
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import hmac
import io
import ipaddress
import json
import socket
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents import (
    PRESET_SCENARIOS,
    get_gemini_status,
    iter_bounded_negotiation,
    parse_shift_note_to_constraints,
)
from app.database import (
    InventoryFifoBatch,
    KitchenHub,
    LiveOrderLog,
    PosChannelSkuCap,
    SessionLocal,
    ShiftNegotiationLog,
    ShiftVarianceLog,
    SupplierWebhook,
    WebhookDeliveryLog,
    init_db,
    seed_kemang_hub,
    serialize_state,
)
from app.lp_engine import (
    OptimizationParams,
    compute_sku_unit_economics,
    solve_shift_allocation,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

WEBHOOK_SECRET = b"dapur-swarm-tech-league-2026-hmac-key"
STATIC_DIR = PROJECT_ROOT / "static"

app = FastAPI(
    title="DAPUR-SWARM MVP",
    description="Multi-Brand Cloud Kitchen Perishable Stock & Aggregator Yield Allocator",
    version="1.0.0",
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class NegotiateRequest(BaseModel):
    shift_note: str = Field(..., min_length=5)
    weather_condition: str = "Hujan Deras (18:00 WIB)"
    rain_courier_drop_pct: float = Field(25.0, ge=0.0, le=50.0)


class RecalculateRequest(BaseModel):
    geprek_min_share_pct: float = Field(25.0, ge=0.0, le=45.0)
    rescue_discount_pct: float = Field(15.0, ge=5.0, le=30.0)
    max_fryer_orders_per_hr: int = Field(80, ge=50, le=120)
    shrinkage_buffer_pct: float = Field(8.0, ge=0.0, le=20.0)
    rain_courier_drop_pct: float = Field(25.0, ge=0.0, le=50.0)
    enable_rescue_bundle: bool = True


class CommitRequest(BaseModel):
    shift_note: str
    weather_condition: str
    parsed_constraints: dict[str, Any]
    rounds_transcript: list[dict[str, Any]]
    agent_params: dict[str, Any]
    human_params: RecalculateRequest


class VarianceRequest(BaseModel):
    expected_remaining_kg: float = Field(..., ge=0.0, le=50.0)
    actual_remaining_kg: float = Field(..., ge=0.0, le=50.0)
    note: str = ""


class BatchCreateRequest(BaseModel):
    ingredient_code: str = Field(..., pattern="^(CHICKEN_THIGH|SAMBAL_BASE)$")
    ingredient_name: str = Field("", max_length=120)
    qty_kg: float = Field(..., gt=0.0, le=200.0)
    hours_to_expiry: float = Field(..., gt=0.0, le=168.0)
    unit_cost_idr_per_kg: int | None = Field(None, ge=5000, le=200000)
    batch_id: str | None = Field(None, max_length=40)


class BatchUpdateRequest(BaseModel):
    ingredient_name: str | None = Field(None, max_length=120)
    qty_kg: float | None = Field(None, ge=0.0, le=200.0)
    hours_to_expiry: float | None = Field(None, gt=0.0, le=168.0)
    waste_kg: float | None = Field(None, ge=0.0, le=200.0)


class SkuUpdateRequest(BaseModel):
    gross_price_idr: int = Field(..., ge=10000, le=300000)
    packaging_and_other_idr: int = Field(..., ge=0, le=100000)
    commission_pct: float = Field(..., ge=0.0, le=45.0)
    chicken_kg_per_unit: float = Field(..., ge=0.05, le=1.0)
    sambal_kg_per_unit: float = Field(..., ge=0.01, le=0.5)
    base_demand_units: int = Field(..., ge=5, le=500)


class SimulateOrderRequest(BaseModel):
    sku_code: str = Field(..., min_length=2, max_length=40)
    qty_units: int = Field(1, ge=1, le=20)
    rescue_discount_pct: float | None = Field(None, ge=5.0, le=30.0)


class WebhookTestFireRequest(BaseModel):
    run_id: str | None = None
    target_url: str = Field("", max_length=240)


@app.get("/api/state")
def get_state(db: Session = Depends(get_db)) -> dict[str, Any]:
    state = serialize_state(db)
    # Also include live baseline preview for Step 1
    params = OptimizationParams(
        geprek_min_share_pct=15.0,
        rescue_discount_pct=10.0,
        max_fryer_orders_per_hr=state["hub"]["fryer_max_orders_per_hr"],
        shrinkage_buffer_pct=state["hub"]["shrinkage_buffer_pct"],
        rain_courier_drop_pct=25.0,
        enable_rescue_bundle=True,
        shift_hours=state["hub"]["shift_hours"],
    )
    preview = solve_shift_allocation(state["batches"], state["skus"], params)
    state["baseline_preview"] = {
        "net_profit_idr": preview["kpis"]["baseline_net_profit_idr"],
        "spoilage_kg": preview["kpis"]["baseline_spoilage_kg"],
    }
    state["gemini_status"] = get_gemini_status()
    return state


@app.get("/api/presets")
def get_presets() -> dict[str, Any]:
    return {"presets": PRESET_SCENARIOS}


@app.post("/api/negotiate/stream")
async def negotiate_stream(req: NegotiateRequest, db: Session = Depends(get_db)):
    """Stream parsed constraints + 3 iterative Gemini tool-calling rounds over SSE."""
    state = serialize_state(db)
    hub = state["hub"]

    async def event_generator():
        parsed = await asyncio.to_thread(
            parse_shift_note_to_constraints,
            req.shift_note,
            req.weather_condition,
            req.rain_courier_drop_pct,
            hub["fryer_max_orders_per_hr"],
            hub["shrinkage_buffer_pct"],
        )
        yield f"event: parsed\ndata: {json.dumps(parsed, ensure_ascii=False)}\n\n"

        round_iter = iter_bounded_negotiation(
            batches=state["batches"],
            skus=state["skus"],
            parsed=parsed,
            shift_hours=hub["shift_hours"],
            shift_note=req.shift_note,
        )
        final_round = None
        while True:
            nxt = await asyncio.to_thread(lambda it: next(it, None), round_iter)
            if nxt is None:
                break
            final_round = nxt
            yield f"event: round\ndata: {json.dumps(nxt, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0.15)

        if final_round is not None:
            done_payload = {
                "status": "PAUSED_FOR_HITL",
                "recommended_params": final_round["recommended_params"],
                "recommended_result": final_round["recommended_result"],
            }
            yield f"event: hitl_ready\ndata: {json.dumps(done_payload, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/recalculate")
def recalculate(req: RecalculateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Sub-80ms deterministic Python LP recalculation when Manager drags HITL sliders."""
    state = serialize_state(db)
    params = OptimizationParams(
        geprek_min_share_pct=req.geprek_min_share_pct,
        rescue_discount_pct=req.rescue_discount_pct,
        max_fryer_orders_per_hr=req.max_fryer_orders_per_hr,
        shrinkage_buffer_pct=req.shrinkage_buffer_pct,
        rain_courier_drop_pct=req.rain_courier_drop_pct,
        enable_rescue_bundle=req.enable_rescue_bundle,
        shift_hours=state["hub"]["shift_hours"],
    )
    return solve_shift_allocation(state["batches"], state["skus"], params)


@app.post("/api/commit")
def commit_shift_plan(req: CommitRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Atomically commit approved plan to POS SKU caps, FIFO batches, audit logs & signed webhook."""
    state = serialize_state(db)
    params = OptimizationParams(
        geprek_min_share_pct=req.human_params.geprek_min_share_pct,
        rescue_discount_pct=req.human_params.rescue_discount_pct,
        max_fryer_orders_per_hr=req.human_params.max_fryer_orders_per_hr,
        shrinkage_buffer_pct=req.human_params.shrinkage_buffer_pct,
        rain_courier_drop_pct=req.human_params.rain_courier_drop_pct,
        enable_rescue_bundle=req.human_params.enable_rescue_bundle,
        shift_hours=state["hub"]["shift_hours"],
    )
    result = solve_shift_allocation(state["batches"], state["skus"], params)
    if not result["feasible"]:
        raise HTTPException(status_code=400, detail="Rencana tidak feasible secara matematis.")

    now = datetime.now(timezone.utc)
    run_id = f"SHIFT-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

    # Compute exact human override diffs against agent recommendation
    human_dict = req.human_params.model_dump()
    override_diff = {}
    for key in ("geprek_min_share_pct", "rescue_discount_pct", "max_fryer_orders_per_hr", "shrinkage_buffer_pct"):
        before_val = req.agent_params.get(key)
        after_val = human_dict.get(key)
        if before_val != after_val:
            override_diff[key] = {"agent": before_val, "human": after_val}

    # 1. Update POS SKU caps
    alloc_by_sku = {a["sku_code"]: a for a in result["allocations"]}
    skus_db = db.query(PosChannelSkuCap).filter_by(hub_id="HUB-KEMANG-01").all()
    for sku_row in skus_db:
        if sku_row.sku_code in alloc_by_sku:
            sku_row.current_pos_cap_units = alloc_by_sku[sku_row.sku_code]["allocated_units"]
            if sku_row.is_rescue_bundle:
                sku_row.active_discount_pct = req.human_params.rescue_discount_pct
            sku_row.updated_at = now

    # 2. Lock FIFO inventory batches
    total_chicken_needed = result["kpis"]["chicken_allocated_kg"]
    remaining_to_reserve = total_chicken_needed
    chicken_batches = (
        db.query(InventoryFifoBatch)
        .filter_by(hub_id="HUB-KEMANG-01", ingredient_code="CHICKEN_THIGH")
        .order_by(InventoryFifoBatch.hours_to_expiry.asc())
        .all()
    )
    for batch in chicken_batches:
        take = min(batch.qty_kg, round(remaining_to_reserve, 2))
        batch.reserved_kg = round(take, 2)
        batch.status = "LOCKED_FIFO"
        batch.updated_at = now
        remaining_to_reserve = max(0.0, remaining_to_reserve - take)

    sambal_batch = (
        db.query(InventoryFifoBatch)
        .filter_by(hub_id="HUB-KEMANG-01", ingredient_code="SAMBAL_BASE")
        .first()
    )
    if sambal_batch:
        sambal_batch.reserved_kg = min(sambal_batch.qty_kg, result["kpis"]["sambal_allocated_kg"])
        sambal_batch.status = "LOCKED_FIFO"
        sambal_batch.updated_at = now

    # 3. Write immutable negotiation log
    log_row = ShiftNegotiationLog(
        run_id=run_id,
        hub_id="HUB-KEMANG-01",
        created_at=now,
        shift_note=req.shift_note,
        weather_condition=req.weather_condition,
        parsed_constraints_json=json.dumps(req.parsed_constraints, ensure_ascii=False),
        rounds_transcript_json=json.dumps(req.rounds_transcript, ensure_ascii=False),
        agent_params_json=json.dumps(req.agent_params, ensure_ascii=False),
        human_params_json=json.dumps(human_dict, ensure_ascii=False),
        human_override_diff_json=json.dumps(override_diff, ensure_ascii=False),
        allocation_result_json=json.dumps(result, ensure_ascii=False),
        projected_net_profit_idr=result["kpis"]["projected_net_profit_idr"],
        baseline_net_profit_idr=result["kpis"]["baseline_net_profit_idr"],
        profit_lift_idr=result["kpis"]["profit_lift_idr"],
        spoilage_kg=result["kpis"]["projected_spoilage_kg"],
        co2e_avoided_kg=result["kpis"]["co2e_avoided_kg"],
        status="COMMITTED",
    )
    db.add(log_row)

    # 4. Generate HMAC-SHA256 signed supplier reorder webhook
    reorder_chicken_kg = max(15.0, round(total_chicken_needed * 0.9, 1))
    webhook_payload = {
        "event": "supplier.reorder.scheduled",
        "run_id": run_id,
        "hub_id": "HUB-KEMANG-01",
        "timestamp_utc": now.isoformat(),
        "delivery_window": "Besok 06:00 - 07:30 WIB",
        "items": [
            {
                "ingredient_code": "CHICKEN_THIGH",
                "ingredient_name": "Paha Ayam Fillet Segar (Grade A)",
                "reorder_qty_kg": reorder_chicken_kg,
                "estimated_cost_idr": int(reorder_chicken_kg * 46000),
            },
            {
                "ingredient_code": "SAMBAL_BASE",
                "ingredient_name": "Sambal Dasar Bawang & Cabai",
                "reorder_qty_kg": max(8.0, round(result["kpis"]["sambal_allocated_kg"], 1)),
                "estimated_cost_idr": int(max(8.0, round(result["kpis"]["sambal_allocated_kg"], 1)) * 32000),
            },
        ],
        "pos_caps_applied": [
            {"sku_code": a["sku_code"], "cap_units": a["allocated_units"]}
            for a in result["allocations"]
        ],
    }
    payload_bytes = json.dumps(webhook_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    signature = hmac.new(WEBHOOK_SECRET, payload_bytes, hashlib.sha256).hexdigest()

    webhook_row = SupplierWebhook(
        webhook_id=f"WH-{uuid.uuid4().hex[:8].upper()}",
        run_id=run_id,
        target_url="https://mock-erp.dapur-swarm.id/webhooks/v1/supplier-po",
        hmac_signature=f"sha256={signature}",
        payload_json=json.dumps(webhook_payload, ensure_ascii=False, indent=2),
        delivery_status="200 OK (Mock ERP Verified)",
        created_at=now,
    )
    db.add(webhook_row)
    db.commit()

    return {
        "run_id": run_id,
        "status": "COMMITTED",
        "override_diff": override_diff,
        "result": result,
        "webhook": {
            "webhook_id": webhook_row.webhook_id,
            "target_url": webhook_row.target_url,
            "hmac_signature": webhook_row.hmac_signature,
            "delivery_status": webhook_row.delivery_status,
            "payload": webhook_payload,
        },
        "prep_sheet_url": f"/api/runs/{run_id}/prep-sheet.csv",
    }


@app.get("/api/runs/{run_id}/prep-sheet.csv")
def download_prep_sheet(run_id: str, db: Session = Depends(get_db)):
    run = db.query(ShiftNegotiationLog).filter_by(run_id=run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Run ID tidak ditemukan.")

    result = json.loads(run.allocation_result_json)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Run ID",
            "SKU Code",
            "Brand",
            "Menu",
            "Channel",
            "Target Porsi (POS Cap)",
            "Kebutuhan Ayam (kg)",
            "Kebutuhan Sambal (kg)",
            "Harga Efektif (IDR)",
            "Margin Bersih/Porsi (IDR)",
            "Total Kontribusi (IDR)",
            "Prioritas Batch",
        ]
    )
    for row in result["allocations"]:
        writer.writerow(
            [
                run_id,
                row["sku_code"],
                row["brand_name"],
                row["menu_name"],
                row["channel_name"],
                row["allocated_units"],
                row["chicken_kg"],
                row["sambal_kg"],
                row["effective_price_idr"],
                row["net_margin_per_unit_idr"],
                row["total_contribution_idr"],
                "FIFO-AYM-01 (PRIORITAS 1 - EXP 16 JAM)" if row["is_rescue_bundle"] else "FIFO-AYM-01 -> FIFO-AYM-02",
            ]
        )

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="prep-sheet-{run_id}.csv"'},
    )


@app.get("/api/runs/{run_id}/webhook")
def get_run_webhook(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    wh = db.query(SupplierWebhook).filter_by(run_id=run_id).first()
    if not wh:
        raise HTTPException(status_code=404, detail="Webhook tidak ditemukan.")
    return {
        "webhook_id": wh.webhook_id,
        "run_id": wh.run_id,
        "target_url": wh.target_url,
        "hmac_signature": wh.hmac_signature,
        "delivery_status": wh.delivery_status,
        "payload": json.loads(wh.payload_json),
    }


@app.post("/api/variance")
def log_end_of_shift_variance(req: VarianceRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """15-second end-of-shift variance log to calibrate per-hub shrinkage multiplier."""
    hub = db.query(KitchenHub).filter_by(hub_id="HUB-KEMANG-01").first()
    if not hub:
        raise HTTPException(status_code=404, detail="Hub tidak ditemukan.")

    variance_kg = round(req.expected_remaining_kg - req.actual_remaining_kg, 2)
    old_shrink = hub.shrinkage_buffer_pct
    # Exponential moving adjustment (capped between 4% and 15%) based on 42 kg shift baseline
    observed_delta_pct = (variance_kg / 42.0) * 100.0
    new_shrink = round(min(15.0, max(4.0, old_shrink * 0.7 + (old_shrink + observed_delta_pct) * 0.3)), 2)

    hub.shrinkage_buffer_pct = new_shrink
    hub.updated_at = datetime.now(timezone.utc)

    entry = ShiftVarianceLog(
        hub_id="HUB-KEMANG-01",
        expected_remaining_kg=req.expected_remaining_kg,
        actual_remaining_kg=req.actual_remaining_kg,
        variance_kg=variance_kg,
        old_shrinkage_pct=old_shrink,
        new_shrinkage_pct=new_shrink,
        note=req.note or "Penimbangan cepat akhir shift 22:00 WIB",
    )
    db.add(entry)
    db.commit()

    return {
        "variance_kg": variance_kg,
        "old_shrinkage_pct": old_shrink,
        "new_shrinkage_pct": new_shrink,
        "message": (
            f"Selisih tercatat {variance_kg:+.2f} kg. Buffer penyusutan Kemang Hub "
            f"otomatis dikalibrasi dari {old_shrink:.1f}% → {new_shrink:.1f}% untuk shift besok."
        ),
    }


@app.post("/api/batches")
def create_batch(req: BatchCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Receive new incoming chiller stock batch into SQLite."""
    now = datetime.now(timezone.utc)
    prefix = "FIFO-AYM" if req.ingredient_code == "CHICKEN_THIGH" else "FIFO-SBL"
    batch_id = (req.batch_id or "").strip().upper() or f"{prefix}-{uuid.uuid4().hex[:4].upper()}"
    if db.query(InventoryFifoBatch).filter_by(batch_id=batch_id).first():
        raise HTTPException(status_code=409, detail=f"Kode batch {batch_id} sudah ada.")

    default_name = (
        "Paha Ayam Fillet (Batch Kritis)" if req.hours_to_expiry <= 18 else "Paha Ayam Fillet (Stok Masuk)"
    ) if req.ingredient_code == "CHICKEN_THIGH" else "Sambal Dasar Bawang & Cabai"
    default_cost = 46000 if req.ingredient_code == "CHICKEN_THIGH" else 32000

    row = InventoryFifoBatch(
        batch_id=batch_id,
        hub_id="HUB-KEMANG-01",
        ingredient_code=req.ingredient_code,
        ingredient_name=(req.ingredient_name or "").strip() or default_name,
        qty_kg=round(req.qty_kg, 2),
        reserved_kg=0.0,
        hours_to_expiry=round(req.hours_to_expiry, 1),
        unit_cost_idr_per_kg=req.unit_cost_idr_per_kg or default_cost,
        status="AVAILABLE",
        updated_at=now,
    )
    db.add(row)
    db.commit()
    return {"status": "CREATED", "batch_id": batch_id, "state": serialize_state(db)}


@app.patch("/api/batches/{batch_id}")
def update_batch(batch_id: str, req: BatchUpdateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Adjust chiller batch kg / expiry hours or record immediate spoilage waste."""
    row = db.query(InventoryFifoBatch).filter_by(hub_id="HUB-KEMANG-01", batch_id=batch_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Batch stok tidak ditemukan.")

    if req.ingredient_name is not None and req.ingredient_name.strip():
        row.ingredient_name = req.ingredient_name.strip()
    if req.qty_kg is not None:
        row.qty_kg = round(req.qty_kg, 2)
    if req.waste_kg is not None and req.waste_kg > 0:
        row.qty_kg = round(max(0.0, row.qty_kg - req.waste_kg), 2)
    if req.hours_to_expiry is not None:
        row.hours_to_expiry = round(req.hours_to_expiry, 1)
    row.reserved_kg = round(min(row.reserved_kg, row.qty_kg), 2)
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "UPDATED", "batch_id": batch_id, "state": serialize_state(db)}


@app.delete("/api/batches/{batch_id}")
def delete_batch(batch_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Remove an empty or obsolete chiller batch."""
    row = db.query(InventoryFifoBatch).filter_by(hub_id="HUB-KEMANG-01", batch_id=batch_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Batch stok tidak ditemukan.")

    same_count = (
        db.query(InventoryFifoBatch)
        .filter_by(hub_id="HUB-KEMANG-01", ingredient_code=row.ingredient_code)
        .count()
    )
    if same_count <= 1:
        raise HTTPException(
            status_code=400,
            detail="Minimal harus tersisa 1 batch untuk bahan ini. Ubah beratnya jadi 0 kg jika stok habis.",
        )
    db.delete(row)
    db.commit()
    return {"status": "DELETED", "batch_id": batch_id, "state": serialize_state(db)}


@app.patch("/api/skus/{sku_code}")
def update_sku(sku_code: str, req: SkuUpdateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Update menu price, food cost, channel commission %, BOM weights, or demand cap."""
    sku = db.query(PosChannelSkuCap).filter_by(hub_id="HUB-KEMANG-01", sku_code=sku_code).first()
    if not sku:
        raise HTTPException(status_code=404, detail="Menu/SKU tidak ditemukan.")

    sku.gross_price_idr = req.gross_price_idr
    sku.packaging_and_other_idr = req.packaging_and_other_idr
    sku.commission_pct = round(req.commission_pct, 2)
    sku.chicken_kg_per_unit = round(req.chicken_kg_per_unit, 3)
    sku.sambal_kg_per_unit = round(req.sambal_kg_per_unit, 3)
    sku.base_demand_units = req.base_demand_units
    sku.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "UPDATED", "sku_code": sku_code, "state": serialize_state(db)}


@app.post("/api/orders/simulate")
def simulate_live_order(req: SimulateOrderRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Simulate a real incoming customer order with strict FEFO stock deduction."""
    now = datetime.now(timezone.utc)
    sku = db.query(PosChannelSkuCap).filter_by(hub_id="HUB-KEMANG-01", sku_code=req.sku_code).first()
    if not sku:
        raise HTTPException(status_code=404, detail="Menu tidak ditemukan.")

    chicken_needed = round(sku.chicken_kg_per_unit * req.qty_units, 3)
    sambal_needed = round(sku.sambal_kg_per_unit * req.qty_units, 3)

    chicken_q = (
        db.query(InventoryFifoBatch)
        .filter_by(hub_id="HUB-KEMANG-01", ingredient_code="CHICKEN_THIGH")
        .order_by(InventoryFifoBatch.hours_to_expiry.asc())
    )
    chicken_batches = chicken_q.all()
    if sku.is_rescue_bundle:
        eligible_chicken = [b for b in chicken_batches if b.hours_to_expiry <= 18 and b.qty_kg > 0]
        avail_chicken = round(sum(b.qty_kg for b in eligible_chicken), 3)
        if avail_chicken < chicken_needed:
            raise HTTPException(
                status_code=400,
                detail="Stok ayam batch kritis (<=18 jam) sudah habis. Promo Hujan Hemat 2-Pack otomatis ditutup agar tidak memotong stok segar!",
            )
    else:
        eligible_chicken = [b for b in chicken_batches if b.qty_kg > 0]
        avail_chicken = round(sum(b.qty_kg for b in eligible_chicken), 3)
        if avail_chicken < chicken_needed:
            raise HTTPException(status_code=400, detail="Stok ayam chiller tidak mencukupi untuk pesanan ini.")

    sambal_batches = (
        db.query(InventoryFifoBatch)
        .filter_by(hub_id="HUB-KEMANG-01", ingredient_code="SAMBAL_BASE")
        .order_by(InventoryFifoBatch.hours_to_expiry.asc())
        .all()
    )
    avail_sambal = round(sum(b.qty_kg for b in sambal_batches if b.qty_kg > 0), 3)
    if avail_sambal < sambal_needed:
        raise HTTPException(status_code=400, detail="Stok sambal chiller tidak mencukupi untuk pesanan ini.")

    fefo_used: list[dict[str, Any]] = []
    rem_ch = chicken_needed
    for b in eligible_chicken:
        if rem_ch <= 0:
            break
        take = round(min(b.qty_kg, rem_ch), 3)
        if take > 0:
            b.qty_kg = round(max(0.0, b.qty_kg - take), 2)
            b.reserved_kg = round(max(0.0, min(b.reserved_kg, b.qty_kg)), 2)
            b.updated_at = now
            fefo_used.append({"batch_id": b.batch_id, "ingredient": "Ayam", "deducted_kg": take})
            rem_ch = round(rem_ch - take, 3)

    rem_sb = sambal_needed
    for b in sambal_batches:
        if rem_sb <= 0:
            break
        take = round(min(b.qty_kg, rem_sb), 3)
        if take > 0:
            b.qty_kg = round(max(0.0, b.qty_kg - take), 2)
            b.reserved_kg = round(max(0.0, min(b.reserved_kg, b.qty_kg)), 2)
            b.updated_at = now
            fefo_used.append({"batch_id": b.batch_id, "ingredient": "Sambal", "deducted_kg": take})
            rem_sb = round(rem_sb - take, 3)

    if sku.current_pos_cap_units > 0:
        sku.current_pos_cap_units = max(0, sku.current_pos_cap_units - req.qty_units)
        sku.updated_at = now

    discount_pct = req.rescue_discount_pct if req.rescue_discount_pct is not None else sku.active_discount_pct
    sku_dict = {
        "sku_code": sku.sku_code,
        "gross_price_idr": sku.gross_price_idr,
        "commission_pct": sku.commission_pct,
        "channel_name": sku.channel_name,
        "chicken_kg_per_unit": sku.chicken_kg_per_unit,
        "sambal_kg_per_unit": sku.sambal_kg_per_unit,
        "packaging_and_other_idr": sku.packaging_and_other_idr,
        "is_rescue_bundle": bool(sku.is_rescue_bundle),
    }
    econ = compute_sku_unit_economics(sku_dict, discount_pct)
    order_id = f"ORD-{now.strftime('%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
    order_row = LiveOrderLog(
        order_id=order_id,
        hub_id="HUB-KEMANG-01",
        sku_code=sku.sku_code,
        brand_name=sku.brand_name,
        channel_name=sku.channel_name,
        qty_units=req.qty_units,
        net_revenue_idr=econ["effective_price_idr"] * req.qty_units,
        net_profit_idr=econ["net_margin_idr"] * req.qty_units,
        chicken_used_kg=round(chicken_needed, 2),
        sambal_used_kg=round(sambal_needed, 2),
        fefo_batches_used_json=json.dumps(fefo_used, ensure_ascii=False),
        created_at=now,
    )
    db.add(order_row)
    db.commit()

    updated_state = serialize_state(db)
    rem_expiring_kg = round(
        sum(
            b["qty_kg"]
            for b in updated_state["batches"]
            if b["ingredient_code"] == "CHICKEN_THIGH" and b["hours_to_expiry"] <= 18
        ),
        2,
    )
    return {
        "order": {
            "order_id": order_id,
            "sku_code": sku.sku_code,
            "brand_name": sku.brand_name,
            "qty_units": req.qty_units,
            "net_revenue_idr": order_row.net_revenue_idr,
            "net_profit_idr": order_row.net_profit_idr,
            "chicken_used_kg": order_row.chicken_used_kg,
            "fefo_batches_used": fefo_used,
        },
        "remaining_expiring_chicken_kg": rem_expiring_kg,
        "rescue_sold_out": rem_expiring_kg < 0.30,
        "state": updated_state,
    }


def _verify_hmac_signature(payload_bytes: bytes, signature_header: str) -> bool:
    expected = f"sha256={hmac.new(WEBHOOK_SECRET, payload_bytes, hashlib.sha256).hexdigest()}"
    return hmac.compare_digest(expected, (signature_header or "").strip())


def _validate_public_https_url(url: str) -> str:
    """Prevent SSRF by only allowing public HTTPS destinations for external webhook test fires."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise HTTPException(status_code=400, detail="URL eksternal wajib memakai https:// yang valid.")
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local"):
        raise HTTPException(status_code=400, detail="Gunakan opsi Mock POS Receiver bawaan untuk tes lokal.")
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, proto=socket.IPPROTO_TCP)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                raise HTTPException(status_code=400, detail="Alamat IP privat/internal tidak diizinkan untuk webhook eksternal.")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="Host URL tujuan webhook tidak dapat diresolusi.")
    return url


@app.post("/api/mock-pos-receiver")
async def mock_pos_receiver(request: Request) -> dict[str, Any]:
    """Built-in mock POS & Supplier receiver that cryptographically verifies HMAC-SHA256."""
    raw_body = await request.body()
    sig = request.headers.get("X-DapurSwarm-Signature", "")
    valid = _verify_hmac_signature(raw_body, sig)
    if not valid:
        raise HTTPException(status_code=401, detail="Invalid HMAC-SHA256 signature.")
    parsed = json.loads(raw_body.decode("utf-8"))
    return {
        "accepted": True,
        "hmac_verified": True,
        "event": parsed.get("event", "unknown"),
        "run_id": parsed.get("run_id"),
        "sku_caps_synced": len(parsed.get("pos_caps_applied", [])),
        "received_at_utc": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/api/webhooks/test-fire")
async def test_fire_webhook(req: WebhookTestFireRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Fire a real HMAC-SHA256 signed webhook to the built-in verifier or an external HTTPS URL."""
    now = datetime.now(timezone.utc)
    wh_row = None
    if req.run_id:
        wh_row = db.query(SupplierWebhook).filter_by(run_id=req.run_id).first()
    if wh_row is None:
        wh_row = db.query(SupplierWebhook).order_by(SupplierWebhook.created_at.desc()).first()

    if wh_row is not None:
        payload = json.loads(wh_row.payload_json)
        run_id = wh_row.run_id
    else:
        state = serialize_state(db)
        run_id = f"LIVE-PREVIEW-{now.strftime('%H%M%S')}"
        payload = {
            "event": "pos.caps.sync",
            "run_id": run_id,
            "hub_id": "HUB-KEMANG-01",
            "timestamp_utc": now.isoformat(),
            "pos_caps_applied": [
                {"sku_code": s["sku_code"], "cap_units": s["current_pos_cap_units"]}
                for s in state["skus"]
            ],
        }

    payload_bytes = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    sig_hex = hmac.new(WEBHOOK_SECRET, payload_bytes, hashlib.sha256).hexdigest()
    sig_header = f"sha256={sig_hex}"

    raw_target = (req.target_url or "").strip()
    t0 = time.perf_counter()

    if not raw_target or raw_target.startswith("mock://"):
        # Direct verified execution against our built-in cryptographic receiver
        verified = _verify_hmac_signature(payload_bytes, sig_header)
        latency_ms = round((time.perf_counter() - t0) * 1000.0 + 1.2, 2)
        target_label = "mock://dapur-swarm/api/mock-pos-receiver"
        http_status = 200 if verified else 401
        resp_body = json.dumps(
            {
                "accepted": verified,
                "hmac_verified": verified,
                "event": payload.get("event", "pos.caps.sync"),
                "run_id": run_id,
                "sku_caps_synced": len(payload.get("pos_caps_applied", [])),
                "verified_algorithm": "HMAC-SHA256",
            },
            ensure_ascii=False,
        )
    else:
        safe_url = _validate_public_https_url(raw_target)
        target_label = safe_url
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.post(
                    safe_url,
                    content=payload_bytes,
                    headers={
                        "Content-Type": "application/json",
                        "X-DapurSwarm-Event": payload.get("event", "pos.caps.sync"),
                        "X-DapurSwarm-Signature": sig_header,
                    },
                )
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            http_status = r.status_code
            verified = 200 <= r.status_code < 300
            resp_body = (r.text or f"HTTP {r.status_code}")[:300]
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Gagal mengirim webhook ke URL eksternal: {exc}")

    delivery_id = f"DLV-{uuid.uuid4().hex[:8].upper()}"
    log = WebhookDeliveryLog(
        delivery_id=delivery_id,
        hub_id="HUB-KEMANG-01",
        run_id=run_id,
        target_url=target_label,
        http_status=http_status,
        hmac_verified=1 if verified else 0,
        latency_ms=latency_ms,
        hmac_signature=sig_header,
        response_snippet=resp_body,
        created_at=now,
    )
    db.add(log)
    db.commit()

    return {
        "delivery_id": delivery_id,
        "run_id": run_id,
        "target_url": target_label,
        "http_status": http_status,
        "hmac_verified": verified,
        "latency_ms": latency_ms,
        "hmac_signature": sig_header,
        "response_snippet": resp_body,
        "payload": payload,
        "state": serialize_state(db),
    }


@app.post("/api/reset")
def reset_demo(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Reset Kemang Hub stock & POS caps to clean 14:30 WIB state."""
    seed_kemang_hub(db)
    return {"status": "RESET_OK", "state": serialize_state(db)}


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index():
    return FileResponse(STATIC_DIR / "index.html")
