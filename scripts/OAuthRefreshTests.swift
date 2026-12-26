import Foundation
import MatrixRustSDK
import XCTest

// This file is copied only into the temporary simulator test target.
private actor Refresher: OAuthTokenRefresher {
    private(set) var calls = 0
    private(set) var cancelled = false

    func refresh(userId: String, rejectedAccessToken: String) async throws -> OAuthTokenRefreshOutcome {
        guard userId == "@fixture:localhost", rejectedAccessToken == "initial" else {
            throw OAuthError.CustodyFailed
        }
        calls += 1
        await MainActor.run { XCTAssertTrue(Thread.isMainThread) }
        switch calls {
        case 1:
            throw OAuthError.CustodyFailed
        case 2:
            do {
                // The Rust deadline should drop the UniFFI future and cancel this task.
                try await Task.sleep(nanoseconds: 60_000_000_000)
            } catch is CancellationError {
                cancelled = true
                throw CancellationError()
            }
            return .sessionRejected
        default:
            return .accessToken(accessToken: "rotated")
        }
    }
}

final class OAuthRefreshTests: XCTestCase {
    @MainActor
    func testRefreshThroughGeneratedBindings() async throws {
        let url = "http://127.0.0.1:FIXTURE_PORT"
        let refresher = Refresher()
        let client = try await ClientBuilder().inMemoryStore().homeserverUrl(url: url)
            .disableAutomaticTokenRefresh()
            .setOauthTokenRefresher(refresher: refresher)
            .build()
        try await client.restoreSession(session: Session(
            accessToken: "initial", refreshToken: "initial-refresh",
            userId: "@fixture:localhost", deviceId: "FIXTURE", homeserverUrl: url,
            oauthData: #"{"client_id":"fixture"}"#, slidingSyncVersion: .none
        ))
        XCTAssertEqual(try client.session().refreshToken, "initial-refresh")
        try client.activateExternalOauthRefresh()
        XCTAssertNil(try client.session().refreshToken)

        for attempt in 1...2 {
            do {
                try await client.setAccountData(eventType: "org.atum.fixture", content: "{}")
                XCTFail("A failed refresh must not retry the authenticated request")
            } catch {
                let calls = await refresher.calls
                XCTAssertEqual(calls, attempt)
                XCTAssertEqual(try client.session().accessToken, "initial")
            }
        }
        // UniFFI schedules cancellation asynchronously when the future drops.
        for _ in 0..<200 {
            if await refresher.cancelled { break }
            try await Task.sleep(nanoseconds: 10_000_000)
        }
        let cancelled = await refresher.cancelled
        XCTAssertTrue(cancelled)
        try await client.setAccountData(eventType: "org.atum.fixture", content: "{}")
        XCTAssertEqual(try client.session().accessToken, "rotated")
        XCTAssertNil(try client.session().refreshToken)
        client.retireExternalOauthRefresh()
        client.retireExternalOauthRefresh()
        XCTAssertThrowsError(try client.activateExternalOauthRefresh())
    }
}
