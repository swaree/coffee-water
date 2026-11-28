# Offline ingestion, static published snapshot

Sources are mostly scraped HTML/PDF portals without APIs (SINAC included) that are slow, occasionally down ("problema técnico") and easy to get blocked by. So Adapters run offline on a schedule (GitHub Actions), write a normalized canonical store, and export a static dataset; the web app is a static site (GitHub Pages or Cloudflare Pages) that only reads that snapshot and never contacts a Source. There is no backend server.

## Consequences

- Data freshness is bounded by the ingestion schedule, not by the Source.
- Ingestion keeps every Report it has ever seen, even after the Source stops listing it (SINAC only lists the 10 most recent complete analyses per network). This is what makes the "fall back to an older Report" rule and a future history view possible.
