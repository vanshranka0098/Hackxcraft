"""Application entry point.

Run with: python app.py
"""
from pothole_app import create_app
from pothole_app.config import AppConfig


app = create_app()


if __name__ == "__main__":
    config: AppConfig = app.config["POTHOLE_CONFIG"]
    app.run(host=config.host, port=config.port, debug=False, threaded=True)
