# VPN Status RU: which VPN protocols are blocked in Russia

A reference on which VPN protocols are blocked in Russia, when and how. Every event has a date and a source link,
and the history is kept in this repository.

Maintained by [vpnzamer](https://vpnzamer.com/), a VPN service rating. Here vpnzamer checks which VPN protocols
work on Russian networks and keeps a timeline of blocking.

[Русский](README.md) · [Timeline (RU)](docs/timeline.md) · [Measurement methodology](METHODOLOGY.md)

## Summary

| Protocol | What is known |
|---|---|
| VLESS + Reality | Blocked in waves since November 2025; stopped working on wired networks on 17–18 Feb 2026 |
| AmneziaWG | Signature-based blocking, applied per region and provider; a wave on 25 Jul 2026 |
| Hysteria 2 | Depends on how the operator treats UDP and QUIC |
| Trojan | No dated measurements found in open sources |
| Shadowsocks | Blocked since October 2023 |
| WireGuard | Mass blocking since August 2023 |
| OpenVPN | Mass blocking since August 2023 |

Protocol pages and the full timeline with sources are in Russian, in `docs/`.

## Not here

No setup guides, configs, keys or server addresses. The project does not compare or sell VPN services.

## License

Code: [MIT](LICENSE). Texts and data: [CC BY 4.0](LICENSE-DATA.md).
