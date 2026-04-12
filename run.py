import uvicorn

from backend import config


if __name__ == "__main__":
    print(f"Starting ArbScanner on port {config.API_PORT}.")
    print(f"Open: http://localhost:{config.API_PORT}")
    uvicorn.run(
        "backend.main:app",
        host=config.API_HOST,
        port=config.API_PORT,
        reload=False,
        log_level="info",
    )
