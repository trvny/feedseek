<div align="center">

<!-- registry-count: feeds.yaml (127 źródeł) -->

<img src="assets/banner-feedseek.svg" alt="Feedseek" width="960">

<img src="assets/icons/favicon-96x96.png" alt="Feedseek" width="96">
</div>

> [!WARNING]
> Stare linki do feedów z repozytorium już nie działają. Feedy przeniesiono na GitHub Pages: `https://trvny.github.io/feedseek/{feed}.xml`

<div align="center">

# Feedseek :satellite:

**Samoodświeżające się, ulepszane feedy RSS/Atom z jednym przyjaznym LLM plikiem JSON Model Feed na źródło. Dla stron bez feedów i natywnych feedów, które można poprawić.**

[![feeds](https://img.shields.io/badge/feeds-127-d6541a?style=flat-square&logo=rss&logoColor=white)](feeds.yaml) [![CI](https://img.shields.io/github/actions/workflow/status/trvny/feedseek/update-feeds.yml?label=CI&logo=githubactions&logoColor=white&style=flat-square)](https://github.com/trvny/feedseek/actions/workflows/update-feeds.yml) [![pages](https://img.shields.io/github/deployments/trvny/feedseek/github-pages?label=pages&logo=github&logoColor=white&style=flat-square)](https://rss.bartek.lol/) [![last commit](https://img.shields.io/github/last-commit/trvny/feedseek?color=d6541a&logo=git&logoColor=white&style=flat-square)](https://github.com/trvny/feedseek/commits/main) [![license](https://img.shields.io/github/license/trvny/feedseek?color=d6541a&logo=opensourceinitiative&logoColor=white&style=flat-square)](https://spdx.org/licenses/MIT)
<a href="https://deepwiki.com/trvny/feedseek"><img src="https://img.shields.io/badge/DeepWiki-feedseek-blue.svg?logo=data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACwAAAAyCAYAAAAnWDnqAAAAAXNSR0IArs4c6QAAA05JREFUaEPtmUtyEzEQhtWTQyQLHNak2AB7ZnyXZMEjXMGeK/AIi+QuHrMnbChYY7MIh8g01fJoopFb0uhhEqqcbWTp06/uv1saEDv4O3n3dV60RfP947Mm9/SQc0ICFQgzfc4CYZoTPAswgSJCCUJUnAAoRHOAUOcATwbmVLWdGoH//PB8mnKqScAhsD0kYP3j/Yt5LPQe2KvcXmGvRHcDnpxfL2zOYJ1mFwrryWTz0advv1Ut4CJgf5uhDuDj5eUcAUoahrdY/56ebRWeraTjMt/00Sh3UDtjgHtQNHwcRGOC98BJEAEymycmYcWwOprTgcB6VZ5JK5TAJ+fXGLBm3FDAmn6oPPjR4rKCAoJCal2eAiQp2x0vxTPB3ALO2CRkwmDy5WohzBDwSEFKRwPbknEggCPB/imwrycgxX2NzoMCHhPkDwqYMr9tRcP5qNrMZHkVnOjRMWwLCcr8ohBVb1OMjxLwGCvjTikrsBOiA6fNyCrm8V1rP93iVPpwaE+gO0SsWmPiXB+jikdf6SizrT5qKasx5j8ABbHpFTx+vFXp9EnYQmLx02h1QTTrl6eDqxLnGjporxl3NL3agEvXdT0WmEost648sQOYAeJS9Q7bfUVoMGnjo4AZdUMQku50McDcMWcBPvr0SzbTAFDfvJqwLzgxwATnCgnp4wDl6Aa+Ax283gghmj+vj7feE2KBBRMW3FzOpLOADl0Isb5587h/U4gGvkt5v60Z1VLG8BhYjbzRwyQZemwAd6cCR5/XFWLYZRIMpX39AR0tjaGGiGzLVyhse5C9RKC6ai42ppWPKiBagOvaYk8lO7DajerabOZP46Lby5wKjw1HCRx7p9sVMOWGzb/vA1hwiWc6jm3MvQDTogQkiqIhJV0nBQBTU+3okKCFDy9WwferkHjtxib7t3xIUQtHxnIwtx4mpg26/HfwVNVDb4oI9RHmx5WGelRVlrtiw43zboCLaxv46AZeB3IlTkwouebTr1y2NjSpHz68WNFjHvupy3q8TFn3Hos2IAk4Ju5dCo8B3wP7VPr/FGaKiG+T+v+TQqIrOqMTL1VdWV1DdmcbO8KXBz6esmYWYKPwDL5b5FA1a0hwapHiom0r/cKaoqr+27/XcrS5UwSMbQAAAABJRU5ErkJggg==" alt="DeepWiki"></a>  
[![Web reader](https://img.shields.io/badge/-Reader-222222?style=flat-square&logo=githubpages&logoColor=white)](https://rss.bartek.lol/reader/)  
[![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/) [![uv](https://img.shields.io/badge/uv-DE5FE9?style=flat-square&logo=uv&logoColor=white)](https://docs.astral.sh/uv/)

![CodeRabbit](https://img.shields.io/coderabbit/prs/github/trvny/feedseek?utm_source=oss&utm_medium=github&utm_campaign=trvny%2Ffeedseek&labelColor=171717&color=FF570A&link=https%3A%2F%2Fcoderabbit.ai&label=CodeRabbit+Reviews) <a href="https://app.deepsource.com/gh/trvny/feedseek/" target="_blank"><img alt="DeepSource" title="DeepSource" src="https://app.deepsource.com/gh/trvny/feedseek.svg/?label=active+issues&show_trend=false&token=m5erK7VaWqc3WCLPHGbP4D4N"/></a> <a href="https://app.codacy.com/gh/trvny/feedseek/dashboard?utm_source=gh&utm_medium=referral&utm_content=&utm_campaign=Badge_grade"><img alt="Codacy" src="https://app.codacy.com/project/badge/Grade/8dcad571fe644ec58f37b28283cf5f0b"/></a>

**Polski** · [English](README.md) · [简体中文](README_zh.md)  

[**:satellite: Feedy**](https://rss.bartek.lol/) · [**:book: Czytnik**](https://rss.bartek.lol/reader/) · [**:card_file_box: Rejestr**](feeds.yaml) · [**:robot: LLMs**](docs/model-feeds.md) · [**:compass: Technicznie**](docs/)  

</div>

Feedseek wyszukuje albo buduje feedy, normalizuje wpisy, usuwa duplikaty i publikuje wynik przez GitHub Pages. Harmonogram odświeża źródła co dwie godziny, a awaria jednego serwisu nie powinna wywracać pozostałych.

Feedseek nie jest tylko generatorem dla stron, które nie mają feedu. Natywny RSS/Atom jest wartościowym źródłem wejściowym, ale nie nietykalnym produktem końcowym: jeśli materiał źródłowy na to pozwala, Feedseek normalizuje i wzbogaca go do stabilniejszej, pełniejszej, bogatszej semantycznie i bardziej interoperacyjnej postaci, publikując obok XML jeden plik `feed_<name>.json`: zwarty Model Feed z oczyszczonym tekstem, kanonicznymi linkami, datami i jawnym oznaczeniem, czy wpis zawiera treść, streszczenie czy tylko tytuł. Model Feed zastąpił dawną parę JSON Feed 1.1 i `.model.json`; służy bezpośrednio modelom i agentom.

Celem jest wykorzystywanie możliwości RSS, Atom i JSON Feed tak dobrze, jak pozwalają dane źródłowe: trwałe identyfikatory, kanoniczne linki, prawdziwe daty publikacji i aktualizacji, użyteczne metadane, pochodzenie, kategorie oraz media. Scrapery i adaptery API uzupełniają braki natywnych źródeł. Nieudane albo puste pobranie nie zastępuje ostatniego poprawnego feedu.

Inspiracja: [Olshansk/rss-feeds](https://github.com/Olshansk/rss-feeds) i [rss-bridge/rss-bridge](https://github.com/rss-bridge/rss-bridge).

## Feedy [![XML](https://img.shields.io/badge/XML-005FAD?logo=xml&logoColor=fff&style=plastic)](https://www.w3.org/XML/)

Pełna tabela źródeł i bezpośrednich plików feedów znajduje się w [angielskim README](README.md#feed-sources), a wygodniejszy interfejs do przeglądania i subskrypcji na [stronie Feedseek](https://rss.bartek.lol/).

- **Rejestr:** [`feeds.yaml`](feeds.yaml)
- **Wygenerowane XML i JSON Model Feed:** [strona](https://rss.bartek.lol/)
- **Indeks źródeł:** [`docs/sources.md`](docs/sources.md)
- **Notatki o poszczególnych feedach:** [`docs/feeds.md`](docs/feeds.md)

## Dokumentacja

- [Pipeline, enrichment, użycie lokalne i układ repozytorium](docs/architecture.md)
- [Źródła i kompromisy poszczególnych feedów](docs/feeds.md)
- [Działanie i utrzymanie cache](docs/cache.md)
- [Wygenerowany indeks źródeł](docs/sources.md)
- [Wygenerowany indeks plików JSON Model Feed](docs/model-feeds.md)
- [Dostęp dla LLM i agentów: zdalny serwer MCP, WebMCP, llms.txt, JSON Schema Model Feed](docs/agents.md)

Androidowy czytnik/player tych feedów to osobny projekt: **[travnie/kanarek](https://github.com/travnie/kanarek)**.

## [Licencja](LICENSE)

[![Licencja](https://www.shieldcn.dev/github/license/trvny/feedseek.svg?variant=branded&size=xm&mode=light&theme=neutral&font=jetbrains-mono)](https://spdx.org/licenses/MIT)  [THIRD_PARTY_NOTICES](docs/THIRD_PARTY_NOTICES.md)

## 📰 Mininewsy

<!--README_FEED:START-->
- [Czy kolejne szkoły podzielą los Paczółtowic? Demografia nie pozostawia złudzeń - krzeszowiceone.pl](https://news.google.com/atom/articles/CBMixgFBVV95cUxPNjRkU0kwZjlyX2lQb3k2X3I3N0s4MVRsM1JLRlE4LXJacU1hODNlblN6Z1JZdVJ5Smx6NFcwVUxfS09GQ3FIbi12WXptbTNiYmlabUQxWVFUUXp5cEJFYm9fc3hJX1lUNkgySGZkbmRxSUVvWmxjZ1BoU3JtN1VOZXlhdU9oSkpSbEhvYl9Fb1A4UGhjUGpPZjRGWXVaVXNNN3h1eG1wUXJSVzR2X0RaR1R4MExKVnoteVBnY1NKbDRfRzNjSnfSAcsBQVVfeXFMTmc3SXRVeE14WGJiOG96TzI3WWpqRElVS2FDb3U1TGk1VC1EbHptd05WVloxYUpCMzE5QXh2V0dzQ3JCR3NWZlhfWm5GWGhWcDhQTW5MRzhUc2tDN09mcVEyN2s5bkhJWGpBaHVVcTU3bWduam1nMV9OamNXR01scjlGNTRfSVpsRFRJX3FySDN4eENKNWNOeU04UloxRzQ0TWVPRU9OamNlbzMtdUsxSnhrU2s3MXBPODFQYVlIeXdkMGp6VzFXS1l3LXM?oc=5)
- [Longest field goals in NFL history: Updated list of records, distances for kicks made and attempted](https://www.sportingnews.com/us/nfl/news/longest-field-goals-nfl-history-records-distances/1b5f7406d686287d9f3c1821)
- [Pieszy przechodził przez autostradę. Śmiertelny wypadek na A4 - WP Wiadomości](https://news.google.com/atom/articles/CBMirgFBVV95cUxPLWhnRDhMVmI4T0dhWGZmWk1Beml1eEkwbGk2cjAzaEVXNW1BcDl6OFBQRVl5YnkyaTFCQ01ieVQ4NF9sNF9FRjhRMnI1SV9BNVRzY290WlBZQ3B6RlVPbHdCajg1NlRCTkUyRlBnMnUyMHViV3Zhal9ERWd6czRaV1IxME9fVnNaNmh3eEhoZjJWQnFGTWdONkFsUTlNZFE5S1R3Y01nV0tIYTVidVE?oc=5)
- [Why Zach Ertz and Nick Sirianni haven’t spoken since Eagles’ receiving record controversy](https://www.sportingnews.com/us/nfl/philadelphia-eagles/news/zach-ertz-nick-sirianni-havent-spoken-receiving-record-controversy/60604134d30942a7300dd695)
- [2027 PDC Darts World Championship Day 14 third round Live results, scores, schedule and bracket](https://www.sportingnews.com/us/darts/news/2027-pdc-darts-world-championship-day-14-live-results-scores-schedule/31e48ee1c2f09de7ba468eb7)
- [Google says it’s adding guardrails to prevent Gemini from weakening cryptography](https://techcrunch.com/2026/12/27/google-says-its-adding-guardrails-to-prevent-gemini-from-weakening-cryptography/)
<!--README_FEED:END-->

## 💬 Cytat z szuflady

<!-- markdownlint-disable MD033 -->
<!--STARTS_HERE_QUOTE_README-->
<i>❝“Getting information off the Internet is like taking a drink from a fire hydrant.”— Mitchell Kapor❞</i>
<!--ENDS_HERE_QUOTE_README-->
<!-- markdownlint-enable MD033 -->

## Other stuff

[![kanarek](https://raw.githubusercontent.com/trvny/.github/main/assets/profile/pin-kanarek.svg)](https://github.com/travnie/kanarek) [![tvpi](https://raw.githubusercontent.com/trvny/.github/main/assets/profile/pin-tvpi.svg)](https://github.com/trvny/tvpi)
