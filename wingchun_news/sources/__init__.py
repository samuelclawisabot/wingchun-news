"""News source modules."""
from .google_news import fetch as fetch_google_news
from .reddit import fetch as fetch_reddit
from .youtube import fetch as fetch_youtube
from .blogs import fetch as fetch_blogs

__all__ = ["fetch_google_news", "fetch_reddit", "fetch_youtube", "fetch_blogs"]
