<div align="center">

<img src="assets/banner-feedseek.svg" alt="Feedseek" width="960">

<img src="assets/icons/favicon-96x96.png" alt="Feedseek" width="96">
</div>

> [!WARNING]
> ⚠️ 公开订阅源：`https://rss.bartek.lol/{feed}.xml`。GitHub Pages 为后端；旧订阅地址仍可用。

<div align="center">

# Feedseek :satellite:

**自动更新并增强 RSS/Atom，每个来源配有一个面向 LLM 的 JSON Model Feed。既补齐缺失的 feed，也改善已有原生 feed。**

[![feeds](https://img.shields.io/badge/feeds-118-d6541a?style=flat-square&logo=rss&logoColor=white)](feeds.yaml) [![CI](https://img.shields.io/github/actions/workflow/status/trvny/feedseek/update-feeds.yml?label=CI&logo=githubactions&logoColor=white&style=flat-square)](https://github.com/trvny/feedseek/actions/workflows/update-feeds.yml) [![pages](https://img.shields.io/github/deployments/trvny/feedseek/github-pages?label=pages&logo=github&logoColor=white&style=flat-square)](https://rss.bartek.lol/) [![last commit](https://img.shields.io/github/last-commit/trvny/feedseek?color=d6541a&logo=git&logoColor=white&style=flat-square)](https://github.com/trvny/feedseek/commits/main) [![license](https://img.shields.io/github/license/trvny/feedseek?color=d6541a&logo=opensourceinitiative&logoColor=white&style=flat-square)](https://spdx.org/licenses/MIT)
<a href="https://deepwiki.com/trvny/feedseek"><picture><source srcset="https://img.shields.io/badge/DeepWiki-trvny%2Ffeedseek-blue.svg?logo=data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACwAAAAyCAYAAAAnWDnqAAAAAXNSR0IArs4c6QAAA05JREFUaEPtmUtyEzEQhtWTQyQLHNak2AB7ZnyXZMEjXMGeK/AIi+QuHrMnbChYY7MIh8g01fJoopFb0uhhEqqcbWTp06/uv1saEDv4O3n3dV60RfP947Mm9/SQc0ICFQgzfc4CYZoTPAswgSJCCUJUnAAoRHOAUOcATwbmVLWdGoH//PB8mnKqScAhsD0kYP3j/Yt5LPQe2KvcXmGvRHcDnpxfL2zOYJ1mFwrryWTz0advv1Ut4CJgf5uhDuDj5eUcAUoahrdY/56ebRWeraTjMt/00Sh3UDtjgHtQNHwcRGOC98BJEAEymycmYcWwOprTgcB6VZ5JK5TAJ+fXGLBm3FDAmn6oPPjR4rKCAoJCal2eAiQp2x0vxTPB3ALO2CRkwmDy5WohzBDwSEFKRwPbknEggCPB/imwrycgxX2NzoMCHhPkDwqYMr9tRcP5qNrMZHkVnOjRMWwLCcr8ohBVb1OMjxLwGCvjTikrsBOiA6fNyCrm8V1rP93iVPpwaE+gO0SsWmPiXB+jikdf6SizrT5qKasx5j8ABbHpFTx+vFXp9EnYQmLx02h1QTTrl6eDqxLnGjporxl3NL3agEvXdT0WmEost648sQOYAeJS9Q7bfUVoMGnjo4AZdUMQku50McDcMWcBPvr0SzbTAFDfvJqwLzgxwATnCgnp4wDl6Aa+Ax283gghmj+vj7feE2KBBRMW3FzOpLOADl0Isb5587h/U4gGvkt5v60Z1VLG8BhYjbzRwyQZemwAd6cCR5/XFWLYZRIMpX39AR0tjaGGiGzLVyhse5C9RKC6ai42ppWPKiBagOvaYk8lO7DajerabOZP46Lby5wKjw1HCRx7p9sVMOWGzb/vA1hwiWc6jm3MvQDTogQkiqIhJV0nBQBTU+3okKCFDy9WwferkHjtxib7t3xIUQtHxnIwtx4mpg26/HfwVNVDb4oI9RHmx5WGelRVlrtiw43zboCLaxv46AZeB3IlTkwouebTr1y2NjSpHz68WNFjHvupy3q8TFn3Hos2IAk4Ju5dCo8B3wP7VPr/FGaKiG+T+v+TQqIrOqMTL1VdWV1DdmcbO8KXBz6esmYWYKPwDL5b5FA1a0hwapHiom0r/cKaoqr+27/XcrS5UwSMbQAAAABJRU5ErkJggg==" type="image/svg+xml"><img src="https://deepwiki.com/badge.svg" alt="Ask DeepWiki"></picture></a>  
[![Web reader](https://img.shields.io/badge/Web%20reader-open-222222?style=flat-square&logo=githubpages&logoColor=white)](https://rss.bartek.lol/reader/)  
[![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/) [![uv](https://img.shields.io/badge/uv-DE5FE9?style=flat-square&logo=uv&logoColor=white)](https://docs.astral.sh/uv/)

[Polski](README_pl.md) · [English](README.md) · **简体中文**  

[**:satellite: Feeds**](https://rss.bartek.lol/) · [**:book: Reader**](https://rss.bartek.lol/reader/) · [**:card_file_box: Registry**](feeds.yaml) · [**:robot: LLMs**](docs/model-feeds.md) · [**:compass: Internals**](docs/)  

</div>

Feedseek 会发现已有 feed，或在必要时构建新的 feed；随后统一条目格式、去重，并通过 GitHub Pages 发布结果。计划工作流每两小时刷新来源，同时把单个来源的故障隔离开，避免一个网站出问题拖垮全部 feed。

Feedseek 不只是为没有 feed 的网站生成替代品。原生 RSS/Atom 是很有价值的上游输入，但并不是不可改动的最终产品：只要源数据允许，Feedseek 就会继续规范化和增强它，生成更稳定、更完整、语义更丰富、兼容性更好的 feed，并在 XML 旁只发布一个 `feed_<name>.json` Model Feed，包含规范化纯文本、规范链接、日期和内容类型标记，供 LLM 与 agent 直接使用。它取代了之前分别发布的 JSON Feed 1.1 和 `.model.json` 文件。

目标是在源数据允许的范围内尽可能充分利用 RSS、Atom 和 JSON Feed 的能力，包括稳定的条目标识、规范链接、可信的发布时间与更新时间、有用的元数据、来源信息、分类和媒体。抓取器和 API adapter 用来补齐原生来源留下的缺口。失败或空的抓取结果不会覆盖最后一次成功生成的 feed。

灵感来自 [Olshansk/rss-feeds](https://github.com/Olshansk/rss-feeds) 与 [rss-bridge/rss-bridge](https://github.com/rss-bridge/rss-bridge)。

## Feeds [![XML](https://img.shields.io/badge/XML-005FAD?logo=xml&logoColor=fff&style=plastic)](https://www.w3.org/XML/)

Feed 列表会持续变化，因此中文 README 不复制整张动态表。当前完整清单请直接查看：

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
- [MiniMax M4: The Intelligence Frontier Under Compute Constraints](https://www.minimax.io/blog/m4)
- [Wsparcie dla szpitala w Oświęcimiu. Powiat przekazał dotację na dwie inwestycje - Gazeta Krakowska](https://news.google.com/atom/articles/CBMivwFBVV95cUxNVDZUZjZtdUN1dTRyMVY4WHktMWNFQ3llcG1EeFo0ZVh0M2szQm02bTA5NWstNkpyUUJRV2VGRlBKU0w4UFRudW5VMHlSaEFMd29MQ3VndFRrRlR4M3k1clJCX2ViOUJYd2RWYmlSNC15S0ZmOHlZeUNLYk81SUdWbV9idlU2cGJoUmtlc3IwVXprZkR3ZVF0alRlQm9RSU1BakloREU5YzBEQ2E3ODZYdEljSzd2QmNkbjFRdmx2UQ?oc=5)
- [WhatsApp utrudni życie nieznajomym. Świetna funkcja trafi wkrótce do komunikatora](https://antyweb.pl/whatsapp-utrudni-zycie-nieznajomym-swietna-funkcja-trafi-wkrotce-do-komunikatora)
- [Duże zmiany w centrum Chrzanowa. Nowa droga, parkingi i plany budowy mieszkań - Radio Kraków](https://news.google.com/atom/articles/CBMiwwFBVV95cUxOSFhXVnVfT3lmMDU4cUYteUJtVUVLMFNZOERPWnhCZERnWDdIMTZRcW5BXzA3cDF5OHV1SUVUMmpPM2Y5NDVsN0RQOERTeklRSjNFOU8wN2tkandwdElBaTVlc1UwX24xVXZLcHdKd18xLUZ1QWkwVnBjWTFCVzYzSXJUOTNfRlVVeE53UGFzeEFoTk9KN2g2WUFybVpfWFdJVWloV0J3Z2pGcW5CNE5TWGFpLTZUYm1kZk1OV1lpRjR1aHc?oc=5)
- [Na tę grę czekaliśmy ponad cztery lata. EA pokazało Marvel’s Iron Man](https://antyweb.pl/na-te-gre-czekalismy-ponad-cztery-lata-ea-pokazalo-marvels-iron-man)
- [Podziemny Olkusz zaprasza na Barbórkowy weekend. Atrakcje dla całych rodzin - Radio Kraków](https://news.google.com/atom/articles/CBMivwFBVV95cUxQM2h6aWlqMXVRTEtZTXVLa3RMakM3Y2RtOXNNV295T3g4OGVRREdiRWh6UW41alIwd2pZRHhLX0t2U2JzOENjeXpBb0dFRlJ3V01adklpekYwOFFwTldVSHpsYmNaanVsV1VwQjB4Tzd4azhGVVdBTWpPYXdLWnZNQWF2aWdUMnJHblBwUW9uU25QRTRER3ZXMkZtbmlsLTZwV2pqTzFKM2UwYmJDWG9ZS0laSjA0RUdwR0p3cng4QQ?oc=5)
<!--README_FEED:END-->

## 💬 抽屉里的引语

<!-- markdownlint-disable MD033 -->
<!--STARTS_HERE_QUOTE_README-->
<i>❝Amazon was a hard cover book seller, but actually now sells more e-books than hard covers❞</i>
<!--ENDS_HERE_QUOTE_README-->
<!-- markdownlint-enable MD033 -->

## 其他项目

[![kanarek](https://raw.githubusercontent.com/trvny/.github/main/assets/profile/pin-kanarek.svg)](https://github.com/travnie/kanarek) [![tvpi](https://raw.githubusercontent.com/trvny/.github/main/assets/profile/pin-tvpi.svg)](https://github.com/trvny/tvpi)
