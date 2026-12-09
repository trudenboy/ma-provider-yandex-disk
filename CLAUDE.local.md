# CLAUDE.local.md

Provider-specific architecture, key flows, and testing gotchas for the **Yandex Disk** Music Assistant provider (`filesystem_yandex_disk`).

## Architecture Overview

`YandexDiskFileSystemProvider` subclasses Music Assistant's shared `CloudFileSystemProvider`, which handles browsing, library synchronization, metadata parsing, and HTTP Range streaming. This package implements only the Yandex-specific API adapter, root-folder validation, and OAuth Device Flow.

Resource paths on Yandex Disk (e.g. `disk:/...`, with `DISK_ROOT = "disk:/"`) serve as the opaque `file_id` / `folder_id` strings expected by `CloudFileSystemProvider`.

### Module Map (`provider/`)

- `provider/__init__.py` — `setup()` entrypoint returning `YandexDiskFileSystemProvider`.
- `provider/provider.py` — `YandexDiskFileSystemProvider`: wires `MAYandexDiskAuth` + `YandexDiskApi`, delegates `get_config_entries()` to `super()` while restricting `content_type` options to `SUPPORTED_CONTENT_TYPES`, validates token and configured `root_folder_id` in `handle_async_init()`, and implements `_api_list_children()`, `_api_download_bytes()`, and `_api_open_stream()`.
- `provider/api_client.py` — `YandexDiskApi` and `_SharedAIOHTTPSession`: wraps `yadisk.AsyncClient` (`yadisk==3.4.1`) over `mass.http_session` without closing the shared session, throttles requests with `ThrottlerManager`, handles cooldowns (`RateLimited` / `ProviderUnavailableError`), and maps Yandex Disk errors to Music Assistant exceptions.
- `provider/auth.py` — `MAYandexDiskAuth`, `request_device_code()`, `poll_device_token()`: implements Yandex OAuth Device Flow (`cloud_api:disk.read`) and serialized access-token refresh.
- `provider/setup_flow.py` — `run_setup()` and `_authorize()`: guided `SetupSession` flow using `SetupFlowContext` / `StepExpiredError` / `AbortFlow`.
- `provider/constants.py` — `DISK_ROOT`, `SUPPORTED_CONTENT_TYPES`, `OAUTH_DEVICE_CODE_URL`, `OAUTH_TOKEN_URL`, `OAUTH_SCOPE`.
- `provider/manifest.json` — provider metadata (`domain`: `filesystem_yandex_disk`, `provides`, `requirements`: `["yadisk==3.4.1"]`, `stage`: `beta`). Note: `tier` is omitted because upstream Music Assistant sets it server-side.
- `provider/strings.json` — UI strings and setup instructions.

## Key Flows

- **Guided OAuth Device Flow (`SetupSession`):** `run_setup()` collects `client_id`, `client_secret`, `content_type`, and `folder_id` (`"root"` maps to `disk:/`), then `_authorize()` displays the Yandex verification URL and device user code, polls for confirmation respecting Yandex's `interval` / `slow_down` responses, automatically replaces expired/invalid device grants (`DeviceCodeExpired`), and enforces an overall `AUTHORIZATION_TIMEOUT` of 15 minutes (`15 * 60.0` seconds).
- **Encrypted Credentials & Token Rotation:** OAuth credentials, refresh token, content type, and folder ID are stored in encrypted `setup_data`. `MAYandexDiskAuth` serializes token refreshes behind an `asyncio.Lock` and persists rotated refresh tokens immediately via `self._update_setup_data(CONF_REFRESH_TOKEN, token, immediate=True)`.
- **Shared HTTP Session & Rate Limiting:** `_SharedAIOHTTPSession` adapts `yadisk` to `mass.http_session` (`close()` is a no-op so the server's session stays open) and gates API requests through `ThrottlerManager` (`_API_RATE_LIMIT = 5`, `_API_RATE_PERIOD = 1.0`). Long rate-limit cooldowns map to `ProviderUnavailableError` so scans fail cleanly without disrupting playback.
- **Supported Content Types:** `SUPPORTED_CONTENT_TYPES = ("music", "audiobooks", "podcasts")`. `sound_effects` is excluded from setup and options, and legacy `sound_effects` instances fail in `handle_async_init()` with `SetupFailedError` prompting reconfiguration.

## Testing & Upstream Sync Gotchas

- **Standalone Test Shims (`conftest.py`):** Root `conftest.py` is kept out of the upstream `tests/` export to `music-assistant/server`. It installs two standalone-only stubs into `sys.modules`:
  - `hass_client` (imported transitively by Music Assistant webserver auth helpers).
  - `tests.common.virtual_loop_clock` (available in `music-assistant/server/tests/common.py`, but shadowed by local `tests/` when running against this repo).
- **Rewrite-Safe Tests:** `tests/` is exported verbatim into `music-assistant/server/tests/providers/filesystem_yandex_disk/`, where CI rewrites `provider.` imports to `music_assistant.providers.filesystem_yandex_disk.`. Keep all tests in `tests/` compatible with that rewrite; repo-local tests belong in `tests/standalone/`.
- **Maintainer-Owned `VERSION`:** Never bump `VERSION` in contributor/chore PRs (`Version Guard` blocks non-maintainer changes). Update `CHANGELOG.md` in the PR and let the maintainer bump `VERSION` at merge/release time.
- **Local Setup Dependency:** `./scripts/setup.sh` builds `aiolibdatachannel` (a transitive dependency of `music-assistant@dev`) via CMake, which requires system OpenSSL development headers (`libssl-dev`) on Linux.
