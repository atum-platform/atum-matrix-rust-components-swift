#!/usr/bin/env python3
"""Build, link and package the iOS SDK with all three Atum patches applied."""

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread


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


class RefreshFixture(BaseHTTPRequestHandler):
    """Loopback Matrix responses for the generated Swift callback test."""

    def log_message(self, *args):
        pass

    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.split("?")[0] == "/_matrix/client/versions":
            self.reply(200, {"versions": ["v1.12"], "unstable_features": {}})
        else:
            self.reply(404, {"errcode": "M_UNRECOGNIZED", "error": "unsupported"})

    def do_PUT(self):
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if not self.path.split("?")[0].endswith("/account_data/org.atum.fixture"):
            self.reply(404, {"errcode": "M_UNRECOGNIZED", "error": "unsupported"})
        elif self.headers.get("Authorization") == "Bearer rotated":
            self.server.retries += 1
            self.reply(200, {})
        else:
            self.reply(401, {"errcode": "M_UNKNOWN_TOKEN", "error": "expired"})


def test_bindings(stage, derived):
    devices = json.loads(output("xcrun", "simctl", "list", "devices", "available", "-j"))
    simulator = next(
        device["udid"]
        for runtime, entries in devices["devices"].items()
        if ".iOS-26-" in runtime
        for device in entries if device["name"].startswith("iPhone")
    )
    tests = stage / "Tests/OAuthRefreshTests"
    tests.mkdir(parents=True)
    manifest = stage / "Package.swift"
    local = manifest.read_text()
    target = '.target(name: "MatrixRustSDK", dependencies: [.target(name: "MatrixSDKFFI")])'
    if local.count(target) != 1:
        raise ValueError("Unexpected local Swift package layout")
    manifest.write_text(local.replace(
        target, target + ',\n        .testTarget(name: "OAuthRefreshTests", dependencies: ["MatrixRustSDK"])'
    ))
    with ThreadingHTTPServer(("127.0.0.1", 0), RefreshFixture) as server:
        server.retries = 0
        fixture = (ROOT / "scripts/OAuthRefreshTests.swift").read_text()
        (tests / "OAuthRefreshTests.swift").write_text(
            fixture.replace("FIXTURE_PORT", str(server.server_port))
        )
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            subprocess.run([
                "xcodebuild", "-scheme", "MatrixRustSDK",
                "-destination", f"platform=iOS Simulator,id={simulator}",
                "-derivedDataPath", derived, "-jobs", "2", "-parallel-testing-enabled", "NO",
                "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES", "test",
            ], cwd=stage, check=True, timeout=900)
        finally:
            server.shutdown()
            thread.join()
        if server.retries != 1:
            raise ValueError("Generated Swift callback did not complete exactly one retry")


def main(source, bundle):
    manifest = json.loads((ROOT / "patches/source.json").read_text())
    rust = os.environ.get("RUST_VERSION", manifest["rustToolchain"])
    tag = os.environ.get("RC_TAG", manifest["releaseTag"])
    upstream = output("git", "rev-parse", "HEAD", cwd=source)
    if upstream != manifest["upstreamRevision"] or rust != manifest["rustToolchain"]:
        raise ValueError("Unexpected Rust source revision or toolchain")
    if tag != manifest["releaseTag"]:
        raise ValueError("Unexpected release tag")
    if sha256(source / "LICENSE") != manifest["licenseSHA256"]:
        raise ValueError("Unexpected upstream license")

    patches = [
        ROOT / "patches/atum-phone.patch",
        ROOT / "patches/atum-oauth-custody.patch",
        ROOT / "patches/atum-oauth-external-refresh.patch",
    ]
    pinned = json.loads((ROOT / "patches/atum-oauth-custody-build-receipt.json").read_text())
    if pinned["upstreamRevision"] != upstream:
        raise ValueError("Receipt does not match the pinned SDK")
    expected = [manifest["patchSHA256"], manifest["custodyPatchSHA256"],
                manifest["externalRefreshPatchSHA256"]]
    for patch, digest in zip(patches, expected, strict=True):
        if sha256(patch) != digest:
            raise ValueError(f"Digest mismatch for {patch.name}")
    for patch in patches[:2]:
        if sha256(patch) != pinned["patchSHA256"][patch.name]:
            raise ValueError(f"Receipt mismatch for {patch.name}")

    def verify_files(key):
        for path, expected in manifest[key].items():
            file = source / path
            if expected is None:
                if file.exists() or file.is_symlink():
                    raise ValueError(f"{key} expected absent file {path}")
            elif sha256(file) != expected:
                raise ValueError(f"{key} mismatch for {path}")

    def apply(*files):
        subprocess.run(["git", "apply", "--check", *files], cwd=source, check=True)
        subprocess.run(["git", "apply", *files], cwd=source, check=True)

    verify_files("preimageSHA256")
    apply(*patches[:2])
    verify_files("patchedSHA256")
    verify_files("postCustodySHA256")
    apply(patches[2])
    verify_files("postRefreshSHA256")
    print(f"Verified and applied all three Atum patches for {tag}")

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
            "protocol OAuthTokenRefresher",
            "enum OAuthTokenRefreshOutcome",
            "func refresh(userId: String, rejectedAccessToken: String)",
            "func setOauthTokenRefresher(",
            "func activateExternalOauthRefresh(",
            "func retireExternalOauthRefresh(",
            "case sessionRejected",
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
        derived = Path(temporary) / "derived"
        for platform in ("iOS Simulator", "iOS"):
            subprocess.run([
                "xcodebuild", "-scheme", "MatrixRustSDK",
                "-destination", f"generic/platform={platform}",
                "-derivedDataPath", derived,
                "-jobs", "2", "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES", "CODE_SIGNING_ALLOWED=NO",
                "build",
            ], cwd=stage, check=True)
        test_bindings(stage, derived)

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
            "swiftDeviceLink": "passed",
            "swiftExternalRefreshTest": "passed",
            "zipSHA256": checksum,
            "generatedSwiftSHA256": {
                path.name: sha256(path) for path in sorted(swift_sources.glob("*.swift"))
            },
        }
        (bundle / "atum-build-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True),
         None if sys.argv[2] == "--prepare-only" else Path(sys.argv[2]).resolve())
