#!/usr/bin/env python3
"""
AgroScan Backend Server
Entry point to run the FastAPI application locally or on Render
"""

import os
import sys
import uvicorn


def main():
    """Run the FastAPI server"""
    is_prod = bool(os.getenv("RENDER") or os.getenv("PORT"))
    host = os.getenv("HOST", "0.0.0.0" if is_prod else "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    reload_enabled = not is_prod

    print("=" * 60)
    print("AgroScan Backend Server")
    print("=" * 60)
    print(f"Starting server on http://{host}:{port}")
    print(f"API Documentation: http://{host}:{port}/docs")
    print("=" * 60)

    try:
        uvicorn.run(
            "app:app",
            host=host,
            port=port,
            reload=reload_enabled,
            log_level="info",
        )
    except KeyboardInterrupt:
        print("\nServer stopped by user")
        sys.exit(0)
    except Exception as e:
        print(f"\nError: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
