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
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents import (
    PRESET_SCENARIOS,
    get_gemini_status,
    parse_shift_note_to_constraints,
    run_bounded_negotiation,
)
from app.database import (
    InventoryFifoBatch,
    KitchenHub,
    PosChannelSkuCap,
    SessionLocal,
    ShiftNegotiationLog,
    ShiftVarianceLog,
    SupplierWebhook,
    init_db,
    seed_kemang_hub,
    serialize_state,
)
from app.lp_engine import OptimizationParams, solve_shift_allocation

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
    """Stream parsed constraints + 3 bounded negotiation rounds over SSE."""
    state = serialize_state(db)
    hub = state["hub"]

    parsed = parse_shift_note_to_constraints(
        shift_note=req.shift_note,
        weather_condition=req.weather_condition,
        default_rain_drop_pct=req.rain_courier_drop_pct,
        hub_fryer_max=hub["fryer_max_orders_per_hr"],
        hub_shrinkage_pct=hub["shrinkage_buffer_pct"],
    )
    rounds = run_bounded_negotiation(
        batches=state["batches"],
        skus=state["skus"],
        parsed=parsed,
        shift_hours=hub["shift_hours"],
        shift_note=req.shift_note,
    )

    async def event_generator():
        yield f"event: parsed\ndata: {json.dumps(parsed, ensure_ascii=False)}\n\n"
        await asyncio.sleep(0.55)

        for r in rounds:
            yield f"event: round\ndata: {json.dumps(r, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0.85)

        final_round = rounds[-1]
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


@app.post("/api/reset")
def reset_demo(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Reset Kemang Hub stock & POS caps to clean 14:30 WIB state (keeps logs optionally or resets)."""
    seed_kemang_hub(db)
    return {"status": "RESET_OK", "state": serialize_state(db)}


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index():
    return FileResponse(STATIC_DIR / "index.html")
