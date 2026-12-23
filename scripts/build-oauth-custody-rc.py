#!/usr/bin/env python3
"""Build, link and package the iOS SDK with both Atum patches applied."""

import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("aarch64-apple-ios", "aarch64-apple-ios-sim")
FRAMEWORK = "MatrixSDKFFI.xcframework"


def output(*command, cwd=ROOT):
    return subprocess.check_output(command, cwd=cwd, text=True).strip()


def sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def rewrite_xtask_swift(original: str, rust: str) -> str:
    """Pin all `rustup run stable` cargo invocations in xtask/src/swift.rs."""
    replacements = (
        (
            "rustup run stable cargo build -p {ffi_crate} --features {ffi_features}",
            f"rustup run {rust} cargo build --locked -p {{ffi_crate}} --features {{ffi_features}}",
        ),
        (
            "rustup run stable cargo rustc -p {crate_name} --crate-type staticlib --target {triple} --profile {profile} --features {ffi_features}",
            f"rustup run {rust} cargo rustc --locked -p {{crate_name}} --crate-type staticlib --target {{triple}} --profile {{profile}} --features {{ffi_features}}",
        ),
    )
    updated = original
    for old, new in replacements:
        if updated.count(old) != 1:
            raise ValueError(f"Unexpected upstream xtask build invocation count for: {old}")
        updated = updated.replace(old, new)
    if "rustup run stable" in updated:
        raise ValueError("Unhandled `rustup run stable` invocation remains in xtask/src/swift.rs")
    return updated


def main(source, bundle):
    rust = os.environ["RUST_VERSION"]
    tag = os.environ["RC_TAG"]
    upstream = output("git", "rev-parse", "HEAD", cwd=source)
    manifest = json.loads((ROOT / "patches/source.json").read_text())
    if upstream != manifest["upstreamRevision"] or rust != manifest["rustToolchain"]:
        raise ValueError("Unexpected Rust source revision or toolchain")

    phone_patch = ROOT / "patches/atum-phone.patch"
    if sha256(phone_patch) != manifest["patchSHA256"]:
        raise ValueError("patches/atum-phone.patch digest does not match patches/source.json")
    if sha256(source / "LICENSE") != manifest["licenseSHA256"]:
        raise ValueError("Unexpected upstream license")

    def verify_files(key):
        for path, expected in manifest[key].items():
            if sha256(source / path) != expected:
                raise ValueError(f"{key} mismatch for {path}")

    patches = [
        phone_patch,
        ROOT / "patches/atum-oauth-custody.patch",
    ]
    verify_files("preimageSHA256")
    subprocess.run(["git", "apply", *patches], cwd=source, check=True)
    verify_files("patchedSHA256")

    # Pin the upstream xtask Swift build to the exact locked toolchain.
    xtask = source / "xtask/src/swift.rs"
    xtask.write_text(rewrite_xtask_swift(xtask.read_text(), rust))
    if bundle is None:
        return

    bundle.mkdir()
    with TemporaryDirectory(dir=bundle.parent) as temporary:
        stage = Path(temporary) / "package"
        command = [
            "cargo", f"+{rust}", "run", "--locked", "-p", "xtask", "--",
            "swift", "build-framework", "--release",
            "--ios-deployment-target", "26.0", "--components-path", stage,
        ]
        for target in TARGETS:
            command.extend(("--target", target))
        subprocess.run(command, cwd=source, check=True)
        # UniFFI also runs cargo metadata internally, outside the locked build commands.
        subprocess.run(["git", "diff", "--exit-code", "HEAD", "--", "Cargo.lock"],
                       cwd=source, check=True)

        xcframework = stage / FRAMEWORK
        slices = plistlib.loads((xcframework / "Info.plist").read_bytes())["AvailableLibraries"]
        actual = {
            (item["SupportedPlatform"], item.get("SupportedPlatformVariant"),
             tuple(item["SupportedArchitectures"]))
            for item in slices
        }
        if len(slices) != 2 or actual != {
            ("ios", None, ("arm64",)),
            ("ios", "simulator", ("arm64",)),
        }:
            raise ValueError("Unexpected iOS XCFramework slices")

        swift_sources = stage / "Sources/MatrixRustSDK"
        binding = (swift_sources / "matrix_sdk_ffi.swift").read_text()
        for marker in (
            "func loginWithOauthCallbackWithCustody(",
            "func loginWithOauthCallbackWithJournal(",
            "func recoverLostOauthExchange(",
            "struct OAuthValidatedEndpoints",
            "struct OAuthPendingExchange",
            "protocol OAuthIssuedTokenCustody",
            "protocol OAuthExchangeJournal",
            "enum OAuthExchangeRecovery",
            "func urlForCombinedOauth(",
            "func loginWithCombinedOauthCallback(",
            "protocol OAuthCombinedIdTokenVerifier",
            "case stagedForCleanup",
            "func accountDataRaw(",
            "func fetchGlobalAccountDataRaw(",
        ):
            if marker not in binding:
                raise ValueError(f"Generated Swift binding is missing {marker}")

        package = (ROOT / "Package.swift").read_text()
        remote = 'url: url, checksum: checksum'
        if remote not in package:
            raise ValueError("Unexpected remote binary target")
        (stage / "Package.swift").write_text(package.replace(remote, f'path: "{FRAMEWORK}"'))
        subprocess.run([
            "xcodebuild", "-scheme", "MatrixRustSDK",
            "-destination", "generic/platform=iOS Simulator",
            "-derivedDataPath", Path(temporary) / "derived",
            "-jobs", "2", "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES", "CODE_SIGNING_ALLOWED=NO",
            "build",
        ], cwd=stage, check=True)

        shutil.copytree(stage / "Sources", bundle / "Sources")
        archive = bundle / f"{FRAMEWORK}.zip"
        subprocess.run(["ditto", "-c", "-k", "--norsrc", "--keepParent", xcframework, archive],
                       check=True)
        subprocess.run(["unzip", "-tq", archive], check=True)
        checksum = output("swift", "package", "compute-checksum", archive)
        if checksum != sha256(archive):
            raise ValueError("Binary archive checksum mismatch")
        package, version_count = re.subn(r'^let version = "[^"]+"$', f'let version = "{tag}"',
                                         package, flags=re.MULTILINE)
        package, checksum_count = re.subn(r'^let checksum = "[0-9a-f]{64}"$',
                                          f'let checksum = "{checksum}"', package,
                                          flags=re.MULTILINE)
        if version_count != 1 or checksum_count != 1:
            raise ValueError("Unable to set the binary URL and SwiftPM checksum")
        (bundle / "Package.swift").write_text(package)

        receipt = {
            "distributionInputRevision": output("git", "rev-parse", "HEAD"),
            "upstreamRevision": upstream,
            "patchSHA256": {patch.name: sha256(patch) for patch in patches},
            "rustc": output("rustc", f"+{rust}", "--version"),
            "xcode": output("xcodebuild", "-version"),
            "targets": list(TARGETS),
            "swiftSimulatorLink": "passed",
            "zipSHA256": checksum,
            "generatedSwiftSHA256": {
                path.name: sha256(path) for path in sorted(swift_sources.glob("*.swift"))
            },
        }
        (bundle / "atum-build-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True),
         None if sys.argv[2] == "--prepare-only" else Path(sys.argv[2]).resolve())
