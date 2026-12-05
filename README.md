# LitScout

Search public literature through Europe PMC, save references to SQLite, and
fetch open-access full-text XML from Europe PMC. Requires Python 3.10 or later
and uses only the standard library.

```bash
python3 lit_scout.py search "cellulose recycling" --limit 10 --save papers.sqlite
python3 lit_scout.py fetch --db papers.sqlite PMC123456 article.xml
```

In plain English: the first command sends your query to Europe PMC and writes
returned metadata to a local database. For the second command, replace the
illustrative PMCID with one from a saved result marked open access. The
download keeps the provider's XML unchanged and preserves any existing output.
Article and data rights follow the provider's terms.

[Europe PMC API documentation](https://dev.europepmc.org/RestfulWebService)
