<div align="center">

<img src="assets/banner-feedseek.svg" alt="Feedseek" width="960">

<img src="assets/icons/favicon-96x96.png" alt="Feedseek" width="96">
</div>

> [!WARNING]
> 旧的仓库订阅源链接已失效。订阅源已迁移到 GitHub Pages：`https://trvny.github.io/feedseek/{feed}.xml`

<div align="center">

# Feedseek :satellite:

**自动更新并增强 RSS/Atom，每个来源配有一个面向 LLM 的 JSON Model Feed。既补齐缺失的 feed，也改善已有原生 feed。**

[![feeds](https://img.shields.io/badge/feeds-127-d6541a?style=flat-square&logo=rss&logoColor=white)](feeds.yaml) [![CI](https://img.shields.io/github/actions/workflow/status/trvny/feedseek/update-feeds.yml?label=CI&logo=githubactions&logoColor=white&style=flat-square)](https://github.com/trvny/feedseek/actions/workflows/update-feeds.yml) [![pages](https://img.shields.io/github/deployments/trvny/feedseek/github-pages?label=pages&logo=github&logoColor=white&style=flat-square)](https://rss.bartek.lol/) [![last commit](https://img.shields.io/github/last-commit/trvny/feedseek?color=d6541a&logo=git&logoColor=white&style=flat-square)](https://github.com/trvny/feedseek/commits/main) [![license](https://img.shields.io/github/license/trvny/feedseek?color=d6541a&logo=opensourceinitiative&logoColor=white&style=flat-square)](https://spdx.org/licenses/MIT)
<a href="https://deepwiki.com/trvny/feedseek"><img src="https://img.shields.io/badge/DeepWiki-feedseek-blue.svg?logo=data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACwAAAAyCAYAAAAnWDnqAAAAAXNSR0IArs4c6QAAA05JREFUaEPtmUtyEzEQhtWTQyQLHNak2AB7ZnyXZMEjXMGeK/AIi+QuHrMnbChYY7MIh8g01fJoopFb0uhhEqqcbWTp06/uv1saEDv4O3n3dV60RfP947Mm9/SQc0ICFQgzfc4CYZoTPAswgSJCCUJUnAAoRHOAUOcATwbmVLWdGoH//PB8mnKqScAhsD0kYP3j/Yt5LPQe2KvcXmGvRHcDnpxfL2zOYJ1mFwrryWTz0advv1Ut4CJgf5uhDuDj5eUcAUoahrdY/56ebRWeraTjMt/00Sh3UDtjgHtQNHwcRGOC98BJEAEymycmYcWwOprTgcB6VZ5JK5TAJ+fXGLBm3FDAmn6oPPjR4rKCAoJCal2eAiQp2x0vxTPB3ALO2CRkwmDy5WohzBDwSEFKRwPbknEggCPB/imwrycgxX2NzoMCHhPkDwqYMr9tRcP5qNrMZHkVnOjRMWwLCcr8ohBVb1OMjxLwGCvjTikrsBOiA6fNyCrm8V1rP93iVPpwaE+gO0SsWmPiXB+jikdf6SizrT5qKasx5j8ABbHpFTx+vFXp9EnYQmLx02h1QTTrl6eDqxLnGjporxl3NL3agEvXdT0WmEost648sQOYAeJS9Q7bfUVoMGnjo4AZdUMQku50McDcMWcBPvr0SzbTAFDfvJqwLzgxwATnCgnp4wDl6Aa+Ax283gghmj+vj7feE2KBBRMW3FzOpLOADl0Isb5587h/U4gGvkt5v60Z1VLG8BhYjbzRwyQZemwAd6cCR5/XFWLYZRIMpX39AR0tjaGGiGzLVyhse5C9RKC6ai42ppWPKiBagOvaYk8lO7DajerabOZP46Lby5wKjw1HCRx7p9sVMOWGzb/vA1hwiWc6jm3MvQDTogQkiqIhJV0nBQBTU+3okKCFDy9WwferkHjtxib7t3xIUQtHxnIwtx4mpg26/HfwVNVDb4oI9RHmx5WGelRVlrtiw43zboCLaxv46AZeB3IlTkwouebTr1y2NjSpHz68WNFjHvupy3q8TFn3Hos2IAk4Ju5dCo8B3wP7VPr/FGaKiG+T+v+TQqIrOqMTL1VdWV1DdmcbO8KXBz6esmYWYKPwDL5b5FA1a0hwapHiom0r/cKaoqr+27/XcrS5UwSMbQAAAABJRU5ErkJggg==" alt="DeepWiki"></a>  
[![Web reader](https://img.shields.io/badge/-Reader-222222?style=flat-square&logo=githubpages&logoColor=white)](https://rss.bartek.lol/reader/)  
[![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/) [![uv](https://img.shields.io/badge/uv-DE5FE9?style=flat-square&logo=uv&logoColor=white)](https://docs.astral.sh/uv/)

![CodeRabbit](https://img.shields.io/coderabbit/prs/github/trvny/feedseek?utm_source=oss&utm_medium=github&utm_campaign=trvny%2Ffeedseek&labelColor=171717&color=FF570A&link=https%3A%2F%2Fcoderabbit.ai&label=CodeRabbit+Reviews) <a href="https://app.deepsource.com/gh/trvny/feedseek/" target="_blank"><img alt="DeepSource" title="DeepSource" src="https://app.deepsource.com/gh/trvny/feedseek.svg/?label=active+issues&show_trend=false&token=m5erK7VaWqc3WCLPHGbP4D4N"/></a> <a href="https://app.codacy.com/gh/trvny/feedseek/dashboard?utm_source=gh&utm_medium=referral&utm_content=&utm_campaign=Badge_grade"><img alt="Codacy" src="https://app.codacy.com/project/badge/Grade/8dcad571fe644ec58f37b28283cf5f0b"/></a>

[Polski](README_pl.md) · [English](README.md) · **简体中文**  

[**:satellite: Feeds**](https://rss.bartek.lol/) · [**:book: Reader**](https://rss.bartek.lol/reader/) · [**:card_file_box: Registry**](feeds.yaml) · [**:robot: LLMs**](docs/model-feeds.md) · [**:compass: Internals**](docs/)  

</div>

Feedseek 会发现已有 feed，或在必要时构建新的 feed；随后统一条目格式、去重，并通过 GitHub Pages 发布结果。计划工作流每两小时刷新来源，同时把单个来源的故障隔离开，避免一个网站出问题拖垮全部 feed。

Feedseek 不只是为没有 feed 的网站生成替代品。原生 RSS/Atom 是很有价值的上游输入，但并不是不可改动的最终产品：只要源数据允许，Feedseek 就会继续规范化和增强它，生成更稳定、更完整、语义更丰富、兼容性更好的 feed，并在 XML 旁只发布一个 `feed_<name>.json` Model Feed，包含规范化纯文本、规范链接、日期和内容类型标记，供 LLM 与 agent 直接使用。它取代了之前分别发布的 JSON Feed 1.1 和 `.model.json` 文件。

目标是在源数据允许的范围内尽可能充分利用 RSS、Atom 和 JSON Feed 的能力，包括稳定的条目标识、规范链接、可信的发布时间与更新时间、有用的元数据、来源信息、分类和媒体。抓取器和 API adapter 用来补齐原生来源留下的缺口。失败或空的抓取结果不会覆盖最后一次成功生成的 feed。

灵感来自 [Olshansk/rss-feeds](https://github.com/Olshansk/rss-feeds) 与 [rss-bridge/rss-bridge](https://github.com/rss-bridge/rss-bridge)。

## Feeds [![XML](https://img.shields.io/badge/XML-005FAD?logo=xml&logoColor=fff&style=plastic)](https://www.w3.org/XML/)

Feed 列表会持续变化，因此中文 README 不复制整张动态表。完整的来源和订阅文件列表见[英文 README](README.md#feed-sources)；也可以直接查看：

- [Feeds 页面](https://rss.bartek.lol/)
- [源注册表 `feeds.yaml`](feeds.yaml)
- [自动生成的来源清单](docs/sources.md)

每个 XML 和 JSON Model Feed 都可以从公开站点访问。网站 favicon 在渲染时从 Google favicon 服务或 DuckDuckGo 获取，不会把这些图片提交进仓库。

## 文档

- [流水线、enrichment、本地使用方式与仓库结构](docs/architecture.md)
- [各 feed 的来源与设计取舍](docs/feeds.md)
- [缓存行为与维护](docs/cache.md)
- [自动生成的来源清单](docs/sources.md)
- [自动生成的 JSON Model Feed 索引](docs/model-feeds.md)
- [LLM 与智能体接入：远程 MCP 服务器、WebMCP、llms.txt、Model Feed JSON Schema](docs/agents.md)

这些 feed 对应的 Android 阅读器/播放器位于 **[travnie/kanarek](https://github.com/travnie/kanarek)**。

## [许可证](LICENSE)

[![License](https://www.shieldcn.dev/github/license/trvny/feedseek.svg?variant=branded&size=xm&mode=light&theme=neutral&font=jetbrains-mono)](https://spdx.org/licenses/MIT)    [THIRD_PARTY_NOTICES](docs/THIRD_PARTY_NOTICES.md)

## 📰 小新闻

<!--README_FEED:START-->
- [Czy kolejne szkoły podzielą los Paczółtowic? Demografia nie pozostawia złudzeń - krzeszowiceone.pl](https://news.google.com/atom/articles/CBMixgFBVV95cUxPNjRkU0kwZjlyX2lQb3k2X3I3N0s4MVRsM1JLRlE4LXJacU1hODNlblN6Z1JZdVJ5Smx6NFcwVUxfS09GQ3FIbi12WXptbTNiYmlabUQxWVFUUXp5cEJFYm9fc3hJX1lUNkgySGZkbmRxSUVvWmxjZ1BoU3JtN1VOZXlhdU9oSkpSbEhvYl9Fb1A4UGhjUGpPZjRGWXVaVXNNN3h1eG1wUXJSVzR2X0RaR1R4MExKVnoteVBnY1NKbDRfRzNjSnfSAcsBQVVfeXFMTmc3SXRVeE14WGJiOG96TzI3WWpqRElVS2FDb3U1TGk1VC1EbHptd05WVloxYUpCMzE5QXh2V0dzQ3JCR3NWZlhfWm5GWGhWcDhQTW5MRzhUc2tDN09mcVEyN2s5bkhJWGpBaHVVcTU3bWduam1nMV9OamNXR01scjlGNTRfSVpsRFRJX3FySDN4eENKNWNOeU04UloxRzQ0TWVPRU9OamNlbzMtdUsxSnhrU2s3MXBPODFQYVlIeXdkMGp6VzFXS1l3LXM?oc=5)
- [Longest field goals in NFL history: Updated list of records, distances for kicks made and attempted](https://www.sportingnews.com/us/nfl/news/longest-field-goals-nfl-history-records-distances/1b5f7406d686287d9f3c1821)
- [Pieszy przechodził przez autostradę. Śmiertelny wypadek na A4 - WP Wiadomości](https://news.google.com/atom/articles/CBMirgFBVV95cUxPLWhnRDhMVmI4T0dhWGZmWk1Beml1eEkwbGk2cjAzaEVXNW1BcDl6OFBQRVl5YnkyaTFCQ01ieVQ4NF9sNF9FRjhRMnI1SV9BNVRzY290WlBZQ3B6RlVPbHdCajg1NlRCTkUyRlBnMnUyMHViV3Zhal9ERWd6czRaV1IxME9fVnNaNmh3eEhoZjJWQnFGTWdONkFsUTlNZFE5S1R3Y01nV0tIYTVidVE?oc=5)
- [Why Zach Ertz and Nick Sirianni haven’t spoken since Eagles’ receiving record controversy](https://www.sportingnews.com/us/nfl/philadelphia-eagles/news/zach-ertz-nick-sirianni-havent-spoken-receiving-record-controversy/60604134d30942a7300dd695)
- [2027 PDC Darts World Championship Day 14 third round Live results, scores, schedule and bracket](https://www.sportingnews.com/us/darts/news/2027-pdc-darts-world-championship-day-14-live-results-scores-schedule/31e48ee1c2f09de7ba468eb7)
- [Google says it’s adding guardrails to prevent Gemini from weakening cryptography](https://techcrunch.com/2026/12/27/google-says-its-adding-guardrails-to-prevent-gemini-from-weakening-cryptography/)
<!--README_FEED:END-->

## 💬 抽屉里的引语

<!-- markdownlint-disable MD033 -->
<!--STARTS_HERE_QUOTE_README-->
<i>❝“Getting information off the Internet is like taking a drink from a fire hydrant.”— Mitchell Kapor❞</i>
<!--ENDS_HERE_QUOTE_README-->
<!-- markdownlint-enable MD033 -->

## 其他项目

[![kanarek](https://raw.githubusercontent.com/trvny/.github/main/assets/profile/pin-kanarek.svg)](https://github.com/travnie/kanarek) [![tvpi](https://raw.githubusercontent.com/trvny/.github/main/assets/profile/pin-tvpi.svg)](https://github.com/trvny/tvpi)
