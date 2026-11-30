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

**Recommendation.** Use an attempt binding at MAS for the pilot's terminal
cleanup guarantee. Reuse Shell's MAS admin transport and exact session finish
behavior to end the recorded OAuth session. Keep the pilot gate closed until
the lost-response and process-crash cases prove this guarantee.

Shell's device sign-out already lists active OAuth and compatibility sessions
for a proven subject and finishes exact matches for a device ID.
OAuth session rows expose client and device scope. Compatibility sessions
come from legacy Matrix login and do not identify an OAuth grant for the
static iPhone client. The existing end-device route also requires the caller's
current Matrix bearer, which may be missing during recovery. An account-wide
subtraction of one phone's custody would include other valid installations
and in-flight attempts. Reusing the exact fresh SDK device ID narrows the
search, but a list can miss an exchange still committing, and the Matrix
browser can authorize a different subject from the staged Atum account.
MAS 1.24 commits the OAuth session and tokens before returning the response.
An empty active-session list cannot distinguish no issuance from an
uncommitted spend. [Shell session controls](https://github.com/atum-platform/atum-platform/blob/9dc2a853543243a3b8fb0ff6acf00b2acc0d3035/apps/shell/src/lib/matrix-device-session.ts),
[MAS 1.24 token handler](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/handlers/src/oauth2/token.rs),
[MAS session finish](https://github.com/element-hq/matrix-authentication-service/blob/v1.24.0/crates/handlers/src/admin/v1/oauth2_sessions/finish.rs).

### Proposed Shell endpoint contract

- `POST /api/matrix/v1/auth/oauth-attempts` starts an idempotent attempt from a
  verified iPhone **account** bearer. The body carries a client-generated
  high-entropy `attemptId` and fresh SDK `deviceId`. Shell derives the subject
  and issuer from introspection and fixes the Matrix client and validated
  endpoints from server configuration. It returns an expiring provider-issued
  attempt proof bound to the subject, issuer, client, fresh device, and attempt.
  A retry with the same ID and facts returns the same binding. Changed facts
  for an existing ID return conflict.
- The phone durably records the attempt, subject, device and exact validated
  endpoints before allowing the SDK to spend the code. In a later SDK change,
  carry the attempt proof through authorization or exchange, keeping state,
  verifier and code in the SDK. MAS must check proof, client, enrolled device
  scope, actual authorized subject, and PKCE, then link the authorization grant
  and issued OAuth session to the attempt in the same transaction as issuance.
  The recovery action and the spend serialize on that attempt. A cancelled
  attempt cannot issue a grant later.
- `POST /api/matrix/v1/auth/oauth-attempts/{attemptId}/recover` requires a fresh
  account bearer for the same subject and accepts an empty body. The phone
  first resolves any ready-envelope write ambiguity and fences admission for
  that generation. Shell and MAS use the stored binding. Neither accepts
  caller-supplied session IDs, revocation URLs, or a list of devices to end.
  Use an attempt-aware MAS finish and the existing admin session resource to
  confirm the exact issued session is terminal and its token family unusable.
- Return `200` with `{schemaVersion: 1, attemptId, status}` where the terminal
  status is `cancelled_unissued` or `ended`. Replays return the same result.
  Return `401` for invalid account credentials, `404` for an attempt outside
  that account, and `409` for an attempt already confirmed in ready custody.
  Return `503` for an unresolved spend or operator error. The phone keeps
  its pending record until it receives terminal confirmation. A separate
  same-subject completion operation records a ready binding and must be
  serialized against recovery. A local fence spans Keychain readback and that
  completion request. Never log attempt proofs, tokens, code or verifier.
- Exercise an issued-but-dropped response, death before custody, a failed
  write/readback, a delayed token commit racing recovery, a different Matrix
  browser subject, and another phone using the same static client. Verify
  access and refresh fail after recovery and the other installation survives.

## Repin and verify

Repin the mobile project to the commit tagged `26.10.15-atum.3-rc1`
after the release attaches the ZIP and receipt. Refresh the checked-in Xcode
project and its `Package.resolved` from `ios/project.yml`. Implement the async
custody callback with durable write/readback, reconcile the ready envelope,
and verify recovery before enabling the pilot or removing the legacy path.
This SDK branch has no changes to the phone pin or to Shell and MAS. Local
checks cover patch application, Rust formatting, workflow lint and manifest
parsing. The Mac's available swap was below the requested threshold, so
compilation and Rust tests run in the hosted workflow.

## Hosted verification

The [AUTH-A2 Actions run](https://github.com/atum-platform/atum-matrix-rust-components-swift/actions/runs/46392797295)
passed all 16 Matrix OAuth unit tests at `808f4c28e6809d813125dee8c4d2687488c99706`.
GitHub-hosted `macos-26` built both arm64 slices with Rust 1.96.0 and Xcode
26.6, regenerated the Swift bindings, and linked the simulator package.
The automated publication step failed its whitespace check on generator output.
The repository now permits UniFFI's trailing spaces in generated Swift. The
retained bundle was verified against its receipt and reused byte for byte for
publication. Its archive SHA-256 is
`fd53dd1fed3a380fba0455b26d762deaaa058910e42b5156e4cdb7266a8df652`.
