# Raio-X Parlamentar (summary in English)

**Live:** [raio-x-parlamentar.vercel.app](https://raio-x-parlamentar.vercel.app) (all 513 sitting deputies; API docs at [raio-x-parlamentar-api.vercel.app/docs](https://raio-x-parlamentar-api.vercel.app/docs)). The interface is in Portuguese.

An expert system that gathers what is public about Brazilian federal deputies (votes, bills, expenses,
amendments, campaign donations, companies, sanctions) and explains it in plain Portuguese. Each
conclusion shows how it was derived and how certain it is (certainty factors, forward and backward
chaining, rules in YAML). The code is MIT licensed.

> **This is not an accusation; it is what public data shows.** Pending lawsuits are never treated as
> guilt (guardrail R08) and symbolic votes are never counted as individual votes (guardrail R02).

## Quick start
Requirements: Python (3.11+ supported, 3.12 recommended) with uv, Node 22 with pnpm 12.
```
git clone https://github.com/luisfelipesb9/raio-x-parlamentar-aberto.git
cd raio-x-parlamentar-aberto
make setup
make demo    # builds the fictional database, offline (see docs/demo.md)
make test
```
Then, in two terminals, `make dev-demo` (API on the demo database, with the demo salt already set) and
`cd web && pnpm install && pnpm dev` (site). To serve another database use `make dev` with `RAIO_X_ID_SALT`
and `RAIO_X_DB` set: the API refuses to start without the salt.

Coverage: the 513 sitting deputies, with 2025 votes only, quota expenses (CEAP) from 2023 to 2025 and the 2022 election. The Brazilian Revenue Service (companies and partners) is ingested from the monthly open CNPJ files (2026-11 snapshot, current partners only). R06b yields 41 low-certainty hints (not an accusation or proof; namesakes are possible); confirmed R06 still yields none because partner CPFs are published masked; R09 only runs on demand (backward chaining).

Full documentation is in Portuguese: see the [main README](README.md).
