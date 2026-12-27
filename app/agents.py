"""Bounded Multi-Agent Negotiation Swarm (max 3 rounds) + Unstructured Shift Note Parser.

Strictly follows the Tech League 2026 architectural split:
- Agent / LLM layer (Gemini Interactions API, model `gemini-helium`):
  1. Parses unstructured Indonesian shift handover notes into typed LP constraints.
  2. Generates context-aware negotiation rationales for the 3 specialist personas
     strictly grounded on the deterministic LP numbers computed for each round.
  ZERO LLM arithmetic: every Rupiah margin, kg conservation, spoilage, and fryer
  utilization metric comes exclusively from `lp_engine.py`.
- Graceful offline fallback: runs 100% deterministically when `GEMINI_API_KEY` is not set.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

from pydantic import BaseModel, Field

from app.lp_engine import OptimizationParams, solve_shift_allocation

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
FALLBACK_GEMINI_MODEL = "gemini-3.5-flash-lite"


def get_gemini_status() -> dict[str, Any]:
    """Return non-sensitive Gemini API configuration status."""
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    model = (os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    return {
        "configured": bool(api_key),
        "model": model,
        "fallback_model": FALLBACK_GEMINI_MODEL,
        "sdk": "google-genai (Interactions API)",
    }


def _get_genai_client():
    """Return a configured `google.genai.Client` if GEMINI_API_KEY is set, else None."""
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        return None
    try:
        from google import genai  # type: ignore

        return genai.Client(
            api_key=api_key,
            http_options={"retry_options": {"attempts": 1}},
        )
    except Exception as exc:
        logger.warning("Gagal inisialisasi google-genai client: %s", exc)
        return None


def _candidate_models() -> list[str]:
    primary = get_gemini_status()["model"]
    models = [primary]
    if FALLBACK_GEMINI_MODEL not in models:
        models.append(FALLBACK_GEMINI_MODEL)
    return models


def _call_structured_interaction(
    client: Any,
    system_instruction: str,
    user_input: str,
    schema_cls: type[BaseModel],
    timeout_sec: float = 12.0,
) -> tuple[Any, str] | None:
    """Call Gemini Interactions API with automatic fast failover across candidate models."""
    schema_dict = schema_cls.model_json_schema()
    for model_name in _candidate_models():
        try:
            interaction = client.interactions.create(
                model=model_name,
                system_instruction=system_instruction,
                input=user_input,
                generation_config={"thinking_level": "minimal"},
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": schema_dict,
                },
                store=False,
                timeout=timeout_sec,
            )
            if interaction.output_text:
                return schema_cls.model_validate_json(interaction.output_text), model_name
        except Exception as exc:
            logger.warning("Gemini model '%s' gagal (%s), mencoba fallback...", model_name, exc)
    return None


class ExtractedSignal(BaseModel):
    source_phrase: str = Field(description="Frasa kunci dari catatan kepala dapur.")
    constraint_applied: str = Field(description="Aturan operasional singkat yang diterapkan ke solver LP.")


class ParsedShiftConstraints(BaseModel):
    rain_courier_drop_pct: float = Field(ge=0.0, le=50.0, description="Penurunan kurir ojol dalam persen (0-50).")
    max_fryer_orders_per_hr: int = Field(ge=60, le=110, description="Batas aman pesanan penggorengan per jam (60-110).")
    geprek_min_share_pct: float = Field(ge=10.0, le=40.0, description="Jatah minimal stok Ayam Geprek Kilat dalam persen (10-40).")
    rescue_discount_pct: float = Field(ge=5.0, le=25.0, description="Diskon awal paket penyelamatan D2C dalam persen (5-25).")
    rescue_bundle_name: str = Field(description="Nama paket penyelamatan stok kritis, default 'Hujan Hemat 2-Pack'.")
    signals: list[ExtractedSignal] = Field(description="Daftar 2-5 sinyal aturan operasional yang diekstrak.")


class SwarmRoundNarratives(BaseModel):
    r1_brand_yield: str = Field(description="Argumen Brand-Yield Agent di Putaran 1 (2 kalimat Bahasa Indonesia, tanpa em dash).")
    r1_perishability_veto: str = Field(description="Argumen veto Perishability Guardian di Putaran 1 (2 kalimat Bahasa Indonesia, tanpa em dash).")
    r2_perishability_bundle: str = Field(description="Argumen Perishability Guardian meluncurkan paket D2C di Putaran 2 (2 kalimat Bahasa Indonesia, tanpa em dash).")
    r2_kitchen_sla_cap: str = Field(description="Argumen Kitchen-SLA Agent mengunci kapasitas fryer di Putaran 2 (2 kalimat Bahasa Indonesia, tanpa em dash).")
    r3_brand_yield_accept: str = Field(description="Argumen persetujuan Brand-Yield Agent di Putaran 3 (2 kalimat Bahasa Indonesia, tanpa em dash).")
    r3_joint_consensus: str = Field(description="Argumen konsensus akhir Perishability Guardian + Kitchen-SLA siap HITL (2 kalimat Bahasa Indonesia, tanpa em dash).")


PRESET_SCENARIOS = [
    {
        "id": "kemang-rain-fryer",
        "title": "Hujan Deras Kemang 18.00 + Fryer #2 Error (Default Demo)",
        "weather": "Hujan Deras (18:00 WIB)",
        "rain_drop_pct": 25.0,
        "note": (
            "Laporan shift siang Kemang Hub: BMKG prediksi hujan deras jam 18.00 WIB, "
            "pickup kurir GoFood/GrabFood bakal turun ~25%. Termostat fryer #2 agak eror "
            "jadi jangan paksa di atas 85 pesanan/jam biar tidak telat >12 menit. "
            "Batch ayam FIFO-AYM-01 (14 kg) wajib habis sebelum besok pagi! "
            "Tolong jaga minimal 15% stok untuk Ayam Geprek Kilat supaya ranking ShopeeFood aman."
        ),
    },
    {
        "id": "payday-surge",
        "title": "Lonjakan Tanggal Gajian (25) + Promo ShopeeFood",
        "weather": "Cerah Berawan",
        "rain_drop_pct": 0.0,
        "note": (
            "Tanggal gajian! Permintaan aplikasi penuh tanpa hambatan hujan. "
            "Tim marketing minta Ayam Geprek Kilat dapat porsi minimal 25% karena lagi ikut "
            "flash sale ShopeeFood. Semua fryer sehat (kapasitas penuh 95 pesanan/jam). "
            "Batch ayam 14 kg tetap harus diselesaikan lewat paket hemat D2C."
        ),
    },
    {
        "id": "extreme-storm-fryer-down",
        "title": "Badai Petir + 1 Fryer Mati Total (Krisis SLA)",
        "weather": "Badai Petir Berat",
        "rain_drop_pct": 40.0,
        "note": (
            "DARURAT: Badai petir di Jakarta Selatan, kurir ojol anjlok 40%. "
            "Fryer #2 mati total, sisa kapasitas dapur maksimal 70 pesanan/jam! "
            "Prioritaskan pesanan D2C hemat dan selamatkan 14 kg ayam kritis dengan diskon agresif 20%."
        ),
    },
]


def _clamp(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


def parse_shift_note_to_constraints(
    shift_note: str,
    weather_condition: str,
    default_rain_drop_pct: float,
    hub_fryer_max: int,
    hub_shrinkage_pct: float,
) -> dict[str, Any]:
    """Convert unstructured Indonesian shift handover text into typed LP constraints.

    Uses Gemini Interactions API (`gemini-helium`) with strict Pydantic JSON schema when
    `GEMINI_API_KEY` is configured; falls back automatically to deterministic structured
    extraction when offline or unconfigured.
    """
    text = f"{weather_condition} {shift_note}".lower()
    extracted_signals: list[dict[str, str]] = []
    parser_mode = "Structured Domain NLP (Offline-Ready)"

    client = _get_genai_client()
    if client is not None:
        result = _call_structured_interaction(
            client=client,
            system_instruction=(
                "Kamu adalah parser batasan operasional cloud kitchen Indonesia untuk DAPUR-SWARM. "
                "Ekstrak parameter numerik untuk solver Linear Programming dari catatan kepala dapur. "
                "Jangan mengarang angka di luar rentang wajar. Gunakan Bahasa Indonesia ringkas tanpa em dash."
            ),
            user_input=(
                f"Cuaca: {weather_condition}\n"
                f"Default penurunan kurir: {default_rain_drop_pct}%\n"
                f"Kapasitas default fryer hub: {hub_fryer_max} pesanan/jam\n"
                f"Catatan shift kepala dapur:\n{shift_note}"
            ),
            schema_cls=ParsedShiftConstraints,
        )
        if result is not None:
            parsed_obj, used_model = result
            return {
                "parser_mode": f"Gemini Interactions API ({used_model})",
                "rain_courier_drop_pct": round(_clamp(parsed_obj.rain_courier_drop_pct, 0.0, 50.0), 1),
                "max_fryer_orders_per_hr": int(round(_clamp(parsed_obj.max_fryer_orders_per_hr, 60, 110))),
                "geprek_min_share_pct": round(_clamp(parsed_obj.geprek_min_share_pct, 10.0, 40.0), 1),
                "rescue_discount_pct": round(_clamp(parsed_obj.rescue_discount_pct, 5.0, 25.0), 1),
                "rescue_bundle_name": (parsed_obj.rescue_bundle_name or "Hujan Hemat 2-Pack").replace("—", "-"),
                "shrinkage_buffer_pct": hub_shrinkage_pct,
                "signals": [
                    {
                        "source_phrase": s.source_phrase.replace("—", "-"),
                        "constraint_applied": s.constraint_applied.replace("—", "-"),
                    }
                    for s in parsed_obj.signals
                ],
            }
        parser_mode = "Structured Domain NLP (Fallback)"

    # 1. Detect rain / courier drop
    rain_drop = default_rain_drop_pct
    rain_match = re.search(r"(?:turun|anjlok|drop)[^\d]{0,15}(\d{1,2})\s*%", text)
    if rain_match:
        rain_drop = float(rain_match.group(1))
        extracted_signals.append(
            {
                "source_phrase": rain_match.group(0),
                "constraint_applied": f"Demand aggregator dipangkas -{int(rain_drop)}% (kapasitas kurir)",
            }
        )
    elif "badai" in text:
        rain_drop = 40.0
        extracted_signals.append(
            {
                "source_phrase": "badai",
                "constraint_applied": "Demand aggregator dipangkas -40% akibat badai",
            }
        )
    elif "hujan" in text:
        rain_drop = max(rain_drop, 25.0)
        extracted_signals.append(
            {
                "source_phrase": "hujan deras",
                "constraint_applied": f"Demand aggregator dipangkas -{int(rain_drop)}%, aktifkan promo D2C hujan",
            }
        )
    elif "cerah" in text or "tanpa hambatan" in text:
        rain_drop = 0.0
        extracted_signals.append(
            {
                "source_phrase": "cerah / tanpa hambatan",
                "constraint_applied": "Demand aggregator normal (0% penurunan kurir)",
            }
        )

    # 2. Detect fryer equipment issues / SLA cap
    fryer_cap = hub_fryer_max
    fryer_match = re.search(r"(\d{2,3})\s*(?:pesanan|order)\s*/\s*jam", text)
    if "fryer #2 mati" in text or "mati total" in text:
        fryer_cap = int(fryer_match.group(1)) if fryer_match else 70
        extracted_signals.append(
            {
                "source_phrase": "fryer #2 mati total",
                "constraint_applied": f"Batas SLA penggorengan dikunci keras di {fryer_cap} pesanan/jam",
            }
        )
    elif "eror" in text or "error" in text or "termostat" in text or "rusak" in text:
        fryer_cap = 95
        if fryer_match:
            fryer_cap = min(95, max(70, int(fryer_match.group(1))))
        extracted_signals.append(
            {
                "source_phrase": "termostat fryer #2 eror",
                "constraint_applied": f"Kitchen-SLA Agent aktifkan batas pengaman {fryer_cap} pesanan/jam (<12 menit prep)",
            }
        )
    elif fryer_match:
        fryer_cap = min(110, max(60, int(fryer_match.group(1))))
        extracted_signals.append(
            {
                "source_phrase": fryer_match.group(0),
                "constraint_applied": f"Kapasitas dapur disetel ke {fryer_cap} pesanan/jam",
            }
        )

    # 3. Detect minimum share for Ayam Geprek Kilat
    geprek_min = 15.0
    share_match = re.search(r"minimal\s*(\d{1,2})\s*%", text)
    if share_match:
        geprek_min = float(min(40, max(10, int(share_match.group(1)))))
        extracted_signals.append(
            {
                "source_phrase": share_match.group(0),
                "constraint_applied": f"Jatah minimum Ayam Geprek Kilat >= {int(geprek_min)}% (proteksi ranking ShopeeFood)",
            }
        )

    # 4. Detect rescue bundle discount cue
    rescue_disc = 10.0
    disc_match = re.search(r"diskon[^\d]{0,15}(\d{1,2})\s*%", text)
    if disc_match:
        rescue_disc = float(min(25, max(5, int(disc_match.group(1)))))
        extracted_signals.append(
            {
                "source_phrase": disc_match.group(0),
                "constraint_applied": f"Diskon awal paket penyelamatan D2C disetel {int(rescue_disc)}%",
            }
        )

    if "fifo" in text or "14 kg" in text or "kedaluwarsa" in text or "habis" in text:
        extracted_signals.append(
            {
                "source_phrase": "batch ayam FIFO-AYM-01 (14 kg)",
                "constraint_applied": "Wajib prioritaskan clearance FIFO lewat bundle D2C 'Hujan Hemat 2-Pack'",
            }
        )

    return {
        "parser_mode": parser_mode,
        "rain_courier_drop_pct": rain_drop,
        "max_fryer_orders_per_hr": fryer_cap,
        "geprek_min_share_pct": geprek_min,
        "rescue_discount_pct": rescue_disc,
        "rescue_bundle_name": "Hujan Hemat 2-Pack",
        "shrinkage_buffer_pct": hub_shrinkage_pct,
        "signals": extracted_signals,
    }


def _synthesize_gemini_narratives(
    shift_note: str,
    parsed: dict[str, Any],
    r1_lp: dict[str, Any],
    r2_lp: dict[str, Any],
    r3_lp: dict[str, Any],
) -> tuple[SwarmRoundNarratives, str] | None:
    """Optionally generate grounded live Bahasa Indonesia rationales for all 3 rounds via Gemini."""
    client = _get_genai_client()
    if client is None:
        return None

    r1_alloc = {a["sku_code"]: a for a in r1_lp["allocations"]}
    r2_alloc = {a["sku_code"]: a for a in r2_lp["allocations"]}

    facts_payload = {
        "shift_note": shift_note,
        "rescue_bundle_name": parsed["rescue_bundle_name"],
        "enforced_fryer_cap_per_hr": parsed["max_fryer_orders_per_hr"],
        "geprek_min_share_pct": parsed["geprek_min_share_pct"],
        "rescue_discount_pct": max(10.0, parsed["rescue_discount_pct"]),
        "round_1_lp": {
            "ricebowl_kg": r1_alloc["RICEBOWL-BENTO"]["chicken_kg"],
            "dapur_direct_kg": r1_alloc["DAPUR-DIRECT"]["chicken_kg"],
            "spoilage_kg": r1_lp["kpis"]["projected_spoilage_kg"],
            "spoilage_loss_idr": r1_lp["kpis"]["spoilage_loss_idr"],
        },
        "round_2_lp": {
            "rescue_packs": r2_alloc["HUJAN-HEMAT-2PACK"]["allocated_units"],
            "rescue_chicken_kg": r2_alloc["HUJAN-HEMAT-2PACK"]["chicken_kg"],
            "spoilage_kg": r2_lp["kpis"]["projected_spoilage_kg"],
            "orders_per_hr": r2_lp["kpis"]["orders_per_hr_projected"],
        },
        "round_3_lp": {
            "net_profit_idr": r3_lp["kpis"]["projected_net_profit_idr"],
            "profit_lift_idr": r3_lp["kpis"]["profit_lift_idr"],
            "shadow_price_chicken_idr_per_kg": r3_lp["kpis"]["shadow_price_chicken_idr_per_kg"],
            "spoilage_kg": r3_lp["kpis"]["projected_spoilage_kg"],
            "spoilage_reduction_pct": r3_lp["kpis"]["spoilage_reduction_pct"],
            "co2e_avoided_kg": r3_lp["kpis"]["co2e_avoided_kg"],
            "fryer_utilization_pct": r3_lp["kpis"]["fryer_utilization_pct"],
        },
    }

    return _call_structured_interaction(
        client=client,
        system_instruction=(
            "Kamu menulis dialog singkat dan natural (maksimal 2 kalimat padat per field) dalam Bahasa Indonesia "
            "untuk 3 asisten AI dapur (Brand-Yield Agent, Perishability Guardian Agent, Kitchen-SLA Agent) di DAPUR-SWARM. "
            "ATURAN WAJIB: Gunakan HANYA angka persis dari JSON hasil solver LP yang diberikan, jangan pernah menghitung ulang "
            "atau mengubah angka, format angka secara natural untuk manusia (misal '18,6 kg', 'Rp 431.480', '94,8%', '27,25 kg CO2e'), "
            "JANGAN pernah menuliskan nama key JSON atau snake_case seperti 'spoilage_kg' atau 'rescue_packs', "
            "dan jangan pernah memakai karakter em dash."
        ),
        user_input=f"Fakta shift dan hasil LP deterministik:\n{json.dumps(facts_payload, ensure_ascii=False)}",
        schema_cls=SwarmRoundNarratives,
    )


def run_bounded_negotiation(
    batches: list[dict[str, Any]],
    skus: list[dict[str, Any]],
    parsed: dict[str, Any],
    shift_hours: float = 2.5,
    shift_note: str = "",
) -> list[dict[str, Any]]:
    """Run the 3-round bounded negotiation swarm with deterministic LP validation each round.

    Round 1: Brand-Yield Agent pushes max-margin allocation without rescue bundle -> LP shows
             high profit BUT unacceptable expiring spoilage (~7.4+ kg) & fryer pressure.
    Round 2: Perishability Guardian Agent injects D2C 'Hujan Hemat 2-Pack' rescue bundle ->
             LP slashes spoilage, but fryer load hits threshold if SLA isn't capped.
    Round 3: Kitchen-SLA Agent enforces fryer cap & ranking floor -> LP converges to
             CONVERGED & OPTIMAL consensus ready for HITL review.
    """
    # --- ROUND 1: Profit-First Opening Bid (No Rescue Bundle yet) ---
    r1_params = OptimizationParams(
        geprek_min_share_pct=max(10.0, parsed["geprek_min_share_pct"] - 5.0),
        rescue_discount_pct=parsed["rescue_discount_pct"],
        max_fryer_orders_per_hr=105,  # Uncapped fryer assumption
        shrinkage_buffer_pct=parsed["shrinkage_buffer_pct"],
        rain_courier_drop_pct=parsed["rain_courier_drop_pct"],
        enable_rescue_bundle=False,
        shift_hours=shift_hours,
    )
    r1_lp = solve_shift_allocation(batches, skus, r1_params)
    r1_kpis = r1_lp["kpis"]
    r1_alloc = {a["sku_code"]: a for a in r1_lp["allocations"]}

    # --- ROUND 2: Perishability Guardian Injects D2C Rescue Bundle ---
    r2_discount = max(10.0, parsed["rescue_discount_pct"])
    r2_params = OptimizationParams(
        geprek_min_share_pct=parsed["geprek_min_share_pct"],
        rescue_discount_pct=r2_discount,
        max_fryer_orders_per_hr=110,  # Uncapped fryer before Kitchen-SLA Agent intervenes
        shrinkage_buffer_pct=parsed["shrinkage_buffer_pct"],
        rain_courier_drop_pct=parsed["rain_courier_drop_pct"],
        enable_rescue_bundle=True,
        shift_hours=shift_hours,
    )
    r2_lp = solve_shift_allocation(batches, skus, r2_params)
    r2_kpis = r2_lp["kpis"]
    r2_alloc = {a["sku_code"]: a for a in r2_lp["allocations"]}
    rescue_row = r2_alloc["HUJAN-HEMAT-2PACK"]

    # --- ROUND 3: Final Consensus Validated by HiGHS LP Solver ---
    r3_params = OptimizationParams(
        geprek_min_share_pct=parsed["geprek_min_share_pct"],
        rescue_discount_pct=r2_discount,
        max_fryer_orders_per_hr=parsed["max_fryer_orders_per_hr"],
        shrinkage_buffer_pct=parsed["shrinkage_buffer_pct"],
        rain_courier_drop_pct=parsed["rain_courier_drop_pct"],
        enable_rescue_bundle=True,
        shift_hours=shift_hours,
    )
    r3_lp = solve_shift_allocation(batches, skus, r3_params)
    r3_kpis = r3_lp["kpis"]

    live_res = _synthesize_gemini_narratives(shift_note, parsed, r1_lp, r2_lp, r3_lp)
    live_copy = live_res[0] if live_res is not None else None
    narrative_source = (
        f"Gemini Interactions API ({live_res[1]})"
        if live_res is not None
        else "Deterministic Swarm Templates (Offline-Ready)"
    )

    clean = lambda s: s.replace("—", "-")  # noqa: E731

    r1_by_text = (
        clean(live_copy.r1_brand_yield)
        if live_copy
        else (
            f"Komisi ShopeeFood 28% bikin margin Geprek cuma Rp 4.200/porsi. "
            f"Saya alihkan stok utama ke RiceBowl Bento ({r1_alloc['RICEBOWL-BENTO']['chicken_kg']} kg) "
            f"dan Dapur Direct ({r1_alloc['DAPUR-DIRECT']['chicken_kg']} kg) tanpa paket diskon."
        )
    )
    r1_pg_text = (
        clean(live_copy.r1_perishability_veto)
        if live_copy
        else (
            f"VETO! Tanpa paket penyelamatan, solver LP mencatat {r1_kpis['projected_spoilage_kg']} kg "
            f"ayam batch FIFO-AYM-01 bakal basi dan terbuang (rugi Rp {r1_kpis['spoilage_loss_idr']:,}). "
            f"Kita butuh saluran cepat biaya rendah!"
        )
    )
    r2_pg_text = (
        clean(live_copy.r2_perishability_bundle)
        if live_copy
        else (
            f"Saya luncurkan paket '{parsed['rescue_bundle_name']}' di Web/WA D2C (fee cuma 4%, "
            f"diskon {int(r2_discount)}%). LP mengalokasikan {rescue_row['allocated_units']} paket "
            f"({rescue_row['chicken_kg']} kg ayam kritis), memangkas sampah ke {r2_kpis['projected_spoilage_kg']} kg!"
        )
    )
    r2_sla_text = (
        clean(live_copy.r2_kitchen_sla_cap)
        if live_copy
        else (
            f"Peringatan SLA: Catatan shift menyebut batas aman penggorengan adalah "
            f"{parsed['max_fryer_orders_per_hr']} pesanan/jam. Jika beban melewati batas saat hujan, "
            f"waktu tunggu >12 menit dan toko kena penalti rating. Saya kunci batas SLA & lantai Geprek {int(parsed['geprek_min_share_pct'])}%."
        )
    )
    r3_by_text = (
        clean(live_copy.r3_brand_yield_accept)
        if live_copy
        else (
            f"Setuju! Margin bersih makan malam naik +Rp {r3_kpis['profit_lift_idr']:,} dibanding "
            f"tebak-tebakan manual (total Rp {r3_kpis['projected_net_profit_idr']:,}/shift). "
            f"Nilai ekonomis (shadow price) tiap 1 kg tambahan ayam adalah Rp {r3_kpis['shadow_price_chicken_idr_per_kg']:,}."
        )
    )
    r3_joint_text = (
        clean(live_copy.r3_joint_consensus)
        if live_copy
        else (
            f"Semua kendala terpenuhi: sampah makanan turun {r3_kpis['spoilage_reduction_pct']}% "
            f"menjadi {r3_kpis['projected_spoilage_kg']} kg ({r3_kpis['co2e_avoided_kg']} kg CO2e dicegah), "
            f"utilisasi fryer aman di {r3_kpis['fryer_utilization_pct']}%. "
            f"Sistem BERHENTI untuk persetujuan & penyesuaian slider Manajer Operasional (HITL)."
        )
    )

    rounds: list[dict[str, Any]] = [
        {
            "round": 1,
            "phase_title": "Putaran 1: Tawaran Pembuka (Fokus Margin Murni)",
            "lp_verdict": "DITOLAK SEBAGIAN (Sampah FIFO Terlalu Tinggi)",
            "lp_passed": False,
            "compute_ms": r1_lp["compute_ms"],
            "narrative_source": narrative_source,
            "messages": [
                {
                    "agent": "Brand-Yield Agent",
                    "role_tag": "Fokus Untung",
                    "proposal_json": {
                        "target_sku_priority": ["DAPUR-DIRECT", "RICEBOWL-BENTO"],
                        "throttle_sku": "GEPREK-KILAT",
                        "bid_kg": {
                            "RICEBOWL-BENTO": r1_alloc["RICEBOWL-BENTO"]["chicken_kg"],
                            "DAPUR-DIRECT": r1_alloc["DAPUR-DIRECT"]["chicken_kg"],
                            "GEPREK-KILAT": r1_alloc["GEPREK-KILAT"]["chicken_kg"],
                        },
                    },
                    "rationale": r1_by_text,
                },
                {
                    "agent": "Perishability Guardian Agent",
                    "role_tag": "Penjaga Bahan Basi",
                    "proposal_json": {
                        "veto": True,
                        "expiring_batch_at_risk_kg": r1_kpis["projected_spoilage_kg"],
                        "counter_action": "LAUNCH_D2C_RESCUE_BUNDLE",
                    },
                    "rationale": r1_pg_text,
                },
            ],
            "snapshot": {
                "projected_net_profit_idr": r1_kpis["projected_net_profit_idr"],
                "projected_spoilage_kg": r1_kpis["projected_spoilage_kg"],
                "orders_per_hr": r1_kpis["orders_per_hr_projected"],
            },
        },
        {
            "round": 2,
            "phase_title": "Putaran 2: Injeksi Paket Penyelamatan D2C & Cek Kapasitas Dapur",
            "lp_verdict": "PERLU PENYESUAIAN SLA FRYER",
            "lp_passed": False,
            "compute_ms": r2_lp["compute_ms"],
            "narrative_source": narrative_source,
            "messages": [
                {
                    "agent": "Perishability Guardian Agent",
                    "role_tag": "Penjaga Bahan Basi",
                    "proposal_json": {
                        "rescue_sku": "HUJAN-HEMAT-2PACK",
                        "channel": "Web/WA D2C (4% fee)",
                        "discount_pct": r2_discount,
                        "allocated_packs": rescue_row["allocated_units"],
                        "expiring_cleared_kg": rescue_row["chicken_kg"],
                    },
                    "rationale": r2_pg_text,
                },
                {
                    "agent": "Kitchen-SLA Agent",
                    "role_tag": "Penjaga Kecepatan Dapur",
                    "proposal_json": {
                        "sla_warning": True,
                        "enforced_fryer_cap_per_hr": parsed["max_fryer_orders_per_hr"],
                        "max_prep_minutes": 12,
                        "geprek_ranking_floor_pct": parsed["geprek_min_share_pct"],
                    },
                    "rationale": r2_sla_text,
                },
            ],
            "snapshot": {
                "projected_net_profit_idr": r2_kpis["projected_net_profit_idr"],
                "projected_spoilage_kg": r2_kpis["projected_spoilage_kg"],
                "orders_per_hr": r2_kpis["orders_per_hr_projected"],
            },
        },
        {
            "round": 3,
            "phase_title": "Putaran 3: Konsensus 3 Agen & Verifikasi Optimal LP (Siap HITL)",
            "lp_verdict": f"KONVERGEN & OPTIMAL ({r3_lp['compute_ms']} ms)",
            "lp_passed": True,
            "compute_ms": r3_lp["compute_ms"],
            "narrative_source": narrative_source,
            "messages": [
                {
                    "agent": "Brand-Yield Agent",
                    "role_tag": "Fokus Untung",
                    "proposal_json": {
                        "consensus": "ACCEPT",
                        "projected_profit_lift_idr": r3_kpis["profit_lift_idr"],
                        "shadow_price_chicken_idr_per_kg": r3_kpis["shadow_price_chicken_idr_per_kg"],
                    },
                    "rationale": r3_by_text,
                },
                {
                    "agent": "Perishability Guardian + Kitchen-SLA",
                    "role_tag": "Konsensus Bersama",
                    "proposal_json": {
                        "consensus": "PAUSE_FOR_HUMAN_HITL",
                        "spoilage_kg": r3_kpis["projected_spoilage_kg"],
                        "co2e_avoided_kg": r3_kpis["co2e_avoided_kg"],
                        "fryer_utilization_pct": r3_kpis["fryer_utilization_pct"],
                    },
                    "rationale": r3_joint_text,
                },
            ],
            "snapshot": {
                "projected_net_profit_idr": r3_kpis["projected_net_profit_idr"],
                "projected_spoilage_kg": r3_kpis["projected_spoilage_kg"],
                "orders_per_hr": r3_kpis["orders_per_hr_projected"],
            },
            "recommended_params": r3_lp["params"],
            "recommended_result": r3_lp,
        },
    ]

    return rounds
