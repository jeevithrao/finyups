# FinYups master blueprint

## Profile and objectives
General global market intelligence first, with adaptive personalisation. India-resident, INR base, initial monthly budget below INR 1,000, mixed short/long horizon, flexible risk, passive income priority; Groww currently used but broker independence required. Never assume a user's actual portfolio exists.

## Phase 1 (implemented)
- Source catalog, fetch/cache, timestamps and source links, deterministic news prioritisation
- Market focus, allowlisted Telegram commands, persisted watchlist and briefing schedule
- General briefing for users with no holdings
- Offline fixture tests and documented setup

## Phase 2 — investment research (initial implementation)
- Implemented: optional Twelve Data catalog and split-adjusted daily series, exact venue resolution, historical returns/risk, common-date and INR price comparisons, optional SEC annual USD US-GAAP figures, manual fixed-rate bond yield calculator. Provider live access depends on credentials and plan. Remaining items below are not yet complete.
- Security master keyed by exchange, currency and symbol/ISIN; distinguish listing and underlying exposure.
- Validated provider adapters; evidence and coverage for historical adjusted total return, valuation, financial statements, dividend history, bonds, ETFs, funds, REITs.
- Search and asset-specific reports; compare peers, benchmarks and like-for-like periods. INR returns versus local currency. No invented missing metrics.
- Global region adapters; exchange sessions, calendars, currency, stale quote labels.

## Phase 3 — investment intelligence (initial implementation)
- Implemented: persisted scenario budget, income and capital-target scenarios, source-linked trailing distribution history with split checks, historical pattern indicator, SEC FY dividend coverage, explicit candidate comparison and configurable discovery universe, partial broker buy-cost and affordability models. Remaining items below are not yet complete.
- Income distributions and sustainability; distinguish coupon, YTM, distributions, realised income and capital appreciation.
- Budget and all-in fee feasibility, broker coverage and minimum purchase requirements.
- Evidence-based multidimensional scores; suppress scores if critical data missing.
- Scenarios, risk metrics and watchlist/portfolio-aware event alerting.
- Entity/event clustering, follow-up chains, novelty detection and configurable digests.

## Phase 4 — portfolio and monitoring (initial implementation)
- Implemented: separate manual real/paper ledgers with FIFO cost, paper funding and simulated cash, manually recorded income, partial-safe INR marks, private journal, personalized daily brief, one-shot daily-close price thresholds, opt-in follow topics and heuristic earlier headline linkage. Remaining portfolio items below are not yet complete.
- Optional portfolio import/manual entry; users without holdings always get general updates.
- Portfolio valuation, income calendar, watchlist, research journal, export and historical analytics.
- User-configurable briefing timing; persistent hosted service; monitoring, backups and retries.
- User privacy, API coverage and licensing checks, broker abstractions, no automated orders.
- Paper portfolio/backtests with costs, survivorship and look-ahead bias checks.

## Phase 5 — local dashboard and first-run experience (initial implementation)
- Implemented: local-only responsive browser dashboard, onboarding checklist, beginner glossary, contextual help, no-portfolio news, market switching, source-linked research and comparison charts, income scenarios, manual real/paper portfolio workflows, watch/follow/alert settings and text exports.
- Optional explicit linking to an allowlisted Telegram profile; standalone local profile otherwise. Shared SQLite and analysis engines; no browser API credentials.
- Remaining: production authentication, hosted scheduler, remote access, broker import/sync, comprehensive market data, richer reports and broader accessibility/usability testing.

## Phase 6 — adaptive forecasting and research breadth (initial implementation)
- Implemented: experimental 7/30 calendar-day price-return forecasting, historical chronology-based evaluation, no-change benchmark, shadow candidate estimates recorded before outcomes, outcome reconciliation and error journal, prospective model-selection gate, opt-in recurring forecasts, local dashboard and Telegram support, multi-period research comparison with explicit benchmark, additional official central-bank news sources.
- Remaining: validated cross-provider market data and broader regional coverage; comprehensive fundamentals and bond lookup; peer discovery using verified industry data; full income opportunity screening; stronger event ranking and source diversity; comprehensive out-of-sample/live model validation, richer features and model experiments; hosted scheduler and production authentication. No promised predictive edge or profitability.

## Phase 7 — designed workspace and deeper intelligence (initial implementation)
- Implemented: custom adaptive motion system and dark/light themes, editorial bento layout, pointer-responsive liquid field, reduced-motion setting, local licensed typography, browser fixtures; five-period SEC annual facts/financial ratios, illustrative DCF sensitivity, headline classification/relevance and related-headline navigation.
- Remaining: validated non-US fundamentals and financial statements; real market valuation using point-in-time verified earnings/shares/cash flows; macroeconomic time series; verified peer discovery; sentiment/causal testing and point-in-time news features; robust ML experiments; production deployment and live accuracy validation.

## Phase 8 — setup and deployment readiness (implemented, live activation pending)
- Guided private configuration, challenge-based private Telegram chat discovery, offline/live diagnostics, explicit test delivery, coordinated worker/dashboard startup, online SQLite backups, and a Linux user service with restart and private SSH dashboard access.
- Pending: user credentials, live authenticated tests, actual free VM availability/provisioning, and sustained delivery/forecast accuracy validation. Free global instrument coverage and always-on hosting are not guaranteed.

## Phase 9 — card-free serverless transition (stage 1 implemented)
- Opt-in GitHub Actions workflow for general scheduled morning/evening/weekly Telegram news, with a manual dispatch test and secret-only recipients. No cloud portfolio state is uploaded.
- Pending: live private credential activation and delivery verification; Telegram webhook interactions, durable private database and forecast scoring migration. Scheduling is best effort, not always-on polling.

## Phase 10 — Cloudflare interactive beta (implementation, live activation pending)
- Authenticated private Telegram webhook, D1 profile/watch/budget/pause persistence and cached briefings, exact-listing search, recent daily history and common-date price comparison; optional authenticated GitHub briefing bridge.
- Pending: live free-tier tests, advanced portfolio and forecast state migration, automated forecast evaluation, dashboard synchronization and research parity. Existing local Python features remain intact.

## Phase 11 — persistent cloud portfolio and forecast lab (implemented; deployment pending)
- New additive D1 migration: isolated real/paper manual trades, INR cash-flow and FIFO accounting, latest-entry voiding, atomic share balance protection; no live prices, paper cash balances, income ledger or local database import.
- Experimental 7/30-calendar-day price-level forecasts: no-change and capped recent drift estimates saved before outcomes, conservative completed-close matching, baseline revision checks, actual and error journal. Select drift only after at least 10 non-overlapping matching past scores and >10% improvement in mean absolute percentage error; no learned predictive edge assumed. Cloud model differs from the more advanced local engine.
- Existing GitHub briefing workflow now checks at most one due outcome per unpaused chat per run. Provider outages or missing target prices remain unscored; daily news delivery is independent. No automatic forecast renewal or automatic orders.
- Added close range and maximum observed close drawdown to cloud price reports. Advanced fundamentals, bonds, income reports, hosted dashboard/authentication, local data import and portfolio-aware briefings remain pending.

## Phase 12 — cloud research, income and private dashboard view (implemented; deployment pending)
- Enriched price research (30/90 calendar-day samples, close drawdown/variability, identity, same-currency return gap); optional raw ex-date distribution events only when the provider verifies identity and entitlement. No unsupported yield, issuer financial statements or actual bond quotes.
- Manual real/paper net payouts and monthly/calendar-year/all-time reports, corrections, scenario income/target, fixed-rate bond math and broker-independent affordability with user-entered fees/FX. No paid dependency for manual tools.
- Scheduled news prioritizes up to two open real-holding ticker matches plus one income topic, then general market/watch headlines. Only up to 20 listing identifiers go through the private bridge, never balances/quantities/paper holdings. Preferences independently toggle the two focuses. Ticker matching is deliberately conservative and not issuer mapping or price monitoring.
- Optional local dashboard read-only cloud view, explicit server-side bridge authentication and chat allowlist; local SQLite remains separate. No hosted public dashboard, write synchronization or broker integrations.
- Remaining: verified global issuer fundamentals, bond/ETF specifics, corporate-action-adjusted income yields, cloud live portfolio valuation, automated renewal and stronger forecast validation, and secure hosted multi-device account access.

## Phases 13–20 — consolidated cloud upgrade (implementation tested locally; production rollout pending)
- **13 Monitoring:** completed-close and aligned FX marks for one position per request, cached covered-subset INR valuation, automatic idle-slot real-position refresh, one-shot user-entered thresholds. No tick-level live or corporate-action reconciliation; stale or unmatched marks are withheld. Alerts are best effort and delivery ambiguity is visible, not blindly retried.
- **14 Research:** common-date INR comparisons, 30/90 calendar-day price history, optional asynchronous SEC annual US-GAAP reports via existing Python adapter, verified trailing reported yield only with positive events, fresh full price lookback and split checks. Bond lookup links and fixed-rate calculator; no live individual bond quotes, comprehensive global fundamentals or verified peer industry database.
- **15 Income and discovery:** market-filtered listing search, budget fit comparison of two user-selected listings, price/FX-based income scenarios with user-entered yield/fee assumptions, manual net income journal. No guarantee or income ranking from missing data; actual dividend and split coverage may require provider entitlement.
- **16 Forecasting:** opt-in recurring forecasts, one due evaluation and one eligible renewal per scheduled slot, prospective errors by horizon, separate small-sample historical walk-forward diagnostics. The original flat/drift selection gate is unchanged; no proven edge, ML retraining or trading simulation.
- **17 News:** followed topics, exact headline fingerprint suppression for recently confirmed deliveries, earlier matched headline context with explicit keyword-only linkage, general news retained. No feed completeness/causal claim.
- **18 Broker:** changeable manual broker preference, two user-input buy-cost scenarios, verified historical FX conversion. No live broker price schedules, connection or orders.
- **19 Hosted workspace:** same Worker origin at /app, Telegram-generated one-use pairing code (10 min), hashed credentials, expiring Secure HttpOnly SameSite Strict session, fixed allowlisted operations with change confirmation and idempotency, separate local dashboard preserved. Responsive layout and reduced-motion aware pointer effect. Browser CI added; live browser deployment pending.
- **20 Recovery and reliability:** per-chat paginated private JSON export, platform automatic D1 Time Travel on supported production databases, explicit bounded provider payloads, no redirects, authenticated status, regression tests and browser smoke in CI. Export is non-atomic and not an automated off-platform backup. No production security certification, SLA or load test.
- Remaining external gates: deploy additive migration, authenticated real-account smoke tests, actual free-tier CPU/subrequest/API entitlements and sustained delivery validation; optional SEC contact secret. Paid access, broader fundamentals/issuer mapping, bond quote feeds, broker integration, live tick data and independent long-term backups require separate decisions. No secrets changed.

## Acceptance gates
Tests use fixtures and explicit timestamps; external provider integration tests separate from unit tests. Compare calculations against known references. Show source provenance, age, data omissions and fee assumptions in reports. Do not claim regulatory compliance without review. Paid data coverage and applicable redistribution rights must be verified before rollout.
