# CFOCoPilot MCP Server v1.0.0

**AI Finance Autopilot MCP Server — 12 tools for EU tax compliance, XRechnung/ZUGFeRD invoicing, VAT validation (VIES), IBAN checks, FX rates (ECB), cashflow forecasting, financial KPIs. No API keys needed.**

Port 12201 | Part of [ToolOracle](https://tooloracle.io) & [FeedOracle](https://feedoracle.io) Infrastructure

## Quick Connect

```bash
# Claude Desktop / Claude Code
claude mcp add cfocopilot https://tooloracle.io/cfo/mcp

# Or use directly
curl -X POST https://tooloracle.io/cfo/mcp/ \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

## 12 Tools

| `vat_validate` | Tool 1 |
| `vat_rates` | Tool 2 |
| `iban_validate` | Tool 3 |
| `tax_calendar_de` | Tool 4 |
| `invoice_generate` | Tool 5 |
| `invoice_validate_xr` | Tool 6 |
| `reverse_charge_check` | Tool 7 |
| `dunning_generate` | Tool 8 |
| `credit_note_generate` | Tool 9 |
| `fx_rates` | Tool 10 |
| `cashflow_forecast` | Tool 11 |
| `financial_kpis` | Tool 12 |

## Endpoints

| Endpoint | URL |
|----------|-----|
| MCP (StreamableHTTP) | `https://tooloracle.io/cfo/mcp/` |
| MCP (FeedOracle) | `https://feedoracle.io/cfo/mcp/` |
| Health | `https://tooloracle.io/cfo/health` |

## Architecture

- **Transport**: StreamableHTTP + SSE (MCP Protocol 2025-03-26)
- **Auth**: x402 micropayments (USDC on Base) + Stripe subscriptions
- **Signing**: ECDSA ES256K — every response cryptographically signed
- **Platform**: Whitelabel MCP Platform v1.0

## Part of the ToolOracle Ecosystem

ToolOracle operates 81+ MCP servers with 824+ tools across:
- **Compliance & Regulation** — DORA, MiCA, NIS2, AMLR, GDPR, EU AI Act
- **Finance & Tax** — CFOCoPilot, TaxOracle, ISO20022Oracle
- **Legal** — LawOracle, LegalTechOracle, ContractOracle
- **Healthcare** — HealthGuard
- **Supply Chain** — SupplyChainOracle
- **Cybersecurity** — CyberShield, DORAOracle, TLPTOracle
- **HR** — HROracle
- **Blockchain** — 13 chains (ETH, BTC, Solana, Arbitrum, etc.)
- **Business Intelligence** — SEO, Leads, Reviews, E-Commerce

## License

Proprietary — © 2026 ToolOracle / FeedOracle. All rights reserved.
Contact: enterprise@feedoracle.io
