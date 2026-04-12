<div align="center">

# ⚡ Arb Scanner

### Real-Time Sports Arbitrage Detection Engine

**Find guaranteed-profit opportunities across bookmakers in real time.**

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge)](LICENSE)
[![Stars](https://img.shields.io/github/stars/Discovery099/ArbScanner-V2?style=for-the-badge&color=gold)](https://github.com/Discovery099/ArbScanner-V2)

[**Live Demo**](#demo) · [**Quick Start**](#quick-start) · [**How It Works**](#how-it-works) · [**API Docs**](#api) · [**Contributing**](#contributing)

---

![Dashboard Screenshot](docs/screenshots/ScreenShot%20Tool%20-20260412152027.png)

</div>

## What Is This?

Arb Scanner monitors live sports odds across multiple bookmakers in real time and detects arbitrage opportunities where all outcomes can be covered for a guaranteed profit.

### Key Features

- Real-time detection across multiple sports
- Confidence and persistence scoring
- Tiered opportunity ranking (S/A/B/C)
- Live dashboard with public access
- SQLite history storage
- REST API
- AI analysis of alert quality and execution risk
- Telegram instant alerts

## Demo

![Demo GIF](docs/screenshots/screen-capture4-ezgif.com-gif-to-mp4-converter.gif)


## Interface Preview

### History View

![History Screenshot](docs/screenshots/History.png)
`r`n## Quick Start

### Prerequisites

- Python 3.10+
- API key from The Odds API

### Install & Run

```bash
git clone https://github.com/Discovery099/ArbScanner-V2.git
cd ArbScanner-V2
pip install -r requirements.txt
copy .env.example .env
python run.py
```

Open **http://localhost:8000**.

## How It Works

```text
Odds API -> Ingestion -> Detection -> Scoring -> SQLite/API -> React dashboard
```

The engine:
1. polls bookmaker odds
2. finds best odds per outcome
3. checks implied probability sum
4. computes stake proportions
5. scores confidence and persistence
6. ranks opportunities by quality

## API

### Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/alerts` | Recent alerts |
| GET | `/api/alerts/all` | Filtered alert history |
| GET | `/api/stats` | Summary statistics |
| GET | `/api/health` | Health check |
| POST | `/api/analyze` | Public AI analysis |

## Project Structure

```text
arb-scanner/
├── backend/
├── frontend/
├── tests/
├── docs/
├── .github/
├── requirements.txt
└── run.py
```

## Roadmap

- [x] Core arbitrage scanner
- [x] Public dashboard
- [x] AI analysis
- [x] Telegram alerts
- [ ] More score providers
- [ ] Low-bankroll mode
- [ ] Better execution analytics
- [ ] Docker deployment

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## FAQ

**Q: Does this place bets automatically?**
A: No. It detects and explains opportunities; execution is manual.

**Q: How much can I make?**
A: Typical arb margins are small. The edge comes from execution discipline and bankroll efficiency.

## License

MIT License — see [LICENSE](LICENSE).

<div align="center">

**Built with ⚡ by [Discovery099](https://github.com/Discovery099)**

If this project helped you, consider giving it a ⭐

[Report Bug](https://github.com/Discovery099/ArbScanner-V2/issues) · [Request Feature](https://github.com/Discovery099/ArbScanner-V2/issues) · [Contribute](CONTRIBUTING.md)

</div>



