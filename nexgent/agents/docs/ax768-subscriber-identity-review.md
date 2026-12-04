# AX768 LLM subscriber identity review

## Reported failure and behavior (2026-11-27)

After device loss, master subscriber 23938 was named `이은경_기기분실`.
The collection command used `이은경`, and the collection matcher did not accept
that status-marked name. The previous collection suffix whitelist is removed.
Name variants are now evaluated by the configured LLM against actual retrieved
subscriber records and their independently checked addresses. No subscriber,
status suffix, or name similarity threshold is hardcoded as an accepted match.

Acceptance criteria: an LLM-approved, unique real candidate can proceed;
`different`, `uncertain`, malformed replies, duplicate candidates, address
conflicts and changed identities cannot authorize a write. Model approval does
not waive device, phone, guardian, replay-date or write-readback checks.

## Shared boundary

`ax_integrations.subscriber_identity.matching_subscriber_names` owns the bounded
structured model call. `workflows/ax768/member_identity.py` supplies independently
address-checked candidates for collection, loss, replacement, information update
and address-qualified member notes. New installation uses the same model adapter
after its consent-specific base/detail address checks; existing phone checks
remain mandatory. Literal normalized name equality requires no inference.
Every other candidate name goes to the model, including unfamiliar business
notes, prefixes and suffixes. All accepted candidates remain visible to each
workflow's uniqueness check; an exact name does not hide another approved row.

The model receives reference name/address and candidate IDs/names/addresses only.
It has no tools and cannot approve operational actions. General notes, phones,
guardian records and credentials are excluded. Each candidate must receive one
ordered `same`, `different` or `uncertain` verdict and a short reason. Unknown
IDs, missing decisions, truncated output and invalid fields are rejected.
There is one attempt with a 15-second transport timeout, an 18-second outer
deadline and a maximum of 12 nonliteral candidates. Uncertainty or model failure
stops the identity selection. Workflows preserve stored identity for subsequent
detail checks and use their existing prescribed final name only when required.

Roster address typos continue to use the shared
[grounded address reviewer](ax768-llm-address-typo-correction.md). This name
reviewer does not invent a subscriber absent from master search results.
Serial-only fault confirmation has no name decision. Legacy name-only member
note commands retain their existing behavior; model variant review requires an
address to ground the decision.

## Evidence and verification

Successful model selection is carried as `identity_review` with `member_id`,
reference/stored name and address, and `reason`. The backend validates this
optional evidence before returning it in versioned workflow API results.
Member-note evidence is attached to its existing observation receipt. A later
preflight failure can prevent evidence being returned; absence of the field
does not itself mean the model was not called.

Synthetic tests exercise model acceptance and rejection of the very same
status-marked name, unfamiliar variants, ambiguity, model errors, timeout,
address conflicts, identity drift, device mismatch and shared guardians.
Cross-workflow tests cover collection, replacement, information update,
new-installation lookup and member-note uncertainty. Existing loss replay
tests exercise the shared reviewer for renamed subscribers.

Read-only live validation of the reported record returned subscriber 23938
with model reason `이름 동일하며 '_기기분실'은 업무 상태 메모로 판단됨`.
The collection preflight then stopped at the independent guardian-link check:
`보호자가 다른 가입자와 연결되어 있거나 연결 상태가 변경되었습니다.`
No business records were changed. Local evidence is retained under
`playground/tmp/collection-audit-20261127/`.

## Activation

Rebuild/restart Agent Server to load the shared matcher and workflow changes,
and refresh the backend for validated evidence passthrough. No graph version,
new process, credentials or Kakao desktop code change is required. Local tests
and the read-only probe do not deploy these changes or complete collection.
