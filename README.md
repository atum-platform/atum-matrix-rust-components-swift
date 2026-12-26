# atum-matrix-rust-components-swift

Swift Package distribution of Atum's patched build of
[matrix-rust-sdk](https://github.com/matrix-org/matrix-rust-sdk), used by the Atum
iOS app. It mirrors the layout of
[element-hq/matrix-rust-components-swift](https://github.com/element-hq/matrix-rust-components-swift)
release `26.12.17`, with Atum's patches on top (see [NOTICE](NOTICE),
[`patches/atum-phone.patch`](patches/atum-phone.patch), and
[`patches/atum-oauth-custody.patch`](patches/atum-oauth-custody.patch)).

This is not a general-purpose fork. It is published so that Swift Package Manager can
resolve Atum's app dependency without private credentials. For your own projects,
use the upstream package.

## Versions

| Tag | Upstream release | Rust SDK revision | Platforms | XCFramework SHA-256 |
| --- | --- | --- | --- | --- |
| `26.10.15-atum.1` | `26.10.15` | `97a1589b70bd122c1d66e0d68ea008d8554076a5` | iOS 26 arm64 device + arm64 simulator | `aa109efa75a20d8cbb6097d83342680dd969e7d9b78050ab567077b0f25c8c84` |
| `26.10.15-atum.2` | `26.10.15` | `97a1589b70bd122c1d66e0d68ea008d8554076a5` | iOS 26 arm64 device + arm64 simulator | `0367555a1b7a1f0e775037ba1db2b9d93320255eb4919bcf781b32d3a9ada9c2` |
| `26.10.15-atum.3-rc1` | `26.10.15` | `97a1589b70bd122c1d66e0d68ea008d8554076a5` | iOS 26 arm64 device + arm64 simulator | `fd53dd1fed3a380fba0455b26d762deaaa058910e42b5156e4cdb7266a8df652` |
| `26.10.15-atum.3-rc2` | `26.10.15` | `97a1589b70bd122c1d66e0d68ea008d8554076a5` | iOS 26 arm64 device + arm64 simulator | `c5a49dd643423151cef826218fbbd0abbe255230c019e41b0d5d6973d7515c52` |
| `26.10.15-atum.3-rc3` | `26.10.15` | `97a1589b70bd122c1d66e0d68ea008d8554076a5` | iOS 26 arm64 device + arm64 simulator | `2692fb1249f1ddd7ccd49d2fe7d8dc8cd6deb39e4d88b3e4c762043cf1954e6f` |
| `26.12.17-atum.1` | `26.12.17` | `997dd25af8db25ae7464a55f9bef20052bfb8185` | iOS 26 arm64 device + arm64 simulator | `4bef13e8a23978146b1126d92a1987bb082b4376034ecb179004831393f66519` |
| `26.12.17-atum.2` | `26.12.17` | `997dd25af8db25ae7464a55f9bef20052bfb8185` | iOS 26 arm64 device + arm64 simulator | `3523cfc0555de6b4dc95703937a3aa9221d3280df23ce75dcc9a7ee5e8cbeeeb` |

Releases are immutable: a fix ships as a new tag (`-atum.2`, …), never as a
replaced asset.

## External OAuth refresh

Version `26.12.17-atum.2` adds [external refresh](patches/atum-oauth-external-refresh.patch)
after phone and OAuth custody. Configure `setOauthTokenRefresher(refresher:)`
before building the app client. Verify the login pair, then call
`activateExternalOauthRefresh()` to remove the SDK refresh token. Call
`retireExternalOauthRefresh()` before teardown. Both operations are synchronous.
The callback must keep only a weak reference to its owner and must never call
authenticated SDK APIs. Only a confirmed session rejection ends the session.
A throw, cancellation or 30-second timeout is transient. Keep the extension
without a provider and with automatic refresh disabled.

## Verify

```sh
curl -LO https://github.com/atum-platform/atum-matrix-rust-components-swift/releases/download/26.10.15-atum.2/MatrixSDKFFI.xcframework.zip
swift package compute-checksum MatrixSDKFFI.xcframework.zip   # must equal the checksum in Package.swift
```

[`patches/atum-build-receipt.json`](patches/atum-build-receipt.json) is the CI build
receipt: toolchain (Rust 1.96.0, Xcode 27.0 27A266a), the per-file SHA-256 of every
header, static library and generated Swift file, and the patched-source digests.
[`patches/source.json`](patches/source.json) pins the upstream revisions and the
before/after digest of each patched file.

The AUTH-A2 candidate layers [`patches/atum-oauth-custody.patch`](patches/atum-oauth-custody.patch)
on the existing phone patch. The [RC workflow](.github/workflows/oauth-custody-rc.yml)
runs the OAuth unit tests, builds both iOS slices, links the generated Swift,
and publishes the matched package revision and binary. The RC includes a
separate build receipt. See the [session log](docs/session-logs/2026-11-30-auth-a2-oauth-custody.md)
for the API and the lost-response recovery contract.

## License

Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE).

## RC3 combined sign-in

The combined authorization entry point sends a fresh nonce with state and S256
PKCE. Its callback stages the token pair for cleanup and requires the app to
verify the ID token against the saved nonce before the SDK installs a session.
The verifier receives the exact code and access token for checking their signed
hashes. The app must bind the verified subject to the account being admitted.

Combined recovery returns staged tokens for cleanup. Consumers must persist
the cleanup-only journal field and handle the new recovery outcome. Existing
installs can continue to use the paired RC2 binary and bindings.

The focused Rust OAuth suite passed 26 tests. The pull request builds both
Apple slices, generates Swift and checks the simulator link. The custody
integration branch publishes a matched prerelease after its checks pass.

## RC3 hosted verification

Matrix OAuth unit tests and the iOS arm64 simulator link passed in [Actions](https://github.com/atum-platform/atum-matrix-rust-components-swift/actions/runs/47089027899). The archive contains arm64 device and arm64 simulator libraries. Archive SHA-256 is 2692fb1249f1ddd7ccd49d2fe7d8dc8cd6deb39e4d88b3e4c762043cf1954e6f.

## 26.12.17-atum.1 hosted verification

Matrix Rust unit and integration tests and the iOS arm64 simulator link passed in [Actions](https://github.com/atum-platform/atum-matrix-rust-components-swift/actions/runs/51256102983). The archive contains arm64 device and arm64 simulator libraries. Archive SHA-256 is 4bef13e8a23978146b1126d92a1987bb082b4376034ecb179004831393f66519.

## 26.12.17-atum.2 hosted verification

Matrix Rust unit and integration tests, the generated Swift refresh test, and arm64 simulator and device links passed in [Actions](https://github.com/atum-platform/atum-matrix-rust-components-swift/actions/runs/51915006934). The archive contains arm64 device and arm64 simulator libraries. Archive SHA-256 is 3523cfc0555de6b4dc95703937a3aa9221d3280df23ce75dcc9a7ee5e8cbeeeb.
