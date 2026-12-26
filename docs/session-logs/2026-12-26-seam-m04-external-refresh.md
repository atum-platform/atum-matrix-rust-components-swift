# SEAM-M04 S0 · external OAuth refresh

The producer stages `26.12.17-atum.2` against Matrix Rust SDK
`997dd25af8db25ae7464a55f9bef20052bfb8185`. The previous receipt pins
the unchanged phone and custody inputs. Preparation verifies the original
phone postimages first, then checks the post-custody inputs and final outputs
for all 11 paths in the third patch. A null preimage means the file must be
absent. Run `python3 scripts/build-oauth-custody-rc.py <clean-sdk> --prepare-only`
once on a fresh pinned checkout.

The SDK retains its single-flight lock, one HTTP retry and session broadcasts.
The optional external provider bypasses OAuth discovery, the cross-process
lease and native exchange during live refresh. Restore still uses the existing
hash manager and session delegate. Activation binds the user and strips the
initial refresh token without clearing pending rejection. Retirement fences
late successes and rejections. A Rust timeout releases the waiters but cannot
undo a request already sent by the external custodian.

Local verification covered sparse preparation, byte comparisons, rejection
of seven digest or receipt mismatches, workflow YAML and shell syntax, README
staging, Python compilation, Swift syntax and whitespace. No Rust build, Rust
test, iOS link or simulator execution was performed locally.

Before release, the hosted jobs must run the Rust tests and both iOS links.
The simulator test uses an in-memory client and a loopback fixture to exercise
a Swift throw, cancellation at the Rust deadline and a successful retry.
It is added only to the temporary package. The release job checks the input
revision, patch digests, generated Swift files and archive against the receipt.
Verify the published tag points to the matching generated-source commit before
adopting the package. Keep the existing package pin until then.

## Cross-family review fixes

A source review against the pinned SDK found two faults in the new Rust tests.
Neither changes SDK or binding code.

- `matrix_sdk_test::async_test` rejects any function whose name does not start
  with `test_`, so the new tests could not compile. All of them now carry the
  prefix, and the sync service selector in the workflow follows the new name.
- A logged-in client reads `m.secret_storage.default_key` from the homeserver
  during E2EE setup. The tests asserted an exact total of received requests,
  which that background read breaks. They now count `whoami` requests by path
  and assert that nothing reaches `auth_metadata` or `/oauth2/`.

The patch and its digests were regenerated from the post-custody tree. The
regeneration reproduced the previous patch byte for byte before the edits.
Sparse preparation passed again. No Rust build or test ran locally, so the
hosted jobs remain the first compile of this patch.
