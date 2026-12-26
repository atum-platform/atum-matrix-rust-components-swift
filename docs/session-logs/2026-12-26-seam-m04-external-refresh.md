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
