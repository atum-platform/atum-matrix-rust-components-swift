# AUTH-A2 SDK custody hook

The phone needs the SDK to own the Matrix authorization code and PKCE
exchange. Its cleanup journal must hold the exact issued pair before the SDK
can authenticate to the homeserver. The new API adds that boundary to the
existing phone patch on Matrix Rust SDK `97a1589b70bd122c1d66e0d68ea008d8554076a5`.
The components repository already ships patches against upstream and has no
Atum Rust fork. The previous immutable phone releases used artifacts built in
the mobile build lane. This branch builds the RC on GitHub-hosted macOS and
publishes the generated Swift, SwiftPM checksum and XCFramework together.

## SDK behavior

- `loginWithOauthCallbackWithCustody(callbackUrl:endpoints:attemptId:custody:)`
  accepts the four validated endpoint strings and an async, throwing
  `OAuthIssuedTokenCustody.stage(attemptId:accessToken:refreshToken:)`.
  Swift must return success only after the private cleanup record is written
  and read back. Any callback failure becomes the closed `CustodyFailed` error.
  UniFFI now lifts `OAuthError` in both directions. The existing Swift cases
  and displayed messages retain their shape through explicit message fields
  in the Rust FFI enum.
- The SDK consumes the saved state and compares all four strings against that
  state's metadata before the token POST. The new transport denies redirects
  and automatic request retries. It uses standard TLS verification and a
  30-second request timeout on native platforms. The browser transport cannot
  enforce redirect denial and fails closed for this method.
- On a decoded success the SDK awaits custody before installing session tokens,
  calling `whoami`, or activating encryption. Existing login and refresh entry
  points keep their behavior. The attempt ID is passed to the callback locally.
  It is not sent to the issuer by this API.
- The unit cases verify all four endpoint comparisons, a cross-origin 307
  with no request at the destination, and a custody refusal after receiving the
  exact attempt ID and token pair. Each case checks every received request, the
  absence of installed tokens, and the absence of session metadata. The hosted
  job also runs the existing OAuth unit cases.

## Recovery after a lost response

The owner rejected the proposed MAS attempt binding and Shell recovery routes
on 30 November, along with an admin session-list sweep. No MAS change is
needed for RC2's native replay path. The SDK uses the existing MAS 1.24.0
token endpoint. This compensation is specific to MAS. RFC 6749 §4.1.2
requires single-use codes for ordinary clients and defines what an
authorization server should do upon reuse.
[RFC 6749 §4.1.2](https://www.rfc-editor.org/rfc/rfc6749.html#section-4.1.2).

- An exchanged grant rejects every reuse with HTTP 400 `invalid_grant`.
  If the server has recorded the exchange more than 20 seconds ago, it first
  finishes and commits the exact session attached to the grant. The same
  response at or before 20 seconds leaves that session valid.
  [MAS token handler, lines 448–472](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/handlers/src/oauth2/token.rs#L448-L472),
  [HTTP error mapping, lines 243–252](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/handlers/src/oauth2/token.rs#L243-L252),
  [upstream live-token test, lines 1150–1190](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/handlers/src/oauth2/token.rs#L1150-L1190),
  [refresh rejection, lines 639–662](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/handlers/src/oauth2/token.rs#L639-L662).
- An unused code has ten minutes from fulfillment. A valid unused grant can
  return tokens. An expired unused grant returns HTTP 400 `invalid_grant`
  before creating a session. The ten-minute check is specific to fulfilled,
  unexchanged grants and does not cut off exchanged-grant cleanup.
  [MAS token handler, lines 477–488](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/handlers/src/oauth2/token.rs#L477-L488),
  [session creation, lines 525–555](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/handlers/src/oauth2/token.rs#L525-L555).

RC2 waits strictly more than 180 seconds after arming each POST, with a
five-second maximum allowed delay for its journal write. The extra time
covers the SDK's 30-second request timeout and allows for two 60-second
homeserver calls on MAS's legacy provisioning path and the grace period.
This is an operational allowance. MAS stores `exchanged_at` after
synchronous device provisioning and
does not expose an end-to-end deadline or distinguish early reuse from late
reuse in its response. A late database or request commit can therefore still
leave an issued session active after HTTP 400. Validate the deployment's
timing before treating this recovery signal as a pilot cleanup guarantee.
[Provisioning and exchange, lines 582–612](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/handlers/src/oauth2/token.rs#L582-L612),
[exchange timestamp, lines 448–468](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/storage-pg/src/oauth2/authorization_grant.rs#L448-L468),
[homeserver HTTP timeout, lines 107–115](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/http/src/reqwest.rs#L107-L115),
[legacy device provisioning, lines 326–364](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/matrix-synapse/src/legacy.rs#L326-L364).

MAS prunes authorization grant rows after seven days from grant creation.
A pruned code also returns HTTP 400 `invalid_grant`. The SDK returns
`.unresolved` and retains the journal when six days have passed since it
started the browser authorization, using the earlier app timestamp and a
one-day margin. MAS 1.24.0 also rejects finishing an already finished
session, so a replay after a lost cleanup response can return HTTP 500 even
though cleanup succeeded. The SDK retains the record on HTTP 500 and other
ambiguous errors. The plan relies on the phone's clock for the persisted
deadline. When a forward clock change is known, wait the full delay again
before invoking recovery.
[Grant retention, lines 24–37](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/tasks/src/cleanup/oauth.rs#L24-L37),
[missing-code mapping, lines 435–439](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/handlers/src/oauth2/token.rs#L435-L439),
[finish operation, lines 365–388](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/storage-pg/src/oauth2/session.rs#L365-L388),
[finished-state transition, lines 42–57](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/data-model/src/oauth2/session.rs#L42-L57),
[HTTP 500 mapping, lines 177–187](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/handlers/src/oauth2/token.rs#L177-L187).

## RC2 phone integration

1. Finish the browser callback with
   `Client.loginWithOauthCallbackWithJournal(callbackUrl:endpoints:attemptId:custody:journal:)`.
   Implement `OAuthExchangeJournal.write(attemptId:exchange:)` as an async,
   throwing private durable write and readback. A nil exchange means to
   remove the record for that attempt and confirm the deletion. A failed
   pre-POST write prevents any exchange. The record holds the exact code,
   PKCE verifier, redirect URI, public client ID, pinned token endpoint,
   requested device ID and timing fields. Keep the record out of logs.
2. Serialize login and recovery for the attempt across app instances, and
   load the latest record while holding that fence. Resolve any matching
   staged custody first. Clear a leftover journal for confirmed staged
   custody without replaying it. For an attempt with no matching staged
   custody, use a fresh SDK client and call
   `Client.recoverLostOauthExchange(exchange:tokenEndpoint:clientId:redirectUri:custody:journal:)`.
   Get the endpoint, client ID and redirect URI from trusted app
   configuration. Neither replay nor journal fields may select the endpoint.
3. `.deferred(retryAfterMs:)` is an absolute Unix timestamp in milliseconds.
   Recheck the latest journal and staged custody on wake. An eligible call
   replaces the record's timing before sending one POST. A response containing
   tokens goes through the existing `OAuthIssuedTokenCustody.stage`, then the
   journal is cleared, then the SDK installs tokens and loads the Matrix
   session. `.signedIn` confirms that completion. On a transport, issuer, or
   storage error, reconcile durable custody and reload the journal before
   retrying. The SDK clears the journal on HTTP 400 `invalid_grant` and
   returns `.freshSignInRequired` for a fresh browser sign-in.
4. Repin the phone only after RC2 publishes the matched generated Swift,
   XCFramework and receipt. Keep the pilot gate until the phone wiring and
   deployment timing are verified. The two RC1 login entry points remain
   available.

## RC2 local verification

Rust 1.96.0 passed all 23 OAuth unit tests and the FFI type check. The
distribution patches reapplied to the pinned upstream tree. The workflow
passed actionlint, and SwiftPM parsed the package manifest.

## RC1 hosted verification

The [AUTH-A2 Actions run](https://github.com/atum-platform/atum-matrix-rust-components-swift/actions/runs/46392797295)
passed all 16 Matrix OAuth unit tests at `808f4c28e6809d813125dee8c4d2687488c99706`.
GitHub-hosted `macos-26` built both arm64 slices with Rust 1.96.0 and Xcode
26.6, regenerated the Swift bindings, and linked the simulator package.
The automated publication step failed its whitespace check on generator output.
The repository now permits UniFFI's trailing spaces in generated Swift. The
retained bundle was verified against its receipt and reused byte for byte for
publication. Its archive SHA-256 is
`fd53dd1fed3a380fba0455b26d762deaaa058910e42b5156e4cdb7266a8df652`.

## RC2 hosted verification

Matrix OAuth unit tests and the iOS arm64 simulator link passed in [Actions](https://github.com/atum-platform/atum-matrix-rust-components-swift/actions/runs/46406143995). The archive contains arm64 device and arm64 simulator libraries. Archive SHA-256 is c5a49dd643423151cef826218fbbd0abbe255230c019e41b0d5d6973d7515c52.
