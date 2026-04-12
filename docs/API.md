# API

## Core endpoints

- `GET /api/alerts`
- `GET /api/alerts/all`
- `GET /api/stats`
- `GET /api/health`
- `POST /api/analyze`
- `POST /api/telegram/test`
- `GET /api/telegram/status`

## Notes
- The public UI currently uses `/api/alerts/all`, `/api/stats`, and `/api/analyze`.
- Alert payloads can include `live_score` when score data is available.
