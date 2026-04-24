<div align="center">

# ⚡ Arb Scanner V2

### Open-Source Live Sports Arbitrage Scanner

**Track live odds, detect arbitrage opportunities, calculate stake splits, and review them with AI in one clean dashboard.**

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge)](LICENSE)
[![Stars](https://img.shields.io/github/stars/Discovery099/ArbScanner-V2?style=for-the-badge&color=gold)](https://github.com/Discovery099/ArbScanner-V2)

[**Quick Start**](#quick-start) · [**Features**](#features) · [**How It Works**](#how-it-works) · [**API**](#api) · [**Contributing**](#contributing)

---

![Arb Scanner V2 Dashboard](docs/screenshots/Hero.png)

</div>

## What Is Arb Scanner V2?

Arb Scanner V2 is a live sports arbitrage scanner that monitors bookmaker odds, detects guaranteed-profit opportunities, scores them by confidence and persistence, and presents them in a clean public dashboard.

This project is built for **real-time discovery and decision support**:
- live odds ingestion across multiple sports
- arbitrage detection and tiering
- public AI analysis for each alert
- local P&L tracking
- Telegram instant alerts

It is not a prediction app. It is a **pricing-inefficiency scanner**.

## Features

- **Live arbitrage detection** across tennis, soccer, basketball, american football, and cricket
- **S / A / B / C ranking** to surface the strongest opportunities faster
- **Confidence + persistence scoring** to separate actionable edges from noisy ones
- **Stake split guidance** showing how to allocate your bankroll per leg
- **Public AI analysis** to explain risk, maths, and execution logic
- **Local P&L tracker** stored in browser localStorage
- **Telegram alerts** for high-quality opportunities
- **SQLite-backed history** and REST API via FastAPI

## Demo

![Arb Scanner Demo](docs/screenshots/demo.gif)



### History View

![History Screenshot](docs/screenshots/History.png)

## Quick Start

### Prerequisites

- Python 3.10+
- An API key from [The Odds API](https://the-odds-api.com)

### Install & Run

```bash
git clone https://github.com/Discovery099/ArbScanner-V2.git
cd ArbScanner-V2
pip install -r requirements.txt
copy .env.example .env
python run.py
```

Open:

```text
http://localhost:8000
```

### Docker (One Command Deployment)

Make sure a `.env` file exists in the root directory of the project, then run:

```bash
docker compose up --build -d
```

App URL:

```text
http://localhost:8000
```

Optional:

```bash
# Stream logs
docker compose logs -f app

# Stop
docker compose down
```

## How It Works

```text
Odds API -> Ingestion -> Detection -> Scoring -> SQLite/API -> React dashboard
```

For every market snapshot, the engine:
1. finds the best odds per outcome
2. checks implied probability sum
3. computes the arbitrage edge
4. derives stake proportions
5. scores confidence and persistence
6. ranks the alert by quality

## API

### Public Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/alerts` | Recent alerts |
| `GET` | `/api/alerts/all` | Filtered alert history |
| `GET` | `/api/stats` | Summary statistics |
| `GET` | `/api/health` | Health check |
| `POST` | `/api/analyze` | Public AI analysis |

## Project Structure

```text
arb-scanner/
├── backend/              # FastAPI backend, ingestion, detection, scoring, Telegram
├── frontend/             # Public single-file React dashboard
├── tests/                # Pytest suite
├── docs/                 # Launch docs and screenshots
├── .github/              # Issue templates, CI workflow, PR template
├── requirements.txt
└── run.py
```

## Why This Project Is Interesting

This repo combines:
- real-time data ingestion
- market inefficiency detection
- scoring logic for signal quality
- public AI-assisted analysis
- a polished frontend with no build tooling required

It is a good project for contributors interested in:
- FastAPI
- real-time analytics
- sports data systems
- frontend product polish
- algorithmic decision tooling

## Roadmap

- [x] Core scanner engine
- [x] Public dashboard
- [x] AI analysis
- [x] Telegram alerts
- [ ] Better live score coverage
- [ ] Low-bankroll mode
- [ ] Execution quality analytics
- [ ] Docker deployment
- [ ] More contributor-facing docs and examples

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

If you're looking for a place to start, check the open issues labeled:
- `good first issue`
- `enhancement`
- `documentation`

## FAQ

**Does this place bets automatically?**

No. It detects and explains opportunities. Execution is manual.

**Can this be used with small bankrolls?**

Yes, especially with the stake sizing guidance and public AI analysis. The next planned improvement is a dedicated low-bankroll mode.

**Why does the app use tiers?**

The tier system helps you triage opportunities quickly. Higher-tier alerts tend to combine better edge, stronger confidence, and better persistence.

## License

MIT License — see [LICENSE](LICENSE).

<div align="center">

**Built by [Discovery099](https://github.com/Discovery099)**

If this project helped you, give it a ⭐ and consider contributing.

[Report Bug](https://github.com/Discovery099/ArbScanner-V2/issues) · [Request Feature](https://github.com/Discovery099/ArbScanner-V2/issues) · [Contribute](CONTRIBUTING.md)

</div>






