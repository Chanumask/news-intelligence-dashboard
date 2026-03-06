from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

DEFAULT_SOURCES_FILE = Path("sources.json")


@dataclass(frozen=True)
class Source:
    name: str
    country: str
    feed_url: str
    reliability_weight: float


DEFAULT_SOURCES = [
    Source("Reuters World", "GB", "https://feeds.reuters.com/reuters/worldNews", 0.95),
    Source("Reuters Business", "GB", "https://feeds.reuters.com/reuters/businessNews", 0.95),
    Source("Reuters Technology", "GB", "https://feeds.reuters.com/reuters/technologyNews", 0.95),
    Source("AP Top News", "US", "https://feeds.apnews.com/apf-topnews", 0.9),
    Source("CNN World", "US", "http://rss.cnn.com/rss/edition_world.rss", 0.85),
    Source("CNN Business", "US", "http://rss.cnn.com/rss/money_latest.rss", 0.85),
    Source("NPR Top", "US", "https://feeds.npr.org/1001/rss.xml", 0.85),
    Source("NYT World", "US", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml", 0.9),
    Source("NYT Business", "US", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml", 0.9),
    Source(
        "NYT Technology", "US", "https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml", 0.9
    ),
    Source("BBC World", "GB", "http://feeds.bbci.co.uk/news/world/rss.xml", 0.9),
    Source("BBC Business", "GB", "http://feeds.bbci.co.uk/news/business/rss.xml", 0.9),
    Source("BBC Technology", "GB", "http://feeds.bbci.co.uk/news/technology/rss.xml", 0.9),
    Source("The Guardian World", "GB", "https://www.theguardian.com/world/rss", 0.85),
    Source("Al Jazeera", "QA", "https://www.aljazeera.com/xml/rss/all.xml", 0.85),
    Source("DW Top Stories", "DE", "https://rss.dw.com/rdf/rss-en-all", 0.9),
    Source("Tagesschau", "DE", "https://www.tagesschau.de/xml/rss2", 0.9),
    Source("Der Spiegel", "DE", "https://www.spiegel.de/schlagzeilen/index.rss", 0.85),
    Source("FAZ", "DE", "https://www.faz.net/rss/aktuell/", 0.85),
    Source("Sueddeutsche", "DE", "https://rss.sueddeutsche.de/rss/Topthemen", 0.85),
    Source("ZEIT ONLINE", "DE", "https://newsfeed.zeit.de/index", 0.85),
    Source("Le Monde", "FR", "https://www.lemonde.fr/rss/une.xml", 0.9),
    Source("Le Figaro", "FR", "https://www.lefigaro.fr/rss/figaro_actualites.xml", 0.85),
    Source("France 24 FR", "FR", "https://www.france24.com/fr/rss", 0.85),
    Source(
        "El Pais", "ES", "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada", 0.9
    ),
    Source("El Mundo", "ES", "https://e00-elmundo.uecdn.es/elmundo/rss/portada.xml", 0.85),
    Source("ABC Espana", "ES", "https://www.abc.es/rss/feeds/abcPortada.xml", 0.85),
    Source("CBC Top Stories", "CA", "https://www.cbc.ca/webfeed/rss/rss-topstories", 0.85),
    Source(
        "CTV Top Stories",
        "CA",
        "https://www.ctvnews.ca/rss/ctvnews-ca-top-stories-public-rss-1.822009",
        0.8,
    ),
    Source("ABC Australia", "AU", "https://www.abc.net.au/news/feed/51120/rss.xml", 0.85),
    Source("SBS World News", "AU", "https://www.sbs.com.au/news/feed", 0.8),
    Source(
        "The Hindu World",
        "IN",
        "https://www.thehindu.com/news/international/feeder/default.rss",
        0.85,
    ),
    Source(
        "Times of India World",
        "IN",
        "https://timesofindia.indiatimes.com/rssfeeds/296589292.cms",
        0.8,
    ),
    Source("NHK World", "JP", "https://www3.nhk.or.jp/rss/news/cat0.xml", 0.85),
    Source("Straits Times World", "SG", "https://www.straitstimes.com/news/world/rss.xml", 0.8),
    Source("Arab News", "SA", "https://www.arabnews.com/rss.xml", 0.8),
    Source("CNBC Top News", "US", "https://www.cnbc.com/id/100003114/device/rss/rss.html", 0.8),
    Source(
        "USA Today Top Stories",
        "US",
        "https://rssfeeds.usatoday.com/usatoday-NewsTopStories",
        0.8,
    ),
    Source("Sky News World", "GB", "https://feeds.skynews.com/feeds/rss/world.xml", 0.85),
    Source(
        "Handelsblatt",
        "DE",
        "https://www.handelsblatt.com/contentexport/feed/schlagzeilen",
        0.8,
    ),
    Source("RFI Monde", "FR", "https://www.rfi.fr/fr/rss", 0.8),
    Source("La Vanguardia", "ES", "https://www.lavanguardia.com/rss/home.xml", 0.8),
    Source(
        "Globe and Mail",
        "CA",
        "https://www.theglobeandmail.com/arc/outboundfeeds/rss/?outputType=xml",
        0.8,
    ),
    Source("Sydney Morning Herald", "AU", "https://www.smh.com.au/rss/feed.xml", 0.8),
    Source(
        "Hindustan Times World",
        "IN",
        "https://www.hindustantimes.com/feeds/rss/world-news/rssfeed.xml",
        0.8,
    ),
    Source("The Japan Times", "JP", "https://www.japantimes.co.jp/news/feed/", 0.8),
    Source(
        "ANSA English",
        "IT",
        "https://www.ansa.it/english/news/general_news/general_news_rss.xml",
        0.8,
    ),
    Source(
        "Folha Top Stories",
        "BR",
        "https://feeds.folha.uol.com.br/emcimadahora/rss091.xml",
        0.75,
    ),
    Source("El Universal Mexico", "MX", "https://www.eluniversal.com.mx/rss.xml", 0.75),
    Source("SCMP World", "HK", "https://www.scmp.com/rss/91/feed", 0.8),
    Source(
        "News24 Top Stories",
        "ZA",
        "https://feeds.news24.com/articles/news24/TopStories/rss",
        0.75,
    ),
    Source("The National UAE", "AE", "https://www.thenationalnews.com/rss", 0.8),
    Source("Daily Sabah", "TR", "https://www.dailysabah.com/rss", 0.75),
]


def load_sources(path: Path = DEFAULT_SOURCES_FILE) -> list[Source]:
    if not path.exists():
        return DEFAULT_SOURCES

    with path.open("r", encoding="utf-8") as f:
        raw = json.load(f)

    sources: list[Source] = []
    for row in raw:
        name = str(row.get("name", "")).strip()
        country = str(row.get("country", "")).strip().upper()
        feed_url = str(row.get("feed_url", "")).strip()
        reliability_weight = float(row.get("reliability_weight", 0.8))
        if not name or not country or not feed_url:
            continue
        sources.append(Source(name, country, feed_url, reliability_weight))

    return sources or DEFAULT_SOURCES


def save_sources(sources: list[Source], path: Path = DEFAULT_SOURCES_FILE) -> None:
    raw = [
        {
            "name": source.name,
            "country": source.country,
            "feed_url": source.feed_url,
            "reliability_weight": source.reliability_weight,
        }
        for source in sources
    ]
    with path.open("w", encoding="utf-8") as f:
        json.dump(raw, f, indent=2, ensure_ascii=False)
