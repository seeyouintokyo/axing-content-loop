# DNS 解析记录

域名：example.com（已在阿里云备案）。

- **DNS 托管在哪家**：阿里云云解析（Alidns）。NS 记录：`vip1.alidns.com`、`vip2.alidns.com`（2026-11-18 用 `dig NS example.com` 实测）。
- **是否有泛解析 `*.example.com`**：**没有**。实测 `dsh-wildcard-probe-9281.example.com` 无任何 A 记录。每加一个子站都要单独加 A 记录。
- **ECS 公网 IP**：`SERVER_PUBLIC_IP`（实例 `ECS_INSTANCE_ID`，河源 cn-heyuan）。所有子域的 A 记录都指向它。
- 所有记录 TTL = 600 秒。控制台在阿里云「云解析 DNS → example.com → 解析设置」。

改任何记录前先问阿星。改完在这里更新，并写部署日志。

## A 记录（指向 ECS）

| 主机记录 | 类型 | 值 | 用途 | 状态 |
|---|---|---|---|---|
| @ | A | SERVER_PUBLIC_IP | 主域名 | 已有 |
| www | A | SERVER_PUBLIC_IP | 主域名 www | 已有 |
| home | A | SERVER_PUBLIC_IP | 主站（homepage，3000） | 已有 |
| liuyao | A | SERVER_PUBLIC_IP | 六爻算卦站（静态） | 已有 |
| xmas | A | SERVER_PUBLIC_IP | 圣诞作品（xmas-2026，3100） | 已有（2026-11-18 阿星添加，TTL 600） |
| redtool | A | SERVER_PUBLIC_IP | RedTool 技术支持页（原主域名上的静态站） | 已有（2026-11-20 阿星添加） |
| tech2card | A | SERVER_PUBLIC_IP | 其他子站 | 已有 |
| jarvis | A | SERVER_PUBLIC_IP | 其他子站 | 已有 |
| red | A | SERVER_PUBLIC_IP | 其他子站 | 已有 |
| prompt | A | SERVER_PUBLIC_IP | 其他子站 | 已有 |
| lab | A | SERVER_PUBLIC_IP | lab 静态子站（4 个数据小作品） | 已有（2026-11-27 阿星确认后经 Alidns API 添加，TTL 600，RecordId <RECORD_ID>） |

（以上为 2026-11-18 通过 Alidns API `DescribeDomainRecords` 实读，共 25 条记录，其余是 TXT 校验和 `photo` 的 NS 委派。）

## 其他记录（只记录，不动）

- `photo` → NS 委派给 `ns1.alidns.com` / `ns2.alidns.com`（子域名另有托管）。
- 多条 `_dnsauth*`、`alidnscheck` TXT：阿里云证书/域名校验用。
- `@` → TXT `google-site-verification=...`：谷歌站长验证。

Cloudflare 上的预览用的是 `xmas-preview.pages.dev`，不需要解析记录。
