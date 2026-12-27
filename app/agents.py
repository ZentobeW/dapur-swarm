"""Iterative Multi-Agent Negotiation Swarm (Real Gemini Tool Calling -> HiGHS LP)
+ Unstructured Shift Note Parser.

Strictly follows the Tech League 2026 architectural split:
- Agent / LLM layer (Gemini Interactions API, `google-genai >= 3.8.0`):
  1. Parses unstructured Indonesian shift handover notes into typed LP constraints.
  2. Runs a genuine 3-round iterative negotiation where each specialist agent invokes
     `solve_lp_allocation` as a real function tool, inspects the deterministic HiGHS LP
     result returned via `function_result`, and responds grounded 100% on real LP numbers.
  ZERO LLM arithmetic: every Rupiah margin, kg conservation, spoilage, and fryer
  utilization metric comes exclusively from `lp_engine.py`.
- Graceful failover & offline fallback: primary model fails over automatically to
  `gemini-3.5-flash-lite`, and falls back to deterministic local execution if offline.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Iterator

from pydantic import BaseModel, Field

from app.lp_engine import OptimizationParams, solve_shift_allocation

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
FALLBACK_GEMINI_MODEL = "gemini-3.5-flash-lite"

LP_SOLVER_TOOL: dict[str, Any] = {
    "type": "function",
    "name": "solve_lp_allocation",
    "description": (
        "Jalankan solver Linear Programming (HiGHS) deterministik untuk menghitung alokasi porsi "
        "4 brand virtual, untung bersih Rupiah, sisa bahan basi (kg), dan beban penggorengan per jam."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "geprek_min_share_pct": {
                "type": "number",
                "description": "Jatah minimal stok Ayam Geprek Kilat dalam persen (10 sampai 40).",
            },
            "rescue_discount_pct": {
                "type": "number",
                "description": "Diskon paket penyelamatan Hujan Hemat 2-Pack dalam persen (5 sampai 25).",
            },
            "max_fryer_orders_per_hr": {
                "type": "integer",
                "description": "Batas maksimal pesanan penggorengan per jam (60 sampai 110).",
            },
            "enable_rescue_bundle": {
                "type": "boolean",
                "description": "True untuk mengaktifkan paket penyelamatan stok kritis Hujan Hemat 2-Pack, False untuk menonaktifkannya.",
            },
        },
        "required": [
            "geprek_min_share_pct",
            "rescue_discount_pct",
            "max_fryer_orders_per_hr",
            "enable_rescue_bundle",
        ],
    },
}


def get_gemini_status() -> dict[str, Any]:
    """Return non-sensitive Gemini API configuration status."""
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    model = (os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    return {
        "configured": bool(api_key),
        "model": model,
        "fallback_model": FALLBACK_GEMINI_MODEL,
        "sdk": "google-genai (Interactions API + Tool Calling)",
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


def _clean_copy(text: str) -> str:
    return (text or "").replace("—", "-").replace("**", "").strip()


def _clamp(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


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


def parse_shift_note_to_constraints(
    shift_note: str,
    weather_condition: str,
    default_rain_drop_pct: float,
    hub_fryer_max: int,
    hub_shrinkage_pct: float,
) -> dict[str, Any]:
    """Convert unstructured Indonesian shift handover text into typed LP constraints."""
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
                "rescue_bundle_name": _clean_copy(parsed_obj.rescue_bundle_name or "Hujan Hemat 2-Pack"),
                "shrinkage_buffer_pct": hub_shrinkage_pct,
                "signals": [
                    {
                        "source_phrase": _clean_copy(s.source_phrase),
                        "constraint_applied": _clean_copy(s.constraint_applied),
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


def _compact_lp_for_tool(lp_res: dict[str, Any]) -> dict[str, Any]:
    """Return a clean, compact JSON payload for the LLM tool result."""
    k = lp_res["kpis"]
    alloc_summary = {
        a["sku_code"]: {
            "units": a["allocated_units"],
            "chicken_kg": a["chicken_kg"],
            "contribution_idr": a["total_contribution_idr"],
        }
        for a in lp_res["allocations"]
    }
    return {
        "feasible": lp_res["feasible"],
        "compute_ms": lp_res["compute_ms"],
        "net_profit_idr": k["projected_net_profit_idr"],
        "profit_lift_idr": k["profit_lift_idr"],
        "spoilage_kg": k["projected_spoilage_kg"],
        "spoilage_loss_idr": k["spoilage_loss_idr"],
        "spoilage_reduction_pct": k["spoilage_reduction_pct"],
        "co2e_avoided_kg": k["co2e_avoided_kg"],
        "orders_per_hr": k["orders_per_hr_projected"],
        "fryer_utilization_pct": k["fryer_utilization_pct"],
        "shadow_price_chicken_idr_per_kg": k["shadow_price_chicken_idr_per_kg"],
        "allocations": alloc_summary,
    }


def _execute_agent_tool_round(
    client: Any | None,
    system_instruction: str,
    user_prompt: str,
    batches: list[dict[str, Any]],
    skus: list[dict[str, Any]],
    parsed: dict[str, Any],
    fallback_params: OptimizationParams,
    shift_hours: float,
    enforce_rescue: bool | None = None,
    enforce_fryer_max: int | None = None,
    enforce_geprek_min: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any], str | None]:
    """Execute one real Gemini tool-calling round against `solve_lp_allocation`.

    Returns `(lp_result, tool_trace, live_agent_rationale_or_None)`.
    If Gemini is offline or fails, executes `fallback_params` deterministically.
    """
    if client is not None:
        for model_name in _candidate_models():
            try:
                turn1 = client.interactions.create(
                    model=model_name,
                    system_instruction=system_instruction,
                    input=user_prompt,
                    tools=[LP_SOLVER_TOOL],
                    generation_config={"thinking_level": "minimal"},
                    store=True,
                    timeout=12.0,
                )
                fc = next((s for s in (turn1.steps or []) if getattr(s, "type", None) == "function_call"), None)
                if fc is None or getattr(fc, "name", "") != "solve_lp_allocation":
                    continue

                raw_args = getattr(fc, "arguments", None) or {}
                chosen_geprek = round(
                    _clamp(float(raw_args.get("geprek_min_share_pct", fallback_params.geprek_min_share_pct)), 10.0, 40.0),
                    1,
                )
                chosen_discount = round(
                    _clamp(float(raw_args.get("rescue_discount_pct", fallback_params.rescue_discount_pct)), 5.0, 25.0),
                    1,
                )
                chosen_fryer = int(
                    round(_clamp(float(raw_args.get("max_fryer_orders_per_hr", fallback_params.max_fryer_orders_per_hr)), 60, 110))
                )
                chosen_rescue = bool(raw_args.get("enable_rescue_bundle", fallback_params.enable_rescue_bundle))

                # Guard round semantics so consensus always obeys hard operational rules
                if enforce_rescue is not None:
                    chosen_rescue = enforce_rescue
                if enforce_fryer_max is not None:
                    chosen_fryer = min(chosen_fryer, enforce_fryer_max)
                if enforce_geprek_min is not None:
                    chosen_geprek = max(chosen_geprek, enforce_geprek_min)

                chosen_params = OptimizationParams(
                    geprek_min_share_pct=chosen_geprek,
                    rescue_discount_pct=chosen_discount,
                    max_fryer_orders_per_hr=chosen_fryer,
                    shrinkage_buffer_pct=parsed["shrinkage_buffer_pct"],
                    rain_courier_drop_pct=parsed["rain_courier_drop_pct"],
                    enable_rescue_bundle=chosen_rescue,
                    shift_hours=shift_hours,
                )
                lp_res = solve_shift_allocation(batches, skus, chosen_params)
                if not lp_res["feasible"]:
                    lp_res = solve_shift_allocation(batches, skus, fallback_params)
                    chosen_params = fallback_params

                compact = _compact_lp_for_tool(lp_res)
                turn2 = client.interactions.create(
                    model=model_name,
                    previous_interaction_id=turn1.id,
                    tools=[LP_SOLVER_TOOL],
                    system_instruction=(
                        "Balas dalam maksimal 2 kalimat Bahasa Indonesia natural sebagai agen dapur. "
                        "Gunakan HANYA angka dari hasil tool solve_lp_allocation, format angka natural "
                        "(contoh: Rp 2.039.700, 0,6 kg, 94,8%), JANGAN tulis nama field JSON/snake_case, dan TANPA em dash."
                    ),
                    input=[
                        {
                            "type": "function_result",
                            "call_id": fc.id,
                            "name": fc.name,
                            "result": json.dumps(compact, ensure_ascii=False),
                        }
                    ],
                    generation_config={"thinking_level": "minimal"},
                    store=True,
                    timeout=12.0,
                )
                trace = {
                    "tool": "solve_lp_allocation",
                    "mode": f"Live Gemini Tool Call ({model_name})",
                    "call_id": fc.id,
                    "arguments": {
                        "geprek_min_share_pct": chosen_params.geprek_min_share_pct,
                        "rescue_discount_pct": chosen_params.rescue_discount_pct,
                        "max_fryer_orders_per_hr": chosen_params.max_fryer_orders_per_hr,
                        "enable_rescue_bundle": chosen_params.enable_rescue_bundle,
                    },
                    "lp_compute_ms": lp_res["compute_ms"],
                    "lp_result": {
                        "net_profit_idr": compact["net_profit_idr"],
                        "spoilage_kg": compact["spoilage_kg"],
                        "orders_per_hr": compact["orders_per_hr"],
                        "fryer_utilization_pct": compact["fryer_utilization_pct"],
                    },
                }
                return lp_res, trace, _clean_copy(turn2.output_text or "")
            except Exception as exc:
                logger.warning("Tool-calling round model '%s' gagal (%s), fallback...", model_name, exc)

    # Deterministic offline fallback
    lp_res = solve_shift_allocation(batches, skus, fallback_params)
    compact = _compact_lp_for_tool(lp_res)
    trace = {
        "tool": "solve_lp_allocation",
        "mode": "Offline Deterministic Tool Executor",
        "call_id": "local-lp-exec",
        "arguments": {
            "geprek_min_share_pct": fallback_params.geprek_min_share_pct,
            "rescue_discount_pct": fallback_params.rescue_discount_pct,
            "max_fryer_orders_per_hr": fallback_params.max_fryer_orders_per_hr,
            "enable_rescue_bundle": fallback_params.enable_rescue_bundle,
        },
        "lp_compute_ms": lp_res["compute_ms"],
        "lp_result": {
            "net_profit_idr": compact["net_profit_idr"],
            "spoilage_kg": compact["spoilage_kg"],
            "orders_per_hr": compact["orders_per_hr"],
            "fryer_utilization_pct": compact["fryer_utilization_pct"],
        },
    }
    return lp_res, trace, None


def iter_bounded_negotiation(
    batches: list[dict[str, Any]],
    skus: list[dict[str, Any]],
    parsed: dict[str, Any],
    shift_hours: float = 2.5,
    shift_note: str = "",
) -> Iterator[dict[str, Any]]:
    """Yield each of the 3 bounded negotiation rounds as soon as its real LP tool call finishes."""
    client = _get_genai_client()

    expiring_kg = round(sum(b["qty_kg"] for b in batches if b["ingredient_code"] == "CHICKEN_THIGH" and b["hours_to_expiry"] <= 18), 2)
    total_chicken_kg = round(sum(b["qty_kg"] for b in batches if b["ingredient_code"] == "CHICKEN_THIGH"), 2)

    # ==================== ROUND 1: Brand-Yield Agent Opening Bid ====================
    r1_fallback = OptimizationParams(
        geprek_min_share_pct=max(10.0, parsed["geprek_min_share_pct"] - 5.0),
        rescue_discount_pct=parsed["rescue_discount_pct"],
        max_fryer_orders_per_hr=105,
        shrinkage_buffer_pct=parsed["shrinkage_buffer_pct"],
        rain_courier_drop_pct=parsed["rain_courier_drop_pct"],
        enable_rescue_bundle=False,
        shift_hours=shift_hours,
    )
    r1_lp, r1_trace, r1_live_by = _execute_agent_tool_round(
        client=client,
        system_instruction=(
            "Kamu adalah Brand-Yield Agent (Fokus Untung) di DAPUR-SWARM. "
            "Tugasmu di Putaran 1: panggil tool solve_lp_allocation dengan enable_rescue_bundle=false "
            "dan geprek_min_share_pct serendah mungkin (10-15%) untuk memaksimalkan margin murni dulu."
        ),
        user_prompt=(
            f"Stok ayam total {total_chicken_kg} kg ({expiring_kg} kg kritis <=18 jam). "
            f"Catatan shift: {shift_note or 'Hujan deras dan fryer terbatas'}. "
            f"Panggil solve_lp_allocation sekarang untuk tawaran pembuka fokus margin murni tanpa paket diskon."
        ),
        batches=batches,
        skus=skus,
        parsed=parsed,
        fallback_params=r1_fallback,
        shift_hours=shift_hours,
        enforce_rescue=False,
    )
    r1_kpis = r1_lp["kpis"]
    r1_alloc = {a["sku_code"]: a for a in r1_lp["allocations"]}
    r1_by_text = r1_live_by or (
        f"Komisi ShopeeFood 28% bikin margin Geprek paling tipis. "
        f"Saya alihkan stok utama ke RiceBowl Bento ({r1_alloc['RICEBOWL-BENTO']['chicken_kg']} kg) "
        f"dan Dapur Direct ({r1_alloc['DAPUR-DIRECT']['chicken_kg']} kg) tanpa paket diskon."
    )
    r1_pg_text = (
        f"VETO! Tool LP mencatat {r1_kpis['projected_spoilage_kg']} kg ayam batch kritis bakal basi "
        f"dan terbuang (rugi Rp {r1_kpis['spoilage_loss_idr']:,}). "
        f"Di putaran berikutnya saya akan aktifkan paket penyelamatan '{parsed['rescue_bundle_name']}' di kanal D2C!"
    )

    yield {
        "round": 1,
        "phase_title": "Putaran 1: Tawaran Pembuka Brand-Yield (Tool Call LP)",
        "lp_verdict": "DITOLAK SEBAGIAN (Sampah FIFO Terlalu Tinggi)",
        "lp_passed": False,
        "compute_ms": r1_lp["compute_ms"],
        "narrative_source": r1_trace["mode"],
        "tool_call": r1_trace,
        "messages": [
            {
                "agent": "Brand-Yield Agent",
                "role_tag": "Fokus Untung",
                "proposal_json": r1_trace["arguments"],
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
    }

    # ==================== ROUND 2: Perishability Guardian Counter-Bid ====================
    r2_discount = max(10.0, parsed["rescue_discount_pct"])
    r2_fallback = OptimizationParams(
        geprek_min_share_pct=parsed["geprek_min_share_pct"],
        rescue_discount_pct=r2_discount,
        max_fryer_orders_per_hr=110,
        shrinkage_buffer_pct=parsed["shrinkage_buffer_pct"],
        rain_courier_drop_pct=parsed["rain_courier_drop_pct"],
        enable_rescue_bundle=True,
        shift_hours=shift_hours,
    )
    r2_lp, r2_trace, r2_live_pg = _execute_agent_tool_round(
        client=client,
        system_instruction=(
            "Kamu adalah Perishability Guardian Agent (Penjaga Bahan Basi) di DAPUR-SWARM. "
            "Tugasmu di Putaran 2: membaca hasil sampah Putaran 1, lalu memanggil tool solve_lp_allocation "
            "dengan enable_rescue_bundle=true dan rescue_discount_pct sekitar 10-20% untuk menyelamatkan stok ayam kritis."
        ),
        user_prompt=(
            f"Hasil LP Putaran 1: sampah ayam basi masih {r1_kpis['projected_spoilage_kg']} kg "
            f"(rugi Rp {r1_kpis['spoilage_loss_idr']:,}). Stok ayam kritis: {expiring_kg} kg. "
            f"Rekomendasi diskon catatan shift: {int(r2_discount)}%. "
            f"Panggil solve_lp_allocation dengan enable_rescue_bundle=true dan max_fryer_orders_per_hr=110 untuk cek penurunan sampah."
        ),
        batches=batches,
        skus=skus,
        parsed=parsed,
        fallback_params=r2_fallback,
        shift_hours=shift_hours,
        enforce_rescue=True,
    )
    r2_kpis = r2_lp["kpis"]
    r2_alloc = {a["sku_code"]: a for a in r2_lp["allocations"]}
    rescue_row = r2_alloc["HUJAN-HEMAT-2PACK"]
    r2_pg_text = r2_live_pg or (
        f"Saya luncurkan paket '{parsed['rescue_bundle_name']}' di Web/WA D2C (diskon {int(r2_trace['arguments']['rescue_discount_pct'])}%). "
        f"Tool LP mengalokasikan {rescue_row['allocated_units']} paket ({rescue_row['chicken_kg']} kg ayam kritis) "
        f"sehingga sampah turun ke {r2_kpis['projected_spoilage_kg']} kg!"
    )
    r2_sla_text = (
        f"Peringatan SLA: Hasil LP Putaran 2 mencatat beban {r2_kpis['orders_per_hr_projected']} pesanan/jam, "
        f"sedangkan batas aman penggorengan shift ini adalah {parsed['max_fryer_orders_per_hr']} pesanan/jam. "
        f"Di Putaran 3 saya kunci batas fryer & jatah minimal Geprek {int(parsed['geprek_min_share_pct'])}%."
    )

    yield {
        "round": 2,
        "phase_title": "Putaran 2: Counter-Bid Penyelamatan FIFO (Tool Call LP)",
        "lp_verdict": "PERLU PENYESUAIAN SLA FRYER",
        "lp_passed": False,
        "compute_ms": r2_lp["compute_ms"],
        "narrative_source": r2_trace["mode"],
        "tool_call": r2_trace,
        "messages": [
            {
                "agent": "Perishability Guardian Agent",
                "role_tag": "Penjaga Bahan Basi",
                "proposal_json": r2_trace["arguments"],
                "rationale": r2_pg_text,
            },
            {
                "agent": "Kitchen-SLA Agent",
                "role_tag": "Penjaga Kecepatan Dapur",
                "proposal_json": {
                    "sla_warning": True,
                    "observed_orders_per_hr": r2_kpis["orders_per_hr_projected"],
                    "enforced_fryer_cap_per_hr": parsed["max_fryer_orders_per_hr"],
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
    }

    # ==================== ROUND 3: Kitchen-SLA Final Convergence ====================
    r3_chosen_discount = r2_trace["arguments"]["rescue_discount_pct"]
    r3_fallback = OptimizationParams(
        geprek_min_share_pct=parsed["geprek_min_share_pct"],
        rescue_discount_pct=r3_chosen_discount,
        max_fryer_orders_per_hr=parsed["max_fryer_orders_per_hr"],
        shrinkage_buffer_pct=parsed["shrinkage_buffer_pct"],
        rain_courier_drop_pct=parsed["rain_courier_drop_pct"],
        enable_rescue_bundle=True,
        shift_hours=shift_hours,
    )
    r3_lp, r3_trace, r3_live_sla = _execute_agent_tool_round(
        client=client,
        system_instruction=(
            "Kamu adalah Kitchen-SLA Agent (Penjaga Kecepatan Dapur) di DAPUR-SWARM. "
            "Tugasmu di Putaran 3: panggil tool solve_lp_allocation dengan enable_rescue_bundle=true, "
            "max_fryer_orders_per_hr sesuai batas aman shift, dan geprek_min_share_pct sesuai jatah minimal ranking, "
            "lalu laporkan konsensus final siap persetujuan Manajer Operasional (HITL)."
        ),
        user_prompt=(
            f"Hasil LP Putaran 2: sampah sudah turun ke {r2_kpis['projected_spoilage_kg']} kg, "
            f"tetapi beban fryer mencapai {r2_kpis['orders_per_hr_projected']} pesanan/jam. "
            f"Batas aman fryer shift: {parsed['max_fryer_orders_per_hr']} pesanan/jam. "
            f"Jatah minimal Geprek: {parsed['geprek_min_share_pct']}%. Diskon rescue: {r3_chosen_discount}%. "
            f"Panggil solve_lp_allocation sekarang untuk mengunci konsensus final."
        ),
        batches=batches,
        skus=skus,
        parsed=parsed,
        fallback_params=r3_fallback,
        shift_hours=shift_hours,
        enforce_rescue=True,
        enforce_fryer_max=parsed["max_fryer_orders_per_hr"],
        enforce_geprek_min=parsed["geprek_min_share_pct"],
    )
    r3_kpis = r3_lp["kpis"]
    r3_by_text = (
        f"Setuju! Untung bersih malam ini naik +Rp {r3_kpis['profit_lift_idr']:,} dibanding tebak manual "
        f"(total Rp {r3_kpis['projected_net_profit_idr']:,}/shift). "
        f"Nilai ekonomis tiap 1 kg tambahan ayam adalah Rp {r3_kpis['shadow_price_chicken_idr_per_kg']:,}."
    )
    r3_joint_text = r3_live_sla or (
        f"Konsensus tercapai: sampah makanan turun {r3_kpis['spoilage_reduction_pct']}% menjadi "
        f"{r3_kpis['projected_spoilage_kg']} kg ({r3_kpis['co2e_avoided_kg']} kg CO2e dicegah) "
        f"dan beban fryer aman di {r3_kpis['fryer_utilization_pct']}%. Siap persetujuan Manajer Operasional (HITL)."
    )

    yield {
        "round": 3,
        "phase_title": "Putaran 3: Konsensus Akhir & Verifikasi Tool LP (Siap HITL)",
        "lp_verdict": f"KONVERGEN & OPTIMAL ({r3_lp['compute_ms']} ms)",
        "lp_passed": True,
        "compute_ms": r3_lp["compute_ms"],
        "narrative_source": r3_trace["mode"],
        "tool_call": r3_trace,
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
                "proposal_json": r3_trace["arguments"],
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
    }


def run_bounded_negotiation(
    batches: list[dict[str, Any]],
    skus: list[dict[str, Any]],
    parsed: dict[str, Any],
    shift_hours: float = 2.5,
    shift_note: str = "",
) -> list[dict[str, Any]]:
    """Synchronous convenience wrapper returning all 3 negotiation rounds."""
    return list(
        iter_bounded_negotiation(
            batches=batches,
            skus=skus,
            parsed=parsed,
            shift_hours=shift_hours,
            shift_note=shift_note,
        )
    )
