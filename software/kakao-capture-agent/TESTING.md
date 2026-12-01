# Validation and Windows acceptance

## rc.60 local Windows build — 2026-12-01

Built the Windows x64 executable locally using Windows Python 3.12.10 and
PyInstaller under Wine. Source and packaged startup checks each passed all ten
checks. PE and archive inspection confirmed rc.60 version metadata, the GUI
subsystem, x64 architecture, all 61 application modules matching the release
source, and the bundled PowerShell and SQLite resources.

The complete Windows suite under Wine produced **947 passed and 3 failed**.
The failures are the same native accessibility cases documented for rc.59:
`test_native_readonly_transcript_excludes_composer_and_reads_korean` and both
`test_windows_helper_with_real_windowless_qml_editor` cases. New tests cover
bounded output-token escalation and a fresh latest-message check after a
token-limit failure. Real KakaoTalk reply delivery still needs an on-device
check; this remains an unsigned prerelease.

Executable SHA-256: `07a9237b2a9dd4243ae74ccb26d9ca975f95c4893e2f478ddec6b446de719e45`.

## rc.59 local Windows build — 2026-12-01

Built the Windows x64 executable locally with Windows Python 3.12.10 and
PyInstaller under Wine. Source and packaged startup checks each passed all ten
checks. PE and archive inspection confirmed rc.59 version metadata, the GUI
subsystem, x64 architecture, 61 application modules matching the release source,
and the bundled PowerShell and SQLite resources.

The complete Windows suite under Wine produced **944 passed and 3 failed**.
The failures are the same native accessibility cases documented for rc.58:
`test_native_readonly_transcript_excludes_composer_and_reads_korean` and both
`test_windows_helper_with_real_windowless_qml_editor` cases. The new keyword
forwarding tests passed. Real KakaoTalk reply delivery still needs an on-device
check; this remains an unsigned prerelease.

Executable SHA-256: `46e7adc4b116d9395cb64aa35ae453f1d2a0e17a35bec4868ade65c90f27b6a3`.

## rc.58 local Windows build — 2026-12-01

Built the Windows x64 executable locally using cached Windows Python 3.12.10
and PyInstaller under Wine. The source and packaged startup checks each passed
all ten checks. PE and archive inspection confirmed rc.58 version metadata,
the GUI subsystem, x64 architecture, all 61 bundled application modules
matching the release source, and the bundled PowerShell and SQLite resources.

The complete Windows suite under Wine produced **939 passed and 3 failed**.
The failures were the same native accessibility cases documented for rc.57:
`test_native_readonly_transcript_excludes_composer_and_reads_korean` and both
`test_windows_helper_with_real_windowless_qml_editor` cases. The new completed
information-update response test passed, including verified skipped stages.
Real KakaoTalk reply delivery still needs an on-device check.

Executable SHA-256: `3a3dfe9e197f7bbfeff046816969aca3dfcf0d51ed0a8f82f17585de21b3bf97`.

## rc.57 local Windows build — 2026-11-30

Built the Windows x64 executable locally using cached Windows Python 3.12.10
and PyInstaller under Wine, from rc.56 plus the bounded OCR image preprocessing.
The build and tests used isolated copies of the rc.56 Wine environment, including
its native Windows runtime DLLs. Source and packaged startup checks each passed
all ten checks. PE inspection confirmed the GUI subsystem, x64 architecture and
rc.57 version metadata. All 61 bundled application modules and the PowerShell/SQLite
resources matched the release source.

The complete Windows suite under Wine produced **933 passed and 3 failed**.
The failures match rc.56: `test_native_readonly_transcript_excludes_composer_and_reads_korean`
and both `test_windows_helper_with_real_windowless_qml_editor` cases. No tests
were removed or bypassed. Real KakaoTalk and OCR accuracy still need on-device
validation; this remains an unsigned prerelease.

Executable SHA-256: `568537282ca3ee9bfa6b22da7b8d03c50ffc774442b6e9c5084094908992627e`.

## Vision text preprocessing — 2026-11-30

Added bounded luminance contrast and sharpening after the existing 2× resize.
Targeted validation: **139 passed** across `test_vision_image.py`, `test_incoming.py`,
`test_workflow.py`, `test_keyword_screen_retry.py` and `test_saved_image_workflow.py`.
Ruff passed for the changed preprocessing module and tests. The run reported nine
existing Qt drag-event deprecation warnings.

Synthetic light/dark text checks verify increased contrast, retention of connected
digit/punctuation components, unchanged flat bubble backgrounds, bounded pixel
adjustments, source preservation and image limits. Visually inspected a synthetic
Korean command with a name, address, slashes, hyphen, underscore and leading zeros.
This is not an OCR accuracy benchmark. No live model or business workflow was run.
Windows packaged validation is recorded in the rc.57 section above.

Remaining acceptance: compare transcription against manually checked real KakaoTalk
captures using the configured vision model, including dense batches, small fonts,
dark themes and ambiguous Korean characters. Use an extraction-only harness;
Run Image Test also executes the business API and is not a read-only OCR benchmark.

## rc.56 local Windows build — 2026-11-30

Built the Windows x64 executable locally with cached Windows Python 3.12.10
and PyInstaller under Wine, from rc.55 plus the bounded screening retry change.
Source and packaged startup checks each passed all ten checks. PE inspection
confirmed the GUI subsystem, x64 architecture and rc.56 version metadata.
All 61 bundled application modules and the PowerShell/SQLite resources matched
the release source.

The complete Windows test run under Wine produced **927 passed and 3 failed**,
including all eight new screening retry tests passing. The three failures are
the same native accessibility cases documented for rc.55:
`test_native_readonly_transcript_excludes_composer_and_reads_korean` and both
`test_windows_helper_with_real_windowless_qml_editor` cases. No tests were
removed or bypassed. Real KakaoTalk behavior still requires on-device validation;
this remains an unsigned prerelease.

Executable SHA-256: `75077763fb7f59170c4ea58d93e0f7dfc4cbd8e358bfffccfc8a07cf2f93bbbe`.

## rc.55 local Windows build — 2026-11-27

Built the Windows x64 executable locally with cached Windows Python 3.12.10
and PyInstaller under Wine. Source and packaged startup checks each passed all
ten checks. PE inspection confirmed the GUI subsystem, x64 architecture and
rc.55 version metadata. All **61** bundled application modules, including
`app.api.vision_image`, matched the release source; bundled PowerShell and SQLite
resources also matched.

The complete Windows test run under Wine produced **919 passed and 3 failed**.
The failures are the same native accessibility cases recorded for rc.54:
`test_native_readonly_transcript_excludes_composer_and_reads_korean` and both
`test_windows_helper_with_real_windowless_qml_editor` cases. These were previously
reproduced on unchanged rc.53 in the same Wine environment. No failing tests were
removed or bypassed. Live KakaoTalk capture/input and native Windows accessibility
still need on-device validation; this remains a prerelease.

Executable SHA-256: `91a670226d39407fb2fc83421d34836504fc8992dda6fed6c4fce0efbdc9c3ed`.

## AX768 response compatibility audit — 2026-11-27

Checked the current desktop client against backend-generated unified responses
for device adjustment/power, information updates (including guardian commands),
device replacement, collection, loss, installation confirmation, fault
confirmation and new installation. The backend contract tests exercise actual
FastAPI dispatch/normalization and pass the resulting bodies to the desktop's
production parser in a separate process; upstream Agent Server calls are mocked.

Results: **42 backend-to-desktop contract tests passed**, covering successful
results, permitted skips, missing records, clarification, disconnected devices,
uncertain saves, malformed receipts, upstream timeout/version failures and SMS
instructions. **373 desktop tests passed** across unified response/delivery,
Kakao commands, installation, direct device requests and the API response viewer.
The backend dispatch/Kakao test bodies also passed (265 including the 42 contract
cases); the initial contract teardown errors were missing OpenCV imports in the
backend interpreter, not rejected response bodies.

The audit corrected that import dependency by loading OpenCV/NumPy and PNG
encoding only when preparing a vision image. Response parsing no longer requires
native image libraries. Afterward, all 42 contract tests passed and **238**
targeted vision/response regression tests plus Ruff passed. No response-format
changes were required. No live writes, SMS or Kakao delivery were performed;
installed Windows executable parity was not checked.

Reproduce from `nexgent/backend` with the sibling desktop checkout available:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -p no:cacheprovider tests/test_ax768_desktop_contract.py -q
```

## Vision screenshot enlargement — 2026-11-27

All vision requests now enlarge the complete screenshot to twice its width and
height using OpenCV bicubic interpolation and encode the result as PNG. Startup
classification, before/after classification (both frames), saved-image analysis,
and the simulated test workflow share the preparation function. Stored captures,
previews and capture hashes retain the original image. Text-only requests are
unchanged. No cropping or model-specific detail parameter is introduced.

Malformed PNGs, source images above 16 megapixels, and source or enlarged PNGs
above 20 MiB are rejected before transmission. Format-fallback requests reuse the
already-prepared image rather than enlarging it again.

Validation: **321 tests passed**, covering image preparation, incoming analysis,
test workflows, auto-catch, saved images, queued visual capture and unified
workflows. Ruff and whitespace checks passed. The supplied 374×634 screenshot
produced a 748×1268 PNG; its source file hash remained unchanged.

A subsequent OCR-only live check used the actual `IncomingLLM.classify_latest`
method and the configured `gemma-4-31b` model with this sample. The outgoing image
was verified as 748×1268 (327,226 PNG bytes). The model classified the message as
incoming and transcribed the expected road name `영덕대게로` correctly in 10.66
seconds. This is one successful sample, not a measured accuracy improvement over
the original image. No Sheets, installation or messaging calls were made. See the rc.55 local Windows build above for subsequent packaged validation.

Reproduce from `kakao-capture-agent`:

```bash
.venv/bin/python -m pytest tests/test_vision_image.py tests/test_incoming.py tests/test_workflow.py tests/test_auto_catch.py tests/test_saved_image_workflow.py tests/test_queued_visual_catch.py tests/test_unified_workflow.py -q
```

## rc.54 local Windows build — 2026-11-26

Built the Windows x64 executable locally with cached Windows Python 3.12.10
and PyInstaller under Wine. Both source and packaged startup checks passed all
ten checks. PE inspection confirmed GUI subsystem, x64 architecture and rc.54
version metadata; all 60 bundled application modules matched the release source.

The full test suite under Wine produced **913 passed and 3 failed**. The failures
were the native read-only transcript test and the two real QML accessibility
helper cases. All three also failed when rerun against unchanged rc.53 source
in the same Wine environment. Live KakaoTalk capture and accessibility still
require on-device Windows validation; this is a prerelease.

Executable SHA-256: `50539cbd82c05f1a9d7ba19eabdd3103208028f42079dee0dd70e7f05411f7b2`.

## Windows release validation

[Release v0.1.0-rc.24](https://github.com/prof-lijar/ax-project/releases/tag/kakao-capture-agent-v0.1.0-rc.24) was built and published on 2026-11-19 by [Windows Actions run 44465545991](https://github.com/prof-lijar/ax-project/actions/runs/44465545991).

- Windows Server 2022 x64, Python 3.12: **359 tests passed in 100.40 seconds**, including window-only setup for all chat actions, replacement of stale manual geometry, editable Korean/multiline replies, invalid-input rejection, continued replies after accepted Enter with unconfirmed observation, empty-composer checks, observation-only retries, continuous screenshot collection during slow inference, FIFO replies, repeated replies, image persistence/integrity/retention, Stop/restart and uncertain-send review, post-send observation without composer focus, and existing GUI/capture/reply/Bizgo regressions.
- Both source and standalone executable passed their synthetic startup checks; the executable exited with code 0.
- Startup checks covered native imports, private-directory ACL setup, configuration, SQLite, synthetic PNG creation, retention, and Qt window/preview initialization. They captured no screen content and sent no input.
- Published executable: `KakaoCaptureAgent-v0.1.0-rc.24-windows-x64.exe`, 109,059,134 bytes.
- SHA-256 reported by GitHub for the uploaded executable: `fec66ea98e5da50df23e83dcf9b5ceb2a5a8591dadb762c5e31347b384bdb752`.

The first Windows attempt passed 358 tests but the legacy UIA-helper integration exceeded its eight-second timeout. The unchanged source passed all 359 tests on the second attempt; no test gates were removed or bypassed.

Actual KakaoTalk capture/scrolling and test-reply delivery, a clean Windows 10/11 PC, sign-in startup, mixed-DPI selection, and the soak gate below still require manual validation. The release is therefore marked as a prerelease.

## Automated validation

### Device commands match the web request — 2026-11-26

The affected suites passed **637 tests, with 22 platform-dependent cases
skipped**; Ruff and whitespace checks passed. The direct-device regression
uses `이은경/헌릉로8길58/전원연결` and the supplied reply with AS skipped and
the member note already present. Both live processors send exactly
`workflow_id`, original `message`, and `confirmed_name: null` through a mock
HTTP transport, without a second LLM call. All six slash-field orders are
covered. A minimal device response containing workflow identity, `ok: true`
and `response` also succeeds without optional receipt metadata or a duplicate
Kakao field. Existing delivery tests assert the three-field HTTP payload and
the exact API response handed to the composer.

No request was sent to the real LAN API during these tests. A Windows rebuild
and on-device capture/delivery check are still required.

### Run Agent fresh restart and API JSON diagnostics — 2026-11-26

The affected automation, queue, API contract and GUI suites passed **524 tests,
with 22 platform-dependent cases skipped**. Ruff and whitespace checks passed.
New regressions cover archiving two old review captures on restart while
processing the unchanged latest message, follow-up requests after a successful
reply, preserving the comparison baseline after exhausted screening, startup
screening recovery, and live status updates without polling log spam.

Continuous-processing tests hold keyword screening and the first API operation
open while 40 changed frames arrive. Exactly 20 keyword-matched messages are
saved and processed in order; the 20 ordinary messages create no workflow jobs
or saved images. Later requests continue even when the first API call fails.
Additional checks cover temporary-frame bounds, Stop clearing the buffer,
focus loss before typing without API replay, and other chats continuing while
one chat retries focus.

API tests verify raw successful, contract-invalid, HTTP-error and non-JSON bodies
reach the debug viewer without login/account responses. Qt tests cover worker
signals, complete JSON documents, Korean text, copy, clear and bounded history.
The new tab was also inspected offscreen in the full application window.

The full suite was interrupted after stalling in the existing
`tests/test_api.py::test_upload_worker_exhausts_retries_without_losing_image`
test; the affected suites completed separately. Native Windows focus recovery,
live vision extraction and KakaoTalk delivery still need validation with a
rebuilt executable. No live API operations or chat messages were sent during
these tests.

### Drag-and-drop image selection — 2026-11-23

The saved-image and GUI suites passed **33 tests** with simulated Qt drag/drop
events. Both chooser and drop paths execute the same image-test workflow and
display the same API result. Tests verify that selecting an image does not call
the API, malformed files preserve the last valid selection, dropping is blocked
during a run, and remote URLs, multiple files and unsupported extensions are
ignored. Lint and whitespace checks passed. The drop prompt was visually checked
in the Test tools layout. Native Windows Explorer dragging remains a manual
check for the next Windows build; rc.40 does not include this source change.

Reproduce with `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest
tests/test_saved_image_workflow.py tests/test_gui.py -q`. On Windows, drag one
PNG/JPEG/BMP from Explorer onto the preview, verify it appears without starting
processing, then click **Run Image Test** and check Output. Repeat with an invalid
file and while a test is running; neither may replace the selected valid image.

### Live activity tabs per chat — 2026-11-23

The Linux regression suite passed **568 tests, with 24 Windows-only cases skipped**.
Ruff lint and whitespace checks passed. Activity was visually inspected offscreen
at 1080 × 860 and 820 × 640 with three Korean chat names; the smaller window uses
the existing outer scroll area.

Coverage includes queued Qt signals from a background thread while chat tabs are
hidden, duplicate chat titles, literal service text, stable identity routing,
retained history across selection changes, late events from removed chats,
independent 300-line bounds and preserving the reader's scroll position. The
production workflow callbacks are exercised for single-chat and three-chat
progress/API activity, plus Stop and Pause in every affected chat. Settings saves
refresh the selection labels and log identities.

Reproduce with `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q` from this
directory. On Windows, select three authorized chats and open **Activity**. Check
each named tab while all three receive messages, verify processing and reply
events appear only in the originating tab, and check **All activity** for the
combined stream. Pause/Stop must appear in all affected tabs. This source change
is newer than rc.40 and requires a new Windows build for on-device validation.

### Saved-image unified API test — 2026-11-23

The full Linux regression suite passed **542 tests, with 24 Windows-only cases skipped**. Ruff lint passed. The Test tools panel was visually inspected offscreen at 1080 × 860 and 820 × 640; smaller windows use the existing tab scroll area to reach the preview, Run button and Output field.

The Test tools image test uses the production latest-message classifier, grounded request analysis, and unified API client with deterministic mocked HTTP responses. Regression coverage verifies the actual `/api/ax768/runs` request contract and exact displayed response, independent of any selected chat. Desktop capture, activation, reply sending and SMS functions are forbidden in these tests. Additional cases cover PNG/JPEG/BMP decoding, stable image normalization, original-file preservation, invalid/oversized images, outgoing/unclear/unsupported messages, stored-result reuse after restart, cancellation during extraction/API work, no API replay after interruption, processing only the chosen image, sanitized worker errors, and the file picker/preview/output flow.

On Windows, manually open **Test tools**, choose an authorized saved capture, and run it with configured vision/Nexgent credentials. Verify the preview and extracted latest message, compare Output with the server's response, and confirm no KakaoTalk input or SMS occurs. Repeat with no chat window open, an outgoing latest bubble, a malformed file, a cancelled test, and a previously completed image. Real model interpretation, record updates and Windows file-dialog behavior remain pending until exercised on the target PC.

### Three-chat monitoring — 2026-11-23

The full Linux suite, including group-folder storage and routing checks, passed **521 tests, with 24 Windows-only cases skipped**. Ruff lint passed, and the main window and selector were visually inspected offscreen at 820 × 640 and 700 × 440 respectively. The suite's loopback integration tests were run outside the restricted sandbox after the sandboxed run stalled.

Portable regression tests exercise three independent instances of the existing screenshot/AX768 workflow against synthetic desktops and deterministic model/API responses. Coverage includes correct reply routing, independent frame comparisons and queue keys, continued progress while one chat's API is blocked, Stop cancellation across all workers, queue retention and duplicate suppression after restart, invalid-window pause, preflight failure, selection persistence, switching continuous modes, returning to single-chat selection, and the 1–3 chat dialog limit. These tests do not establish real KakaoTalk capture or delivery.

Manual Windows acceptance for this change remains pending:

- Select three distinct chats and send a different supported request to each. Confirm that each API result appears only in its originating chat, including when two results finish together.
- Delay one API response while receiving new messages in the other chats. Confirm capture continues and each chat preserves its own request order.
- Test both Run Agent and 기기위치조정/전원연결, including their existing startup behavior in every chat.
- Stop during inference, between window switches, and during a send. Confirm no later input occurs, pending captures survive restart, and uncertain sends are not replayed.
- Close/resize one selected window, deny foreground activation, obscure it with a dialog, and lock the desktop. Confirm the whole group pauses with the affected chat identified; it must never redirect a reply to another chat.
- Restart VoyagerI, explicitly start the saved selection, then restart KakaoTalk and explicitly reselect its windows. Verify pending work stays associated with its original chat.
- Verify three-chat selection and Stop remain usable at 820 × 640 and at mixed monitor DPI settings.
- Check `captures/auto_catch/<group name>--<chat ID>` for three distinct group folders, including Korean and duplicate group names. Send identical requests in different chats: images and queues must remain separate, and each reply must go only to its originating group. Manual/history captures use `captures/<group name>--<chat ID>`.

Group-folder regression tests cover Windows-safe readable names, duplicate names, independent files for identical screenshots, stored paths after switching chats/restarting, legacy flat-file compatibility and startup deduplication, rejection of another chat's queued capture, invalid paths, and cleanup that preserves other groups' pending files. Capture recovery scans group folders without treating the separate automatic-reply queue as orphaned uploads.

### Latest visible startup request — 2026-11-20

Run Agent queues a single startup snapshot using a persisted `latest` analysis mode, then continues collecting before/after pairs. Regression tests cover immediate processing without a screen change (including ` 위치조정/이은경/헌릉로8길58` and power requests), outgoing/automated/unrelated exclusion, one-image model transport, Stop/restart recovery, and duplicate suppression against retained API claims in the same chat. New incoming events may repeat the same text. The structured workflow/API and SMS exclusion tests remain in place.

These tests use mocked model responses and synthetic images. For on-device acceptance, keep a designated test request as the latest incoming bubble before clicking Run Agent: expect a startup-capture log, extracted text, AX768 processing, and the exact API response. Also check a latest outgoing bubble with an older incoming action above it, a latest non-action message, restarting on an already handled request, and receiving a new request during startup analysis. Those cases must respectively ignore the old action, ignore non-action text, suppress a duplicate attempt, and process the new request in queue order. No introductory message or Bizgo SMS should be sent. Keep the chat at the bottom; this mode does not scroll automatically.

### Desktop refresh and device confirmation template — 2026-11-20

Portable suite: **408 passed, 24 Windows-only tests skipped in 13.54 seconds**. Ruff lint, changed-file formatting, and diff checks passed. Offscreen visual inspection covered the desktop at 1080 × 860 and 820 × 640 and Settings at 780 × 740 and 660 × 520; all tabs fit without horizontal scrolling and Stop remains visible across workspace tabs.

Device regression coverage verifies exact API response delivery for location changes and power connections, current replies on new requests, and suppression of previously attempted jobs. Incoming-message classification ignores the new `[자동 확인]` prefix even if the model misclassifies it. Windows-native appearance, DPI scaling, and real KakaoTalk delivery still require on-device acceptance.

### First-line notes and region-prefix matching — 2026-11-19

Portable suite: **404 passed, 24 Windows-only tests skipped in 12.74 seconds**. Server checks: **243 agent, 72 backend and 57 frontend tests passed**. Vite production build and Rust check with a fresh temporary target directory passed.

The runtime preflight now requires `member_note_mode: prepend` and rejects older append/replacement servers before workflow execution. Name/address/action remain required. Server tests reproduce the reported 정영자 address-prefix mismatch, verify first-line placement with full history preserved, and reject different towns, counties or house numbers. The rc.31 build was cancelled after the user's placement clarification. Runtime activation remains pending interactive administrator access; use the rc.32 activation document before live testing.

### Append capability and required address — 2026-11-19

Portable suite: **403 passed, 24 Windows-only tests skipped in 12.98 seconds**. Focused server suite: **189 passed**.

The device mode now requires name/address/action and reads the authenticated workflow schema before POST. Regression tests verify that absent/replacing capabilities never call the workflow. Runtime activation requires administrator Docker access; the rc.31 client refuses the old server until the append marker is available. Verify a designated person's existing notes remain intact, the new line is last, wrong address/name requests do not update another member, and an identical repeat does not duplicate the entry.

### Device location / power workflow — 2026-11-19

Portable validation: **400 passed, 24 Windows-only tests skipped in 12.85 seconds**.

New regression coverage exercises the Nexgent login cookie/Origin/CSRF contract, administrator checks, response limits, redirects, timeouts and malformed/unverified results; structured LLM extraction and source grounding; missing-field/unrelated/ambiguous clarification; API → Bizgo → KakaoTalk order; multiple requests; collection while API work is blocked; destination isolation; and durable resume after API/SMS interruption without repeated side effects. GUI tests include the new button and password storage/redaction. The emitted Korean request format was also checked against the actual Nexgent deterministic parser for address/name and name-only inputs. Tests use mocked services and synthetic recipients; they do not mutate live sheets or send messages.

Windows real-case acceptance:

1. Configure the Nexgent browser origin, administrator username/password, existing vision LLM, and Bizgo test-recipient settings. Clear Bizgo sandbox for actual test-number delivery.
2. Select the KakaoTalk group, click **기기위치조정/전원연결**, and verify its invitation appears once.
3. Send `안녕하세요` and an incomplete `전원연결 해주세요`. Expect clarification, no operations API call and no phone notification.
4. Send a designated test person's full `이름 / 주소 / 기기위치조정` request, then another `이름 / 주소 / 전원연결` while the first is processing. Confirm both are queued and processed in order, both actual operations results are correct, one success-test notification is accepted per completed request, and KakaoTalk replies continue.
5. Check disconnected/not-found/needs-confirmation responses: KakaoTalk must explain the result without a success SMS. Supply a corrected full request rather than a partial name-only confirmation.
6. Interrupt during the API or SMS stage, then restart. Check the external system before resending manually. No automatically repeated API/SMS attempt is expected for an uncertain saved stage.
7. Stop and switch back to **Run Agent (auto)**. General replies must continue without executing saved business requests.

Live service acceptance remains pending configuration on the Windows test PC.

### Bounded screenshot analysis retries — 2026-11-19

Portable validation: **368 passed, 24 Windows-only tests skipped in 12.51 seconds**. Ruff lint/format and diff checks passed.

Regression cases reproduce the reported sequence: startup greeting, first participant reply, an ambiguous or invalid-JSON screenshot, and four later captures queued behind it. They verify exactly three failed analysis attempts, preservation of that capture for review, ordered replies for all later valid captures, and continued watching. Upgrade cases begin with three or ten persisted failures and a future retry deadline, then verify the stuck capture is set aside without another LLM call. Another case verifies retry counts survive restarts, early retries retain FIFO order, and the third failure releases the next pending job.

Windows acceptance: update and start Run Agent (auto) with the existing queue. Previously exhausted captures should appear in the set-aside count, and pending valid messages should process. Send multiple new messages after the greeting and verify continued replies. If a capture is ambiguous, its analysis retries must stop after three attempts while watching remains active.

### Review items do not block new replies — 2026-11-19

Portable validation: **363 passed, 24 Windows-only tests skipped in 12.73 seconds**. Ruff lint/format and diff checks passed.

Regression cases reproduce a restart with a persisted review item (including crash recovery from `sending`), then verify new participant captures receive replies without resolving or resending the old item. Missing, modified, and invalid saved captures are set aside while healthy pending and new captures continue. Tests verify that 1,000 review items do not use active queue capacity, processing still serializes the active FIFO, review metadata remains intact, and unchanged review counts are logged once per run. Existing text-only queue behavior and active-send failure handling remain covered separately.

Windows acceptance: update with an existing review queue, start Run Agent (auto), and verify the startup greeting is followed by continued watching and a set-aside count instead of an immediate pause. Send a new message from another participant and verify a reply. A missing old screenshot should produce a set-aside diagnostic while other work continues.

### Composer replacement and placeholder — 2026-11-19

Portable validation: **357 passed, 24 Windows-only tests skipped in 11.92 seconds**. Ruff lint/format and diff checks passed. Native Windows edit-control cases now include the Korean placeholder as initial composer contents.

Run Agent (auto) now replaces message-box contents for both startup and queued replies. Regression cases start with the exact `메시지 입력` placeholder, an actual Korean draft, a leftover greeting, and whitespace. Each case verifies the exact greeting, two ordered replies, replacement of another draft during the session, recognition of the post-send placeholder as empty, and continued watching. Further tests keep the prior reply text after an unobserved submission and verify the next queued reply replaces it without resending the previous job. Partial writes and changed text still prevent unverified input from being submitted. The older empty-composer behavior recorded below is superseded by this release.

Windows acceptance: start with the placeholder or an existing draft, click Run Agent (auto), and verify the greeting replaces the contents and sends once. Send incoming messages from another participant; the agent should replace any composer contents with each generated reply and keep watching.

### Startup greeting — 2026-11-19

Portable validation: **350 passed, 20 Windows-only tests skipped in 11.72 seconds**. Ruff lint/format and diff checks passed. Each explicit Run Agent (auto) start sends the exact greeting `[AI 테스트 보내보시지요!` once without a suffix. Tests cover repeated polling, ignored duplicate starts while running, explicit restart, continued queued replies, greeting suppression even after incorrect incoming classification, and an incoming message arriving during greeting submission. Draft refusal, partial submission, and cancellation prevent startup and automatic retry.

Windows acceptance: leave the selected chat's composer empty and click Run Agent (auto). Verify the exact startup greeting appears once, then send several participant messages while processing continues and confirm ordered replies. Stop and start again to verify one new greeting for that explicit start.

### Run Agent (auto) pipeline — 2026-11-19

Portable validation: **343 passed, 20 Windows-only tests skipped in 12.22 seconds**. Ruff lint/format and diff checks passed.

The control formerly called Auto Catch is labeled **Run Agent (auto)**. Queue tests block text extraction and answer generation separately, capture additional changes during each blocked stage, then verify all jobs extract, process, and reply in capture order. A sustained-stream test starts with eight queued captures and keeps receiving changes while the queue drains, verifying all 32 captures receive ordered replies, including repeated questions, and that watching remains active afterward. These counts are test cases; there is no session message-count limit. Tests also verify extracted-text previews, stage logs, an empty queue after completion, Stop/restart persistence, cooldown collection, outgoing-message filtering, and uncertain-submission review.

Windows acceptance: select the chat and click **Run Agent (auto)**. Send a question, then two more while extraction or reply generation is still processing. Confirm that all incoming batches receive replies in order, queue counts drain, extracted text appears in the preview, and watching continues after the last reply. Messages arriving between polls can share one captured batch.

### Window-only setup and editable test replies — 2026-11-19

Portable validation: **339 passed, 20 native Windows cases skipped in 11.46 seconds**. Ruff lint/format and diff checks passed.

Coverage exercises every chat action with a previously saved manual rectangle and blank chat identifier: start, confirm latest position, preview, save locally, scroll up/down, Send Test Reply, Test Workflow, Workflow 2, and Auto Catch. All derive fresh geometry and persist an automatically generated identifier. History uses the area prepared by live monitoring. Unsupported detection, cancellation and target changes block input/capture. GUI checks verify Select Region is absent, sending requires no saved region or chat ID, entered Korean/multiline text persists, invalid messages queue no action, and pending sends remain cancellable.

Manual Windows acceptance: select only the open group; try Preview, Save Capture Locally, custom Send Test Reply, both test workflows, Auto Catch, and monitoring/history. Check the detected preview excludes the typing box. Restart the app and verify the last test text returns. Stop, resize the chat, and restart a feature to verify fresh detection. Existing LLM/API/Bizgo credentials and foreground requirements still apply. Native client geometry and actual message delivery require a real KakaoTalk check; automated tests send no real messages.

### Continue after accepted Enter with unconfirmed observation — 2026-11-18

Portable validation: **321 passed, 20 native Windows cases skipped in 8.68 seconds**. Ruff lint/format and diff checks passed.

Regression tests reproduce the reported sequence using the real reply sender: Windows accepts Enter, the synthetic composer clears but observation is unavailable, a second incoming capture arrives, and a second reply is sent without rearming. The persisted `submitted` jobs never replay after restart. A companion case leaves the first reply in the composer and verifies the next send neither overwrites it nor presses Enter. Additional checks cover existing drafts, transient read failures, content-free diagnostics, and partial-input quarantine.

Windows/KakaoTalk acceptance: after resolving any existing rc.22 review job, start Auto Catch and send two separate questions from another participant. Verify both replies and continued watching, including when `composer clearing unconfirmed` is logged. Send more questions during inference and check FIFO processing. Leave text in the composer and verify no automated overwrite. Actual client delivery and observation failure reasons remain subject to this manual check.

### Queued screenshot Auto Catch — 2026-11-18

Portable validation: **315 passed, 20 native Windows cases skipped in 9.14 seconds**. Ruff lint/format and diff checks passed.

Auto Catch now captures changed before/after image pairs continuously while one background vision/answer job runs. Automated coverage includes two consecutive replies without rearming, typing and outgoing-AI suppression, three captures queued during blocked inference then answered in FIFO order, adjacent-frame sharing, Stop and explicit restart, malformed-analysis backoff while later frames queue, prepared-answer preservation across focus recovery, and uncertain-send quarantine. Missing/modified images and invalid paths require review before calling the LLM. Storage failure leaves the previous baseline unchanged. Native-text jobs remain isolated.

Manual acceptance on the user's Windows/KakaoTalk client remains required:

1. Select the open group, configure a vision model, and click Auto Catch. Verify the screenshot preview and local path under `captures\auto_catch`.
2. Send a question from another participant. Verify one `[AI] ... (자동 응답)` reply, then send another without restarting and verify a second reply.
3. Send two more questions while the first LLM request is processing. Confirm capture paths and queue counts appear before the first reply completes, then verify replies follow in order. Messages visible in one changed frame may be batched.
4. Verify typing indicators and the agent's own reply cause no answer. Move focus within KakaoTalk after Enter and confirm watching continues when the original composer clears.
5. Stop during inference, restart Auto Catch, and verify queued work resumes. Restart the application and verify it waits for explicit rearming. Another selected chat must not receive the old chat's replies.
6. Test an uncertain send: inspect the chat, then Stop → Review Replies → Auto Catch. The uncertain attempt must never be resent automatically. Test storage capacity and unavailable targets; already queued captures must survive.

Tests use synthetic images/mocked inference and send no real messages. Actual client geometry, Korean OCR/classification, sending behavior, and complete message coverage are not established by these tests. The post-send observation fix remains covered by Windows composer tests.

### Historical rc.21: direct-text Auto Catch and queued replies — 2026-11-18

This describes the previous release; the current Auto Catch uses the queued screenshot workflow above.

Release rc.20 was not published: [Windows run 44262942622](https://github.com/prof-lijar/ax-project/actions/runs/44262942622) passed 319 cases but failed the native transcript test because the managed UIA provider exposed the editor as a generic pane. Diagnostic runs confirmed that explicitly registering managed providers did not resolve it. The reader now supports standard read-only Win32 text controls directly and retains UIA for other accessible transcript providers. No screenshots or clipboard fallbacks were added.

Portable validation: **300 passed, 20 native Windows cases skipped in 8.46 seconds** in the final portable suite. Ruff checks pass. New tests prohibit screenshot calls in Auto Catch, exercise two consecutive text replies, and hold the first LLM request open while second and third arrivals are durably queued and later answered in FIFO order. They cover Stop during inference, retained jobs, invalid-analysis backoff, restart recovery, uncertain-send quarantine/review, prepared-answer preservation across focus recovery, own-reply suppression, changed/unavailable controls, text-only HTTP requests, and cancellation of the Windows helper. Post-send observation tests allow changed keyboard focus while still checking the original composer's owner and validity.

The configured local LLM passed synthetic Korean text-only checks: `테스터: 2 더하기 2는?` was classified incoming, generated `[AI] 4입니다. (자동 응답)`, and the agent's own reply was ignored. A mixed batch containing an earlier `[AI] 4입니다.` reply and the participant question `3 더하기 3은?` extracted only the new question and answered `[AI] 6입니다.`. No images, real conversation contents, or real chat input were used.

A Windows-only integration test opens a synthetic native read-only transcript and a separate writable composer. The real Win32 reader must read Korean transcript text and exclude the private synthetic draft. The UI Automation helper must either expose the same safe text or explicitly report unsupported controls. The Windows runner exposed its native editor only as a generic UIA pane, which prompted the supported read-only Win32 control path rather than assuming every native editor implements UIA text patterns. The rc.21 packaged startup check passed and verified that the helper resource is included. These checks validate Windows APIs and packaging; it does **not** establish whether the installed KakaoTalk client exposes equivalent accessibility data. If it does not, Auto Catch explicitly reports unsupported direct text and never switches to screenshots.

Manual acceptance on the user's PC:

1. Select the open group and click Auto Catch. Confirm `Text source ready` and readable conversation text in the new text preview; no PNG should be created by Auto Catch. If the selected region excludes part of the transcript pane, reselect its full message area.
2. Send a Korean question from another participant, verify a reply, then send another question without restarting.
3. While the first LLM request is processing, send two more questions. Confirm queue counts increase and replies follow in order. Multiple messages observed in one read may be batched.
4. Stop during processing, restart Auto Catch, and verify pending text resumes. Restart the application during inference and verify explicit rearming is required. Change to another chat and verify pending work is not sent there.
5. Test focus movement after Enter: a cleared original composer should permit continued watching. Remaining text, target loss, and unverified sends must stop. Inspect chat, click Stop → Review Text Replies → Auto Catch, and confirm only later queued batches proceed without resending the uncertain attempt.

Text collection is polling of accessible transcript content, not a server-side incoming-message API. Read latency, accessibility support, visible/accessible coverage, sender labels, transcript trimming and interpretation remain client-dependent. Pending text is stored privately in `queue.db`; sent/ignored payloads are cleared. No phone/Bizgo or screenshot-upload calls occur in Auto Catch.

### Incoming-message analysis recovery and plain-text replies — 2026-11-18

Portable suite: **276 passed, 19 native Windows cases skipped in 8.20 seconds**; Ruff lint/format and diff checks passed. Focused Auto Catch/incoming/workflow coverage passed **127 tests in 2.04 seconds**. A mocked HTTP workflow follows typing indicator → malformed analysis on the incoming frame → automatic recheck against the retained baseline → plain Korean reply → outgoing reply ignored. It verifies exactly one local capture and one submission, with no manual restart. Other cases cover bounded retry frequency, persistent uncertainty, Stop/target loss during failed analysis, plain-text answers, invalid/duplicate JSON fields, fence variations, and cancellation/no extra request on API errors.

The configured local `gemma-4-31b` server also passed a live synthetic paired-image test: typing activity was classified `none`, the subsequent question was `incoming`, and the plain-text answer became `[AI] 2 plus 2 is 4. (자동 응답)`. Its structured JSON mode was accepted without fallback. No real chat contents or desktop input were used. Actual Korean KakaoTalk message detection and automatic reply delivery still require the user's Windows test.

Analysis uses the OpenAI-compatible `response_format: {"type":"json_object"}` option, documented by [vLLM](https://docs.vllm.ai/en/stable/serving/online_serving/openai_compatible_server/). Servers explicitly rejecting that parameter with HTTP 400/422 receive one cancellable fallback without it; subsequent analysis calls on that workflow instance omit it. Other HTTP errors are not retried. Model analysis still undergoes field/type/length checks. Unreadable analysis leaves the previous baseline untouched and backs off up to 30 seconds while Auto Catch remains armed; this does not retry reply generation or chat submission. Test Workflow 2 remains one-shot and still stops on invalid analysis.

Client acceptance: start Auto Catch before another participant types. Typing dots should cause no reply. Submit a short question such as `2 더하기 2는?`; verify one `[AI] 4입니다. (자동 응답)` answer (wording can vary), then ask a different question without restarting. Confirm the agent ignores its own answer. If analysis needs another check, the log must show a delay while remaining AUTO_CATCHING, and Stop/hotkey must still end the workflow. All image-based coverage remains approximate.

### Auto Catch foreground recovery — 2026-11-18

Portable validation: **253 tests passed, 19 native Windows cases skipped in 7.80 seconds**; Ruff lint/format checks passed. New cases exercise focus loss after startup and during classification, temporary activation denial, quiet periodic retries, preserved baseline/reply count/duplicate cache, Stop/new-action/shutdown cancellation, and refusal to recover after lock/minimization/obstruction/retargeting or a send attempt. A real MonitoringService thread with fake desktop/model/composer adapters starts watching, loses focus, reacquires it, processes incoming text, and stops. Native adapter tests distinguish foreground-only failures from other target failures; no real desktop input or messages are sent by these tests.

Client acceptance: start Auto Catch, temporarily put the agent or an ordinary application in front, then send a new text from another participant. Verify automatic activation of the same selected chat and one reply without clicking Auto Catch again. If activation is denied, the status should report automatic waiting; after recovery it must retain the previous capture and avoid replying to previously handled text. Test Stop/hotkey while waiting. Lock, minimized/closed/changed windows, persistent covering dialogs, and uncertain sends must remain paused without automatic resend. The actual KakaoTalk client focus behavior remains unverified on the Linux development host.

### Auto Catch — 2026-11-18

Portable suite: **241 tests passed, 19 native Windows cases skipped in 7.07 seconds** in the full portable suite. The final focused Auto Catch/LLM/GUI/Windows-adapter suite passed **89 tests with 2 native cases skipped in 2.43 seconds**. New coverage includes continuous replies beyond the one-shot timeout, window-only setup, respecting manual regions, local capture retention, cooldown and 60-second duplicate suppression, a 256-entry cache bound, messages arriving during inference, generated/outgoing message rejection, cancellation, target loss/change, storage/model failures, uncertain submission, explicit rearming, suffix settings/migration, and GUI serialization. Physical-coordinate region tests cover negative monitor origins, DPI, search/history controls, missing/ambiguous/password/disabled/custom composers, off-screen geometry, locks, and movement during detection. Existing one-shot/Bizgo/capture regressions pass. Automated tests send no real chat or phone messages.

The existing local `gemma-4-31b` server passed synthetic paired-image checks for new incoming text, outgoing AI text, and unchanged content. A two-message frame produced both extracted questions and `[AI] 2 plus 2 is 4, and 3 plus 3 is 6. (자동 응답)`. No actual chat screenshots or messages were used. This establishes model support for the batch prompt on the development host, not actual Korean-chat OCR accuracy or Windows UI behavior.

Manual acceptance on Windows with the installed KakaoTalk client:

1. With only a chat window selected and no region/chat identifier configured, start Auto Catch. Verify the detected preview excludes the composer and follows small window movements. Stop/restart and verify configuration persistence.
2. Have another participant send text. Verify one local PNG, one `[AI] ... (자동 응답)` answer, and automatic return to AUTO_CATCHING. Send another different message without clicking Auto Catch again and verify another answer.
3. Send text while the first answer is being generated. Verify it remains eligible on the next comparison. Test several incoming bubbles in one frame, Korean text, photos, rapid traffic, animations, and cropped bubbles; coverage is approximate, not guaranteed.
4. Verify existing baseline text, outgoing replies, and unchanged frames cause no answers. Test that identical sender/text within 60 seconds is suppressed and that the guard expires. Check no Bizgo request occurs even when Workflow 1's Bizgo option is enabled.
5. Stop/hotkey during waiting and model inference; minimize/close/resize the chat, lock the session, or force model/storage errors. Verify no automatic restart or uncertain-send retry. Ordinary foreground loss now follows the dedicated recovery checks above. Leave the chat visible for an extended run and measure target-PC CPU/memory/latency before unattended use.

Auto region detection relies on the native composer classes already supported by the reply sender, with explicit ambiguity/geometry checks. It has not yet been validated against the user's actual Windows/KakaoTalk layout. Model OCR/direction inference, foreground transitions, and continuous message delivery also remain client acceptance checks.

### Incoming-message workflow and focus recovery — 2026-11-17

Portable validation: **201 tests passed, 19 native Windows cases skipped in 6.58 seconds**. Tests cover paired-image HTTP payloads, Korean reply formatting, malformed classifications, generated-message suppression, baseline/debounce behavior, one-shot sending, ignored changes, timeout at each stage, cancellation during active inference, lost/changed targets, storage/send failures, rearming, GUI command serialization, and temporary Windows input-queue cleanup. Existing workflow and Bizgo regressions still pass. Mocked focus tests cover delayed activation, cancellation, attachment failure, activation errors, modifier guards, and detachment. A native Windows case checks required APIs without activating another window.

A live synthetic check used the existing local `gemma-4-31b` server with two generated chat-like images per classification. It identified a newly appended incoming question and generated `[AI] 2 plus 2 is 4.`. It classified both an outgoing `[AI]` bubble and identical frames as `none`, correctly producing no reply for those cases. No real chat screenshots, phone messages, or KakaoTalk input were used. This validates two-image support on that server, not Korean OCR or actual KakaoTalk bubble classification.

Manual acceptance on the user's Windows/KakaoTalk installation remains required:

1. Run **Test Workflow**, allow inference to finish, and verify automatic focus recovery plus exactly one submitted summary. Repeat after another ordinary window takes foreground during inference. A locked session, changed target, or covering dialog must still stop sending.
2. Open the latest chat messages and arm **Test Workflow 2: Reply to Next Message**. Verify existing visible text causes no reply. Send one new text from another participant and verify one local PNG, one `[AI]` answer, and a stopped watcher.
3. Rearm and test an outgoing message, a previous `[AI]` reply, unchanged content, and cosmetic changes. None should receive an answer. Test Korean text and full bubble alignment on the installed client.
4. Test Stop/hotkey during waiting and inference, session lock, overlap, window closure/resizing, API timeout, and the configured waiting deadline. No automatic rearm or repeated submission should occur.
5. Verify Workflow 2 never calls Bizgo, including when Workflow 1's Bizgo option is enabled. Check that pressing the button again takes a new baseline and does not answer old messages.

Foreground recovery uses a short wait plus one temporary `AttachThreadInput` attempt with guaranteed detach attempts in `finally`; all typing still requires the exact verified foreground/composer. It is not proof that Windows will grant focus in every installation. Actual recovery from the user's reported post-inference denial is pending their client test.

### Bizgo final workflow step — 2026-11-17

Contract tests follow the official [v2 SMS/LMS reference](https://developers.bizgo.io/en/api-sdk/api-reference/comm/mt) and [common authentication/environment reference](https://developers.bizgo.io/api-sdk/api-reference). They verify production/sandbox URLs, raw API-key authentication, one configured recipient, the SMS/LMS byte boundary, LMS formatting, explicit shortening/encoding changes, reference/idempotency fields, response-code/recipient/reference validation, and retention of acceptance identifiers without message/credential/phone logging. They also cover authentication failure, rate limiting, server errors, redirect refusal, malformed/oversized replies, timeout, cancellation before/during submission, and storage audit failure. All HTTP requests use an in-memory mock transport and synthetic phone numbers; no actual Bizgo messages were sent.

Workflow tests verify that Bizgo runs only after one KakaoTalk send and observed composer clearing, skips after uncertainty/cancellation, and does not repeat the chat send after a Bizgo failure. The standalone sample test requires no chat selection, capture, or LLM. GUI tests verify editable number persistence, sandbox/production settings, and duplicate/cancelled sample timers. A typed composer observation supplies the next-stage gate; the application does not infer success by searching log strings.

Real Bizgo sandbox acceptance, production acceptance, registered sender validation, IP allowlisting, and final handset delivery remain unverified without the user's account configuration. The user chose to enter numbers in Settings; no real phone numbers or API keys are bundled in the application or committed as defaults.

Portable validation on 2026-11-17: **163 tests passed, 18 native Windows cases skipped in 5.60 seconds**. Ruff lint and formatting passed.

Windows validation: **181 tests passed in 15.89 seconds**, followed by successful source and frozen startup checks in [rc.15 run 44045139976](https://github.com/prof-lijar/ax-project/actions/runs/44045139976). Production/Sandbox Bizgo account testing remains pending; no real messages were sent during development or CI.

### Settings credential save — 2026-11-17

The credential writer now supplies a Python string to pywin32 `CredWrite`; the reader still decodes the returned UTF-16 bytes. The pywin32 implementation converts `CredentialBlob` with `PyWinObject_AsWCHAR`, so pre-encoding it was incorrect ([source](https://github.com/mhammond/pywin32/blob/main/win32/src/win32credmodule.cpp)). Portable tests cover both credential destinations, config persistence, no sign-in registry call when startup remains disabled, and failures at each save stage with secret redaction. A native Windows test creates a UUID-named synthetic credential, reads it back, replaces it, reads it again, and deletes only that test credential in cleanup. No real API keys are used in these tests.

Validation: **130 tests passed, 18 Windows-only cases skipped in 4.63 seconds** on Linux; lint and formatting passed. All **148 tests passed on Windows**, including the native credential test, and both source/frozen startup checks passed. Saving the user's actual key on their Windows PC remains the acceptance check.

### One-cycle LLM workflow — 2026-11-17

The workflow integration test uses a synthetic screenshot and two HTTPX mock responses to verify that the exact saved PNG reaches the vision request, extracted Korean text reaches the summary request, and exactly one multiline `[test]` reply reaches the guarded composer. It checks that the PNG remains unassigned to the upload API and monitoring stays stopped. Regressions cover cancellation during an active asynchronous request, target changes, unavailable targets, storage failure, authentication/rate-limit/server errors, redirects, timeouts, invalid/oversized/truncated/empty responses, environment settings, local HTTP opt-in, and GUI duplicate/stale timer handling. No test sends a real chat message.

A live model check on 2026-11-17 called the existing `nexgent/agents` server at `http://192.168.0.17:8000/v1` using model `gemma-4-31b` and its locally stored credential. The input was a generated white image with two English requests about preparing a meeting agenda, project status, and next steps. Both image extraction and text summarization succeeded and produced the intended `[test]` reply format. No actual chat image was transmitted, no KakaoTalk input was sent, and no credential was printed or committed. This verifies model image support from the development host, not connectivity from the user's Windows PC or Korean OCR accuracy.

The user reported the rc.11 fixed-message send working in KakaoTalk. The new full capture/LLM/multiline-send cycle still requires the manual check below.

The first workflow build, rc.12 ([run 44033009821](https://github.com/prof-lijar/ax-project/actions/runs/44033009821)), stopped before packaging: 133 tests passed and four long-text native cases failed because the synthetic Edit control lacked `ES_AUTOVSCROLL`. [Windows documents that such controls reject text exceeding the visible lines](https://learn.microsoft.com/en-us/windows/win32/controls/about-edit-controls). The fixture now enables vertical scrolling for long-text acceptance and retains separate non-scrolling refusal cases verifying that the sender never presses Enter on an unchanged old draft. The application does not modify KakaoTalk control styles.

After the fixture correction, the focused Linux reply/workflow/GUI suite passed **60 tests, with 16 native cases skipped in 0.55 seconds**. The rc.13 Windows suite passed all 141 tests in [run 44033354154](https://github.com/prof-lijar/ax-project/actions/runs/44033354154), before the credential-save tests were added.

The test-reply suite covers exact Korean text, automatic replacement of existing text/whitespace/leftover test drafts, cancellation, changed focus/control, text mismatch, audit failure, uncertain sends without retries, dispatch serialized after Stop, control validation, and duplicate/cancelled GUI timers. Windows-only cases target a synthetic hidden native Edit control to replace each kind of draft and verify both the Unicode result and the parent's `EN_CHANGE` notification. `SendInput` is intercepted in these tests to verify Enter down/up scan-code encoding and native structure size without injecting keys. Portable tests additionally cover rejected/partial input with key-up cleanup, last-moment cancellation/focus guards, and cleared/remaining/uncertain composer observations. Real KakaoTalk sending remains a manual acceptance check.

Development environment: Linux, CPython 3.12.3. Run `python -m pytest -q` from the project directory. The suite uses temporary directories, synthetic images, fake desktop adapters, and HTTPX mock/ASGI transports; it does not collect real conversations.

Verified on 2026-11-17 after the one-cycle workflow changes: **124 tests passed, 13 Windows-only cases skipped in 5.36 seconds**, with process exit code 0. Ruff lint and formatting checks passed. Coverage also includes capture-independent composer discovery, bounded control diagnostics, activation before GUI minimization, stopping auto-recovery during manual countdowns, exact-target activation, refusal after handle reuse or activation denial, obstruction/cancellation before clicking, and cleanup after a partially injected mouse press. The offscreen GUI fixture explicitly cleans up widgets and native event filters before QApplication teardown.

Local-save regression tests verify full-resolution PNG bytes, repeated manual saves without scrolling or live-baseline changes, invalid-target rejection, persistence across restart/maintenance, explicit API assignment, pausing/resuming pre-existing uploads, the folder-opening action, and persistence of the local-only setting.

Tests cover region geometry and display gaps, window-relative movement, DPI/resize invalidation, configuration persistence, change detection/debounce, measured overlap, state transitions, cancellation, foreground/lock/obstruction guards, handle reuse, queue recovery, storage limits, file/transaction failures, upload acknowledgements, authentication, retries, idempotency, and the offscreen Qt interface.

The suite also runs a real loopback HTTP integration test: a synthetic live capture receives HTTP 503, monitoring pauses when the fake desktop becomes unavailable, the independent upload worker retries successfully with the same capture ID, retention removes the acknowledged PNG, and both workers shut down cleanly.

The development sandbox reported stream-file-descriptor errors and stalled `asyncio.to_thread` completion. The suite was therefore run outside that sandbox with local temporary data, mock transports, and a loopback-only server. This is an environment limitation, not a passing Windows integration test.

| Component | Tested version |
|---|---|
| Python | 3.12.3 |
| pytest | 9.2.0 |
| PySide6 | 6.12.0 |
| NumPy | 2.5.5 |
| OpenCV headless | 4.14.0.94 |
| HTTPX | 0.28.1 |
| FastAPI | 0.163.1 |
| Uvicorn | 0.54.0 |
| MSS | 10.2.0 (installed; native capture not exercised on Linux) |
| Ruff | 0.17.5 |

PyWin32, PyAutoGUI, Win32 input/capture, Credential Manager, ACLs, sign-in registry entries, and PyInstaller packaging have not been executed in this Linux environment. The Windows release workflow runs the same automated suite and a packaged startup check covering native imports, data-directory ACL setup, configuration, SQLite, synthetic PNG/retention, and the Qt window/preview. It records the result in `dist/self-test.json`. Consult the specific release's Actions run for its actual Windows build result; real capture/input and the manual acceptance checks remain pending.

## Manual Windows checklist

Record Windows build, Python version, KakaoTalk version, monitor arrangement/scales, wheel settings, hardware, test API URL, and application commit before testing. Use an authorized test conversation. All items below are **pending** until run on a real Windows PC.

| Scenario | Expected result |
|---|---|
| Edit Bizgo sender/recipient, save, restart | Both numbers persist and the configured recipient is used; main-window label masks it |
| Send Bizgo Sample with no chat/LLM configuration | One fixed sample goes to the configured environment/recipient; no capture or desktop input occurs |
| Bizgo sandbox | Test request can be accepted but no real phone delivery is claimed |
| Bizgo production with registered sender and allowlisted IP | One accepted message reference/key is recorded; handset delivery checked separately |
| Full workflow with Bizgo enabled | Capture → LLM → KakaoTalk reply → composer clearing → one Bizgo request |
| KakaoTalk uncertain / Stop before Bizgo | Phone send is skipped; no automatic replay |
| Stop or connection loss during Bizgo request | Uncertain result is explicit; no resend or false delivery claim |
| Test Workflow with configured local vision LLM | One current-position capture is saved, two model calls complete, and one `[test]` simulation summary plus extracted text appears in the selected conversation |
| Stop while LLM is processing | Pending HTTP work cancels; no later reply or monitoring restart occurs |
| LLM error / unreadable image / changed chat | Visible failure; local capture retained if saved; no send or automatic retry |
| Test Workflow in local-only mode | Explicit LLM call still runs; saved PNG remains unassigned to ordinary uploads |
| Long Korean multiline workflow reply | Native readback matches the complete message; one Enter submits it as one message |
| Fresh install and launch | GUI opens, data directory and schema initialize, capture starts stopped |
| Send Test Reply while monitoring or paused | Click once; capture/navigation stops, chat and composer focus automatically, existing draft is replaced, and exactly `[AI가 답장드렸습니다]` appears once |
| Activation denied / zero or multiple composers | Send stops without typing; no fallback to another window or guessed click position |
| Capture rectangle includes message composer | A unique valid composer is still detected; capture coordinates do not filter it out |
| Unsupported composer | Bounded diagnostic lines show class/style and rejection reason, without message or draft contents |
| Manual action while temporarily paused | Automatic bottom-position recovery does not run during the manual countdown |
| Existing text / whitespace / leftover test reply | Draft is replaced by the exact fixed reply and Enter requested once; no manual clearing required |
| Native Enter submission | Client handles the native keypress and sends the message; status reports box clearing, while actual delivery is checked in the conversation |
| Text remains / focus changes after Enter | Status says send not confirmed or delivery uncertain; no automatic second Enter or resend |
| Wrong focus / unsupported control | No input is sent to an unverified control; no automatic retry occurs |
| Stop during send countdown / focus change after text insertion | Pending send cancels or pauses; inspect any remaining draft; no automatic resend |
| Small display | All controls, including Send Test Reply, are reachable by scrolling the agent window |
| Window selection | Intended chat can be selected among multiple candidates; executable/title shown |
| Region drag/reselection | Preview contains only the selected message area; small/outside regions rejected |
| Save Capture Locally | After the countdown, one full-resolution PNG appears in the captures folder without scrolling or uploading, including repeated identical frames |
| Open Captures Folder | File Explorer opens the displayed directory; newest PNG matches the selected region |
| Local-only monitoring/history | New captures remain local and existing uploads pause; a request already in progress may finish |
| Disable local-only and restart | Local PNGs remain unassigned until explicitly assigned; existing assigned jobs can resume |
| Scaling at 100%, 125%, 150%, 200% | Preview dimensions and coordinates match physical selected pixels |
| Secondary monitor to left/above primary | Negative coordinates capture correctly; monitor gaps rejected |
| Region spanning two monitors | Native selection is accurate or visibly rejected; no unrelated pixels captured |
| Small window movement | Relative region follows the selected client area |
| Resize or DPI change | Capture pauses and requires reselection |
| Text, rapid messages, and photos | Meaningful visual changes queue PNGs; identical frames do not |
| Animation/blinking cursor | Sensitivity/debounce reduce uploads; maximum debounce prevents indefinite suppression |
| Other app overlap, popup, or tooltip | Collection pauses; invalid captures are discarded |
| Target closed/recreated or title changed | No input goes to a replacement; operator reselects |
| Lock/unlock or graphical session disconnect | Pause is visible/logged; only verified recovery resumes |
| Up/Down calibration | Conversation moves in correct direction; overlap measured, no clicks/message input |
| History scan limit and boundary | Ordered overlapping captures; bounded outcome recorded |
| Cancel History | Upward scan ends, restoration attempted, incomplete coverage recorded |
| Stop / Ctrl+Shift+F12 / pointer corner | Further automated wheel events cease; uploads remain independent |
| Failed bottom verification | Agent stays paused with a meaningful status |
| Manual latest-position confirmation | Operator can start a stationary/short chat; interruption invalidates confirmation |
| API 429 and 503 | Retries honor Retry-After and preserve capture ID |
| API authentication/validation error | Failure is retained and visible; no infinite permanent-error loop |
| Network loss and recovery | Queue persists; pending jobs upload or become reviewable after retry exhaustion |
| Crash/restart during pending upload | Pending/in-flight jobs recover without duplicate backend records |
| API URL changed with pending captures | Existing jobs keep their destination; unassigned captures require explicit assignment |
| Storage near/full limit | Warning then capture pause; unsent data preserved; uploads continue |
| Credentials and ACL | Token absent from config/logs; local data limited to configured user/SYSTEM |
| Application close while uploading | UI remains responsive while request finishes or times out; restart recovers work |
| Sign-in startup | Optional startup works; capture auto-start is separate; stale targets require reselection |
| Packaged EXE on a clean PC | Launches without Python installed; Qt, OpenCV, schema, and Win32 adapters load |

## End-to-end run

1. Start the mock server and agent using the README commands.
2. Select and preview the authorized chat region, configure chat ID and API token, and calibrate scrolling.
3. Start monitoring, send several test messages/photos using KakaoTalk manually, and verify accepted capture records in the mock SQLite database.
4. Start a short history scan. Review image overlap and ordering, boundary/outcome audit events, and successful return to live monitoring.
5. Stop the mock server, generate captures, restart the agent, and verify pending jobs survive.
6. Restart the mock server. Pending jobs should complete; use Retry Failed Uploads if the bounded retry budget was exhausted.
7. Move, obscure, minimize, and close the chat; lock/unlock Windows; verify pauses and safe recovery/reselection.
8. Exercise all emergency stops during scanning. Verify no navigation occurs after stop and that uploads can continue.
9. Build with `build.ps1`, copy `dist\KakaoCaptureAgent.exe` to a clean Windows PC without Python installed, and repeat the basic capture/upload scenario. The single executable should run without additional files from the build directory.

## 24-hour soak gate

Keep the PC unlocked and target visible. Record CPU, resident memory, queue depth, local storage, and upload latency hourly. Include network interruption, lock/unlock, and history scanning. Pass only if the UI stays responsive, memory/storage remain bounded, every durably queued capture is either acknowledged or visibly retained, and no known target-invalid state is reported as monitoring. Retain logs and record any incomplete history intervals. Message-level completeness is not an acceptance claim.

Do not mark this gate or the Windows packaging checks passed based solely on Linux unit tests.

## Unified response contract and delivery audit (2026-11-26)

The targeted Linux run passed **526 tests with 21 Windows-only skips**. It covered the response contract, device/unified processing, installations, guardian additions, saved-image output, multi-chat queues, composer handling, and GUI behavior. Ruff passed on the changed Python files.

```bash
.venv/bin/python -m pytest -q tests/test_unified_response_contract.py tests/test_unified_workflow.py tests/test_device_workflow.py tests/test_new_installation.py tests/test_saved_image_workflow.py tests/test_kakao_commands.py tests/test_multi_chat.py tests/test_queued_visual_catch.py tests/test_text_auto_catch.py tests/test_replies.py tests/test_gui.py
```

Coverage includes all five failure outcomes across eight workflows; consistent outcome flags; required execution IDs/issues; equal reply fields; legitimate skipped AS updates; successful fault recording with a disconnected device; immutable response snapshots; current-execution linkage before typing; refused, uncertain, and composer-cleared sends; separate execution IDs for identical requests; and exclusion of old attempted operations from a resumed job's new delivery audit.

SMS tests distinguish provider acceptance from actual delivery, test routing, sandbox use, and partial uncertainty. Boundary tests enforce the combined API-plus-SMS 2,000-character limit and preserve oversized candidates for review. Native KakaoTalk delivery remains a manual Windows acceptance check. Build validation for rc.53 is recorded in `docs/unified-response-contract-and-delivery-audit.md`.

The complete isolated Linux suite passed **847 tests with 27 platform skips** in 19.63 seconds. It ran outside the restricted sandbox to allow the local loopback/threading tests to complete. This validates the release source, not native Windows interaction.

The rc.53 native Windows build passed all **874 tests** plus source and packaged startup checks in [run 45779269069](https://github.com/prof-lijar/ax-project/actions/runs/45779269069). The published EXE, checksum, and startup-report digests match the verified local files.
