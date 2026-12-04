# Documentation map

- [Kakao Maps transient no-results retry](ax768-new-installation.md#kakao-maps-transient-no-results-retry-2026-12-02): up to three read-only searches before rejecting an address.
- [AX768 information new-address verification](../../docs/08-implementation/ax768-information-new-address-verification.md): live map candidate review and no-write ambiguity gate.

- [AX768 field-first information commands](ax768-information-update-workflow.md#field-first-kakao-command-format-2026-12-02): seven explicit `정보수정/<edit>/…` forms, including old-to-new address and guardian addition.

- [AX768 replacement S/N normalization](ax768-device-replacement.md#requested-sn-zero-padding-2026-12-01): accepts one to eight digits and matches the zero-padded eight-digit serial exactly.

- [AX768 광명 replacement row 34](ax768-device-replacement.md#광명-replacement-receipt-and-row-34-2026-12-01): roster status and date write, verified receipt and live-row reconciliation.

- [AX768 Google Sheets read timeout](ax768-google-sheets-read-timeout.md): 60-second read allowance, preserved mutation limits, verification and activation.

- [AX768 LLM subscriber identity review](ax768-subscriber-identity-review.md) covers model-decided name variants, removal of collection suffix rules, shared workflow integration, identity evidence and the reported loss-to-collection case.

- [AX768 LLM address typo correction](ax768-llm-address-typo-correction.md): shared subscriber-address workflow review, grounded same-name road candidates, canonical handoffs, API correction evidence, tests and activation.
  [Stable loss address routing](ax768-llm-address-typo-correction.md#stable-routing-for-loss-address-checks-2026-11-27) keeps different road spellings out of generic equivalence so they reach the name-grounded typo reviewer, with repeated-request regressions.

- [AX768 desktop response contract](ax768-desktop-response-contract.md): shared response formatting, receipt-gated success, structured failures, desktop parser checks and backend activation.

- [AX768 address decisions](ax768-unified-kakaotalk-api.md#address-decisions) covers LLM comparison, abbreviated apartment addresses, ambiguity and deployment.

- [Kakao worksheet commands, 2026-11-25](ax768-unified-kakaotalk-api.md#kakao-worksheet-commands-2026-11-25) covers all nine reply formats, signal holds, failure summaries and guardian messaging.

- [AX768 기기분실](ax768-device-loss.md) covers the regional loss records, master rename, model-generated issue summaries in Kakao replies and recovery.
  Missing Kakao receipt dates default to today in Asia/Seoul; explicit historical dates remain supported.

- [AX768 regional roster and AS targets](ax768-information-update-workflow.md#regional-roster-and-as-targets) lists the shared 울진 roster used by case 2.2 and the regional workflows, with their tabs and first data rows.

- [AX768 가입자신규설치](ax768-new-installation.md) covers consent OCR, authenticated master-page parcel and postal-code lookup, regional inventory and roster history, gender recorded as 남/여 in all regional rosters, master subscriber registration, device selection by S/N, home installation, guardian linking, signal checks and retry timing, ordered Kakao items and frontend SMS outcomes.
  [Map-derived region and address](ax768-new-installation.md#map-derived-region-and-address-2026-11-30) types the supplied address into Kakao Map, infers a missing municipality from a unique result and applies rule 16's regional formatting before registration.
  Inputs accept a four-digit S/N suffix resolved uniquely to the inventory's full serial, and subscriber/guardian phones with or without hyphens.
  [Input serial zero-padding](ax768-new-installation.md#input-serial-zero-padding-2026-11-30) normalizes one-to-eight-digit input before exact inventory lookup.
  [Master and signal serial padding](ax768-new-installation.md#master-and-signal-serial-padding-2026-11-30) compares both serials at eight digits and searches padded and unpadded master records.
  [Formula-backed roster devices](ax768-new-installation.md#formula-backed-roster-devices-2026-11-30) preserves S/N and IMEI lookup formulas and verifies their results after inventory updates, before master registration or SMS.
  [Roster response size](ax768-new-installation.md#roster-response-size-2026-11-30) splits oversized empty-row reads while retaining full-row checks.
  [Update-log item 16](ax768-new-installation.md#address-search-before-insertion-item-16-2026-11-30) adds Kakao Maps browser lookup before insertion, verified 읍/면/동, regional address formatting and separate master unit details.

- [AX768 fault confirmation](ax768-fault-confirmation.md) covers serial matching, fault categories, register writes and activation.

- [AX768 installation confirmation](ax768-installation-confirmation.md) covers the read-only regional roster lookup, result states and activation.

- [AX768 device replacement](ax768-device-replacement.md) covers regional records, the IMEI-based signal check, old/new inventory transfer, master installation, recovery and activation. A [verified missing AS case](ax768-device-replacement.md#verified-absence-of-an-as-case-2026-12-01) uses the existing `AS 시트 기재 : 패스` completion reply; the backend accepts the verified 광명 roster update. The November 30 corrections remove the sender requirement, use the old device’s E installer for replacement ownership, and permit an inventory subscriber-name difference when S/N and IMEI match the roster. The [guardian correction](ax768-device-replacement.md#roster-guardian-precedence-2026-11-30) uses roster contact details when old inventory data conflicts.

- [AX768 device collection](ax768-device-collection.md) covers the order-independent No. 6 commands, subscriber and device lookup, regional sheet targets, verified master service termination, tests and activation. [Update log row 33](ax768-device-collection.md#collection-continues-when-the-as-sheet-is-unavailable-2026-12-01) makes AS the final independent stage so an AS outage does not stop roster, inventory or Master service termination. The November 27 corrections preserve the installer from E, clear E–K across regions, remove the unsupported fault-column requirement, and skip guardian operations for an explicitly empty guardian list.
  Master updates use `가입자명_회수완료` and the dated visit/reason/S/N note while preserving existing history.
  Master device checks also accept leading-zero S/N padding (`2208` = `00002208`), while retaining device ID and IMEI verification.
  [Shared guardians](ax768-device-collection.md#shared-guardian-handling-2026-11-27) no longer block collection: unlink only the target subscriber and retain the guardian account while other subscribers remain linked.
  [Multiple guardians](ax768-device-collection.md#multiple-guardian-collection-2026-11-30) are processed individually by ID, with remaining-link checks and bounded partial-progress receipts.
  [Missing roster S/N](ax768-device-collection.md#master-serial-fallback-2026-11-30) is resolved from a name/address-matched master device, with inventory validation and no roster backfill.
  [Roster column completion](ax768-device-collection.md#missing-roster-columns-and-receipt-dates-2026-11-30) adds regional recovery/date fields, installation-count branches and capture-date transport.
  [Formula identity readback](ax768-device-collection.md#formula-identity-readback-2026-11-30) handles device lookup recalculation with bounded reads, preserved formula/identity checks and cell-specific failure reasons.

- [Weekly reporter sleep patterns](ansimk-weekly-reporter-implementation.md#weekly-sleep-patterns-2026-11-23) covers the nightly source, grading, JSON cards and summary.

- [AX768 agent-interpreted structured requests](ax768-structured-capture-requests.md): semantic action decisions, full registered names, grounded API fields, tests and activation.

- [AX768 unified KakaoTalk API](ax768-unified-kakaotalk-api.md): action dispatch, shared subscriber road-address matching, server-owned replies, auto-run capture integration, validation and activation.

- [Device workflow first-line notes and address matching](device-workflow-first-line-notes-and-address-matching.md): 일반 사항 newest-first history, known region-prefix equivalence, receipt validation, tests and activation.

- [Location-change master notes after an AS error](device-workflow-first-line-notes-and-address-matching.md) covers partial outcomes, visit text and readback.

- [Device workflow appended general notes](device-workflow-append-general-notes.md): Name/address matching, preserved history, duplicate prevention, desktop compatibility gate, tests and activation.

- [AX768 information update workflow](ax768-information-update-workflow.md): The eight-case instruction tab, multi-field header-grounded roster edits, subscriber Master corrections, guardian contact across roster/inventory/Master with guide SMS, guardian relationship and addition, matching AS cases, verified stages and activation.

- [AX768 information extraction](ax768-information-extraction.md): Workflow-specific agent analysis, source-grounded fields, chat sender/subject separation, OCR noise filtering, cancellation, tests and runtime activation.

- [Device adjustment three-stage refactor](device-adjustment-three-stage-refactor.md): Input/action preservation, signal → optional AS → master-page routing, skip causes, and validation.

- [Device adjustment member-note step](device-adjustment-member-note-step.md): Version 5 signal/optional AS/member replacement sequence, action/date policy and validation.

- [AX768 member general-note Test case](ax768-member-general-note-test.md): Unique member matching, full-field replacement, private login, verified receipts and activation.

- [AX768 Korean image input](ax768-korean-image-input.md): Local Korean OCR, enhanced images, editable structured fields and page-scoped validation.

- [Device adjustment signal gate](device-adjustment-signal-gated-workflow.md): AS-derived name-only address, verified roster IMEI columns, spaced-name regression checks, signal-before-write policy, result receipts and v4 activation.

- [AX768 workflow selection](ax768-required-workflow-selection.md): required workflow picker, upcoming options, compact layout and validation.

- [AX768 IMEI signal case](../workflows/ax768/README.md#imei-test-case): roster IMEI lookup, authenticated signal check, private sessions and connected/disconnected messages.

- [AX768 AS completion](ax-agents-architecture.md#ax768-as-completion-update-2026-11-04): verified S/X/Y update after AS matching, Korea date and conditional completion text.

- [AX768 automatic region](ax-agents-architecture.md#ax768-automatic-region-from-ordered-rosters-2026-11-04): all requests search the rosters in order; no manual region input.

- [AX768 unified roster and AS workflow](ax-agents-architecture.md#ax768-unified-roster-and-as-workflow-2026-11-04): ordered lookup, unique typo correction, optional region, progress and stage receipts.

- [AX768 search-only update](ax-agents-architecture.md#ax768-searches-without-highlighting-2026-11-04): all numbered cases now find rows without yellow formatting; older runtimes are blocked by the web API.

- [AX768 browser case workspace](../../docs/08-implementation/ax768-case-workspace.md): admin case input, loading, normalized results, session history and private runtime setup.

- [AX768 comma-separated AS highlighting](../workflows/ax768/README.md#comma-separated-as-lookup):
  case 6.3 finds the latest AS name/address row and applies yellow background.

- [AX768 comma-separated roster lookup](../workflows/ax768/README.md#comma-separated-roster-lookup):
  case 6.2 parses address, name and request text, then returns the city and latest row.

- [AX768 AS signal-request highlighting](../workflows/ax768/README.md#as-signal-request-lookup):
  case 4.3 accepts address/name signal shorthand and highlights the latest AS row.

- [AX768 ordered user-sheet lookup](../workflows/ax768/README.md#ordered-user-sheet-lookup):
  case 4.2 searches 울진 → 광명 → 영덕, returning the city and latest matching row.

- [AX768 highlight completion warnings](ax-agents-architecture.md#ax768-saved-highlight-completion-with-warnings-2026-11-03):
  cases 2.2/2.3 complete when yellow is saved, with warnings for visible overrides.

- [AX768 formatting response-size fix](ax-agents-architecture.md#ax768-formatting-readback-size-fix-2026-11-03):
  background-only verification avoids oversized row formatting responses.

- [AX768 AS name/address matching](../workflows/ax768/README.md#as-sheet-name-and-address-search):
  case 2.3, bottom-up same-row matching and verified yellow row highlighting.

- [AX768 address search](../workflows/ax768/README.md#address-row-search):
  case 2.2, separate spreadsheet/tab configuration, address matching,
  and verified yellow highlighting of the bottom-most matching row.

- [AX768 name highlighting](../workflows/ax768/README.md#name-search-and-yellow-highlight):
  case 1.1 CLI selection, Korean signal-check shorthand, latest-row name matching,
  tab scope and verified yellow formatting.


- [October 26 previous-count correction](../playground/fix-oct26-previous-counts/README.md): copy October 19 saved actual counts into October 26 comparisons across local archive and production, with backups and verification.


- [Saved previous-week activity counts](ansimk-weekly-reporter-implementation.md#saved-previous-week-activity-counts-2026-11-02): copy motion and remote-control comparison totals from the preceding saved local report, missing-baseline policy, regression coverage and rollout.

- [Manual monthly risk copy](../playground/migrate/README.md): local archive to live dev or production through unified environment settings, preview and atomic commit.

- [Chat 50 MiB upload limit](../../docs/08-implementation/chat-upload-50-mib-limit.md): aligned frontend, backend, saved-file and agent limits.

- [AX768](../workflows/ax768/README.md): local-model Google Sheets tools, runtime
  skills, headless user OAuth setup, bounded execution, partial-failure recovery, and CLI.

- [Daily risk live database sync](daily-risk-live-dev-sync.md): sequential dev and production copies, commit-dependent success, month boundaries, validation and rollout checkpoints.

- [Unified agent environment](unified-environment.md): agents/.env as the single configuration source, namespaced production/development migration settings, notification configuration, and rollout.

- [Daily risk-count agent](../apps/daily_risk_scheduler/README.md): daily 05:15 Seoul archive reconciliation and production-container dev and production monthly copies to schema `ansimk`, idempotence, existing dev/production Compose integration, backend-queued Slack completion/failure status and replay.

- [October 12 count correction](../playground/fix-oct12-counts/README.md):
  preview and repair saved activity/remote-control counts using the following
  week's previous counts, with private backups and transaction checks.

- [Weekly Report Local Notification Coverage](../../docs/08-implementation/weekly-report-local-notification-coverage.md): local DB credentials for all Slack coverage reads, SSH bypass, validation, and notification recovery.

- [Weekly-report five-second progress logs](../../docs/08-implementation/weekly-report-five-second-progress-logs.md): generation counters, status polling, verification, and rollout.

- [Weekly-report device relationship fix](../../docs/08-implementation/weekly-report-device-relationship-fix.md): verified ward/location/device eligibility, failure cause, tests, deployment, and recovery.

- [Monthly risk day and recovery migration](../../docs/08-implementation/monthly-risk-count-migration.md):
  archived daily risk/recovery counts and arrays, transactional dev SSH copy,
  missing-ward skips, commands, and PostgreSQL verification.

- [Guardian template ID migration](../playground/migrate-guardian-template-ids/README.md):
  condition-verified legacy ID updates in local and live saved reports,
  read-only previews, private backups, conflict checks, and independent recovery.

- [Native Slack table review](weekly-report-native-table-review.md): full-information
  weekly comparison using documented Slack tables and the implemented backend
  native-block API.

- [Weekly-report completion notification](weekly-report-completion-notification.md):
  unified `agents/.env` enable flag and service credentials for scheduler/monitor,
  production DB completion, address-based regional coverage and device-disconnected
  skipped-report counts for two weeks,
  native Korean Slack tables preserving both weeks, all counts and missing-rate
  comparisons, backend Slack API configuration and independent retry.

- [Weekly-report retries and diagnostics](weekly-report-retries-and-diagnostics.md):
  bounded transient source retries, correlated JSON logs, verification and rollout.

- [Persistent AX chat history](../../docs/08-implementation/persistent-ax-chat-history.md): product-owned conversation storage, independent worker, server-loaded context, durable attachments and browser reconnection.

- [Weekly-report completeness](weekly-report-completeness.md): every eligible ward,
  excluding wards without linked devices, explicit `no_device` skips, matching coverage,
  no-data reports, strict batch completion, scheduler continuation, internal-only
  fallback metadata, verification, and rollout checkpoint.

- [Sumin](../workflows/sumin/README.md): Markdown/snippet support, Socket Mode file collection in every joined Slack channel, automatic bot/workspace discovery, single-workspace Nextcloud channel folders and path migration, model-directed metadata tools, multilingual mention search and Slack file attachments, durable recovery, and shared `AGENT_DATABASE_DSN` and `agent.sumin_*` tables, unified root Compose startup, and Nextcloud CA and TLS verification settings.

- [Chat session memory](chat-session-memory.md): per-conversation LangGraph threads, bounded history, streaming, session lifetime, and verification.

- [Weekly reporter schedule and migration](../apps/weekly_report_scheduler/README.md):
  Monday 04:00 Seoul generation, migration after committed local storage using
  the reporting Monday, production mounts, receipts, and recovery.

- [Weekly Reporter Selected-Ward Tests](../../docs/08-implementation/weekly-reporter-selected-ward-tests.md): comma-separated ward selection, ZIP-only output, validation, and rollout.

- [Weekly Report Five-ZIP Retention](../../docs/08-implementation/weekly-report-five-zip-retention.md): automatic ZIP cleanup, preserved report data, manual command, and rollout checks.

- [Weekly Reporter UI ZIP-only tests](../../docs/08-implementation/weekly-reporter-ui-zip-only.md): per-job persistence control for browser test exports.

- [Weekly-report database recovery](weekly-report-database-recovery.md): verified artifact recovery without regeneration, including explicit insert timestamps, opt-in NOT NULL row skipping, and partial-write results.

- [Weekly-report bulk polling reliability](weekly-report-bulk-polling.md): serialized browser polling, request deadlines, failure backoff, and regression validation.

- [AX agents architecture](ax-agents-architecture.md): authoritative modular
  package, runtime, API, security, deployment, and verification design.
- [AX agents module guide](ax-agents-module-guide.md): responsibilities,
  boundaries, interfaces, and current status of each package.
- [Scalable agent platform structure](scalable-agent-platform-structure.md):
  implemented apps/workflows/packages layout, dependency rules, performance
  decisions, validation, and extension guidance.
- [LangGraph environment setup](langgraph-environment-setup.md): greenfield
  Python/uv setup, graph-entry import requirements, local Agent Server
  validation, trusted-LAN binding, and production follow-up guidance. Read the
  architecture document before extending this setup.
- [OpenAI-compatible LLM integration](llm-integration.md): vLLM environment
  configuration, chat graph usage, retry behavior, and secret handling.
- [Chat response streaming](chat-response-streaming.md): provider-token to
  LangGraph custom-event contract, cancel-on-disconnect behavior, validation,
  and deployment.
- [Chat attachments](chat-attachments.md): transient reference contract,
  secure file reader, document/image provider payloads, safe errors, and
  runtime limits.
- [RAG Chat Agent](rag-chat-agent.md): dedicated streamed RAG orchestration API,
  vector Top-5 grounding, deterministic no-context and source behavior,
  configuration, offline/live validation, and Phase 1 capability boundaries.
- [Reusable web research tools](web-research-tools.md): provider-neutral
  `web_search`/`web_fetch` contracts, private SearXNG deployment, reuse, source
  evidence, SSRF controls, and retrieval limits.
- [MCP development and integration](mcp-integrations.md): declarative remote
  server registry, environment-backed headers, discovery CLI, namespaced tool
  adapters, risk classification, and the configured read-only database MCP.
- [Weekly report production commands](../apps/weekly_report_scheduler/README.md#regenerate-a-week-and-write-to-the-live-database):
  deploy the source API and scheduler, regenerate a selected week and write to
  the live database, watch job counts and worker logs, confirm migration success,
  and resume with the same regeneration key.
- [Ansimk weekly reporter](../workflows/weekly_report/README.md): private
  FastAPI/raw-PostgreSQL metadata source restored to explicit `ansimk` reads
  on 2026-10-17 after partial-day archive summaries were found. The scheduler
  supports `--week-start YYYY-MM-DD --regenerate RUN_KEY` for resumable fresh
  generation followed by production migration (local report
  storage retains `archive`; production delivery uses `ansimk`), deterministic current/prior metrics,
  deterministic section evaluations, and an LLM-authored one-paragraph
  `한주 총평` generated from report-facing weekly data rather than a
  Python-selected sentence formula. Validation enforces body-only warm 해요체,
  material-issue coverage, no digits, no `움직임`/`리모컨`, no English status
  values, no repeated findings/actions, no unsupported safety reassurance, no
  stable close that contradicts an attention signal, and whole-report sleep
  and dispatch exclusions. It also excludes `위험`, rushed or alarm-amplifying
  wording, and exclamation marks from `한주 총평`. Risk-management and
  separate-record data are omitted from the model payload and summary in all
  cases, while the deterministic detail section remains unchanged. The renderer
  recombines the paragraph with deterministic detail sections and guardian
  actions; bounded correction and disclosed fallback remain.
  The writer addresses an adult child living apart from a parent who lives
  alone, puts all observations before one practical final action, and rejects
  emotional-attitude directions such as `다정하게`.
  The summary prompt omits report `기본 정보` and overall score-band results,
  retaining only a summary-opening name plus the four lifestyle areas and
  approved actions. Its first sentence contains the core activity/lifestyle
  flow, and related findings are joined into two to four natural sentences.
  The fixed `[이름]님은` opening avoids an immediate second `은/는` topic
  particle by using forms such as `활동이`; correction and fallback enforce
  the same natural Korean grammar.
  Guardian cards use observation-style titles, and directional environment
  CAUTION or RISK states share the approved `GUI_ENV_CAUTION_01`–`04` mappings;
  all guardian-action template IDs use the approved `GUI_` namespace, and
  summary closing actions remain grounded in deterministic section copy.
  Known subscriber names replace generic honorifics. Complete lifestyle-data
  reception absence produces only the approved two-sentence information and
  power-check summary, without an unsupported overall lifestyle assessment.
  Each result retains guardian-facing `markdown` and adds a strict
  `weekly-report-v5` `template_data` JSON object with stable keys and
  paired raw/display metric values for direct frontend rendering. The
  interactive compatibility graph remains non-writing; the durable bulk finalizer persists generated
  frontend JSON before completing its job.
  Bulk ZIP downloads include one `json/<ward_id>.json` template beside the
  existing per-ward Markdown paths. Activity detection and remote-control use
  now render as children of one `생활 활동` section with combined descriptions
  and one worst-status tag. Missing environment displays use `-` with
  temperature/humidity-specific copy, while missing count-based device metrics
  display `0` without replacing their null raw values. Detail sections use `태그` instead
  of `요약`; stable and empty guardian-action states output `GUI_GOOD_01`.
  Device detail uses covered days for normal reception and the remaining days
  in the selected week for power checks; the old power-pattern count is not
  rendered. The bulk finalizer populates the
  `archive.resources_ward_weekly_report` local JSONB store through a dedicated,
  atomic upsert writer without changing the read-only source boundary. The bulk
  worker admits four jobs per process by default while enforcing one shared
  report/model concurrency ceiling across them. Compose can reuse the currently
  configured
  `ANSIMK_DATABASE_DSN` for local compatibility; production should set the
  dedicated writer DSN and least-privilege role explicitly.
- [Ansimk weekly reporter implementation specification](ansimk-weekly-reporter-implementation.md):
  includes the September 21 activity-caution fallback correction, ward `13554`
  reproduction, verification results, and deployment/recovery checkpoint;
  implemented FastAPI source boundary, calculation rules, inclusive year-round
  indoor-environment recommended ranges, special cool-humid/cold-humid daily
  maximum counters, and exact environment copy,
  weekly-total activity and `기기 상태` presentation with transparent
  unmatched-row counts,
  actionable power-check copy only for zero-reception weeks without synthetic
  event counts or false missing-data claims,
  weekly-average risk-score presentation, personalized deterministic summary
  openings, qualitative sensor evidence, deterministic guardian action guides
  with internal conditions, descriptions, approved tags, and template IDs,
  connected sparse-data insights, non-urgent summary wording, deterministic
  device-power guardian guidance, fixed report-topic exclusions, LLM safety contract,
  100-ward bulk paging, in-flight cancellation, terminal queue-failure
  recovery, a bounded per-report model deadline, capacity targets,
  configuration, and verification gates.
- [Frontend weekly reporter workbench](../../docs/08-implementation/weekly-reporter-test-route.md):
  bulk-only `/agents/1` execution with durable 1–10,000 report job control,
  throughput monitoring, cancellation, verified export, an explicitly
  non-persistent schedule editor preview, and a fixed Monday 04:00
  `Asia/Seoul` cron service that idempotently submits the previous completed
  week through the private bulk API; the former Quick Preview and Chat
  execution paths are retired.
- [Outbound Slack messaging](slack-outbound-messaging.md): approved-channel
  configuration, reusable async delivery, safe failures, Slack app setup, and
  human-approved weekly-report verification.
- [Weekly-report failure alerts](weekly-report-failure-notification.md): Korean
  stage/status alerts, independent scheduler heartbeat and missed-start monitor,
  durable retry, deployment and outage limits.
- [Workspace README](../README.md#docker-development-server): license-free
  Docker development startup, parent Nexgent Compose integration, and
  trusted-LAN publishing.
- [Root production-server stack](../../docs/08-implementation/docker-production-stack.md):
  separate stable server for tested releases, with isolated ports and volumes,
  immutable web/backend containers, and the currently shared application-level
  Agent Server implementation.

- [Weekly-report production delivery](weekly-report-production-sync.md):
  transactional local outbox, production-only sync worker, private SSH transport,
  terminal missing-ward skips, conservative conflict handling, retries, read-only readiness checks, deployment,
  and recovery.

- [Historical weekly-report migration](../playground/weekly-reporter/README.md):
  manual local-to-production preview and atomic ward/week upserts, updating all
  matches while preserving production creation timestamps and skipping missing target wards.

- [One-time October previous-count correction](../playground/fix-oct5-previous-counts/README.md):
  copy published September totals into October 5–11 comparison fields directly
  in production, with read-only preview, backups, and atomic updates.
