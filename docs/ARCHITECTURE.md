# Architecture

Arb Scanner is a real-time sports arbitrage detection system with:

- async ingestion from The Odds API
- detection and scoring engine
- SQLite persistence
- FastAPI API surface
- single-file React frontend
- Telegram notifications

Core flow:

1. Poll odds
2. Normalize snapshots
3. Detect arbs
4. Score and filter
5. Persist alerts
6. Serve alerts to UI/API consumers
