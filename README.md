# 动手学图论 · 英中对照版 (`vertex.degree`)

Mikhail Lavrov 开放获取图论入门教材 [*Graph Theory* (`vertex.degree`)](https://vertex.degree/) 的单文件便携英中对照阅读版。

- **在线阅读**：https://vertex.neepoo.dev
- **便携单文件**：[index.html](./index.html)（内嵌全部插图与 MathJax 公式引擎，可直接离线在浏览器打开）

## 目录结构

- `index.html`：构建产出的自包含英中对照阅读器
- `work/`：原文抓取、段落切分、简体中文翻译 JSON、术语表与单文件打包脚本（`build.py`）
- `cloudflare.config.ts` / `package.json`：Cloudflare Workers Static Assets 部署配置

## 构建与部署

```bash
# 重新打包单文件英中对照阅读器
python work/build.py

# 同步并部署至 Cloudflare Workers Static Assets (https://vertex.neepoo.dev)
pnpm install
pnpm deploy
```

## 版权与许可协议

- 原书内容源自 Mikhail Lavrov 的 [*Graph Theory*](https://vertex.degree/)，采用 **[CC BY-SA 4.0（知识共享署名—相同方式共享 4.0 国际许可协议）](https://creativecommons.org/licenses/by-sa/4.0/)** 发布；本英中对照译本延续相同 **CC BY-SA 4.0** 许可协议。
- 内嵌的 MathJax 3.2.2 采用 Apache License 2.0（详见 `work/source/mathjax-LICENSE`）。
