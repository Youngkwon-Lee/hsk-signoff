// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/**
 * @title SessionLedger
 * @notice On-chain proof layer for SignOff: session-scoped settlement between a
 *         clinic (payer agent) and an expert (payee agent) on HSK Chain.
 *
 * Design rules this contract enforces:
 *  - Session evidence can only be attested by the committed payee.
 *  - A settlement can only be recorded by the committed payer.
 *  - One settlement per session, ever.
 *  - Amount can never exceed the committed per-session rate.
 *  - Settlement requires attested evidence inside the commitment window.
 *  - No patient data on chain: only a keccak256 evidence hash and ids.
 */
contract SessionLedger {
    uint8 private constant SESSION_NONE = 0;
    uint8 private constant SESSION_ATTESTED = 1;
    uint8 private constant SESSION_SETTLED = 2;

    struct Terms {
        address payer;
        address payee;
        uint128 rateRaw;      // max raw token units per session (e.g. 6-dec USDC)
        uint64 validFrom;
        uint64 validUntil;
        bytes32 currency;     // keccak256 of token symbol, e.g. "USDC"
        bool active;
    }

    struct Session {
        bytes32 termsId;
        bytes32 evidenceHash;
        uint64 attestedAt;
        uint8 status;
        uint256 amountRaw;
        bytes32 paymentRequestId;
        bytes32 paymentTxHash;
        uint64 settledAt;
    }

    mapping(bytes32 => Terms) private _terms;
    mapping(bytes32 => Session) private _sessions;
    mapping(address => bool) public isPayer;
    mapping(address => bool) public isPayee;

    event TermsOpened(
        bytes32 indexed termsId,
        address indexed payer,
        address indexed payee,
        uint128 rateRaw,
        uint64 validFrom,
        uint64 validUntil,
        bytes32 currency
    );
    event TermsClosed(bytes32 indexed termsId);
    event SessionAttested(
        bytes32 indexed sessionId,
        bytes32 indexed termsId,
        address indexed payee,
        bytes32 evidenceHash,
        uint64 attestedAt
    );
    event SettlementRecorded(
        bytes32 indexed sessionId,
        bytes32 indexed paymentRequestId,
        address indexed payer,
        uint256 amountRaw,
        bytes32 paymentTxHash,
        uint64 settledAt
    );

    error NotPayer();
    error NotPayee();
    error TermsExists();
    error TermsUnknown();
    error TermsInactive();
    error OutsideWindow();
    error ZeroEvidence();
    error ZeroRate();
    error UnknownSession();
    error NotAttested();
    error AlreadySettled();
    error AmountAboveRate();
    error EvidenceAlreadyUsed();

    modifier onlyPayer(bytes32 termsId) {
        if (_terms[termsId].payer != msg.sender) revert NotPayer();
        _;
    }

    modifier onlyPayee(bytes32 termsId) {
        if (_terms[termsId].payee != msg.sender) revert NotPayee();
        _;
    }

    /// @notice Payer agent commits a settlement budget for one expert.
    function openTerms(
        bytes32 termsId,
        address payee,
        uint128 rateRaw,
        uint64 validFrom,
        uint64 validUntil,
        bytes32 currency
    ) external {
        if (_terms[termsId].payer != address(0)) revert TermsExists();
        if (payee == address(0) || rateRaw == 0) revert ZeroRate();
        if (validUntil <= validFrom) revert OutsideWindow();

        _terms[termsId] = Terms({
            payer: msg.sender,
            payee: payee,
            rateRaw: rateRaw,
            validFrom: validFrom,
            validUntil: validUntil,
            currency: currency,
            active: true
        });
        isPayer[msg.sender] = true;
        isPayee[payee] = true;

        emit TermsOpened(termsId, msg.sender, payee, rateRaw, validFrom, validUntil, currency);
    }

    /// @notice Payer agent can stop new attestations at any time.
    function closeTerms(bytes32 termsId) external onlyPayer(termsId) {
        _terms[termsId].active = false;
        emit TermsClosed(termsId);
    }

    /// @notice Payee agent attests that a session happened, with evidence hash only.
    function attestSession(bytes32 sessionId, bytes32 termsId, bytes32 evidenceHash) external {
        Terms storage t = _terms[termsId];
        if (t.payer == address(0)) revert TermsUnknown();
        if (t.payee != msg.sender) revert NotPayee();
        if (!t.active) revert TermsInactive();
        if (block.timestamp < t.validFrom || block.timestamp > t.validUntil) revert OutsideWindow();
        if (evidenceHash == bytes32(0)) revert ZeroEvidence();

        Session storage s = _sessions[sessionId];
        if (s.status != SESSION_NONE) revert AlreadySettled();

        _sessions[sessionId] = Session({
            termsId: termsId,
            evidenceHash: evidenceHash,
            attestedAt: uint64(block.timestamp),
            status: SESSION_ATTESTED,
            amountRaw: 0,
            paymentRequestId: bytes32(0),
            paymentTxHash: bytes32(0),
            settledAt: 0
        });

        emit SessionAttested(sessionId, termsId, msg.sender, evidenceHash, uint64(block.timestamp));
    }

    /// @notice Payer agent records the HSP settlement that closed an attested session.
    function recordSettlement(
        bytes32 sessionId,
        bytes32 paymentRequestId,
        uint256 amountRaw,
        bytes32 paymentTxHash
    ) external {
        Session storage s = _sessions[sessionId];
        if (s.status == SESSION_NONE) revert UnknownSession();
        if (s.status == SESSION_SETTLED) revert AlreadySettled();
        if (s.status != SESSION_ATTESTED) revert NotAttested();

        Terms storage t = _terms[s.termsId];
        if (t.payer != msg.sender) revert NotPayer();
        if (amountRaw == 0 || amountRaw > t.rateRaw) revert AmountAboveRate();

        s.status = SESSION_SETTLED;
        s.amountRaw = amountRaw;
        s.paymentRequestId = paymentRequestId;
        s.paymentTxHash = paymentTxHash;
        s.settledAt = uint64(block.timestamp);

        emit SettlementRecorded(sessionId, paymentRequestId, msg.sender, amountRaw, paymentTxHash, uint64(block.timestamp));
    }

    // ---- views ----

    function getTerms(bytes32 termsId) external view returns (Terms memory) {
        return _terms[termsId];
    }

    function getSession(bytes32 sessionId) external view returns (Session memory) {
        return _sessions[sessionId];
    }

    function isSettled(bytes32 sessionId) external view returns (bool) {
        return _sessions[sessionId].status == SESSION_SETTLED;
    }

    /// @notice Deterministic evidence digest for a session record (off-chain inputs, on-chain hash).
    function evidenceDigest(
        bytes32 sessionId,
        address expert,
        uint64 performedAt,
        bytes32 recordHash
    ) external pure returns (bytes32) {
        return keccak256(abi.encode(sessionId, expert, performedAt, recordHash));
    }
}
