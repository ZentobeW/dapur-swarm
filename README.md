# DAPUR-SWARM MVP (Tech League 2026)

Multi-Brand Cloud Kitchen Perishable Stock & Aggregator Yield Allocator untuk Tech League 2026 (GDG on Campus IPB University). Menggabungkan **Bounded Multi-Agent Negotiation Swarm (maks. 3 babak)** dengan **Deterministic Linear Programming (`scipy.optimize.linprog` HiGHS)** dan **Human-in-the-Loop (HITL)** sebelum eksekusi POS, promo D2C, dan penguncian stok FIFO.

## Instalasi & Menjalankan Aplikasi

```powershell
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8005 --reload
```

Buka di browser: `http://127.0.0.1:8005`

### Konfigurasi Gemini API (Opsional)
Salin `.env.example` menjadi `.env` atau set environment variable sebelum menjalankan server:

```powershell
$env:GEMINI_API_KEY="TEMPEL_API_KEY_KAMU_DI_SINI"
uvicorn app.main:app --host 127.0.0.1 --port 8005 --reload
```

Tanpa `GEMINI_API_KEY`, aplikasi otomatis memakai parser terstruktur offline-ready sehingga demo tetap berjalan lancar.

## Struktur Proyek
- `app/main.py`: Server FastAPI, endpoint SSE negosiasi, kalkulasi LP live, commit POS, CSV prep sheet, dan webhook HMAC-SHA256.
- `app/lp_engine.py`: Solver Linear Programming deterministik (HiGHS + `Decimal`) untuk margin Rupiah, PPN 11%, batas fryer, dan konversi CO2e.
- `app/agents.py`: Parser catatan shift dan negosiasi 3 babak (`Brand-Yield Agent`, `Perishability Guardian Agent`, `Kitchen-SLA Agent`).
- `app/database.py`: Skema SQLite (`dapur_swarm.db`, otomatis dibuat dan di-seed saat startup) untuk Kemang Hub.
- `static/`: Antarmuka web Open Fresh Daylight Studio (`index.html`, `styles.css`, `app.js`).
- `design/`: File desain FigCraft (`dapur-swarm-stitch.figcraft`) dan skrip generatornya.
- `DESIGN.md`: Dokumentasi sistem desain dan rasio kontras WCAG AA.
