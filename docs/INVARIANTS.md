# Accounting and settlement invariants

This reference describes the economic and state-transition checks implemented by
`PoSettlement`. Amounts are positive integer token base units; no decimal or
currency conversion is applied. The production checks are in
[`contracts/po-settlement/src/lib.rs`](../contracts/po-settlement/src/lib.rs),
and the independent test oracles and scenarios are in
[`contracts/po-settlement/src/test.rs`](../contracts/po-settlement/src/test.rs).

## Value conservation

- **A funded PO holds its exact computed total.** `create_po` derives
  `total_value` as the checked sum of `ordered_quantity * unit_price`.
  `fund_po` transfers exactly that amount and only then records
  `funded_value = total_value` and `PoStatus::Funded`.
- **Paid value equals accepted-line value.** Before settlement,
  `accept_receipt_and_settle` computes the receipt's value from its quantity
  deltas and stored unit prices, then recomputes the sum of all accepted line
  quantities times their unit prices. It refuses to write settlement state
  unless that accepted value equals the new `paid_value`.
- **A funded PO cannot account for more than it received.** Settlement bounds
  new `paid_value` by both `funded_value` and `total_value`. `cancel_po` checks
  that `paid_value + refunded_value` does not exceed funding and refunds only
  the remaining amount. Equivalently, while a funded PO is open,
  `paid_value + refunded_value <= funded_value`.
- **Funded terminal states conserve the whole amount.** A `Closed` PO has every
  line fully accepted, `paid_value == total_value == funded_value`, and zero
  refunded value. A funded `Cancelled` PO records the remaining refund so
  `paid_value + refunded_value == funded_value`. Cancelling an accepted but
  unfunded PO is a separate case: its three accounting values remain zero.

Enforcement: `create_po`, `fund_po`, `accept_receipt_and_settle`,
`calculate_accepted_value`, `all_lines_fulfilled`, and `cancel_po`.

Verification: `assert_po_conservation` checks paid value against independently
summed accepted lines and checks the funded/paid/refunded/remaining identity;
`independently_calculate_accepted_value` and
`independently_calculate_receipt_value` avoid production calculation helpers.
`flagship_partial_and_final_receipts_settle_quantity_derived_values`,
`three_sequential_partial_receipts_reach_closed_state`,
`partial_settlement_mutual_cancel_refunds_only_remaining_value_and_pending_receipts_are_inert`,
and `cancellation_state_and_conservation_are_isolated_per_po_with_shared_token`
cover partial and final settlement, closeout, cancellation, and conservation.

## Quantity bounds and receipt semantics

- **A PO has between one and eight lines.** `create_po` rejects empty line
  lists and lists larger than `MAX_LINES` (8); each line's ordered quantity
  must be at least one.
- **Accepted quantity never exceeds ordered quantity.** `submit_receipt`
  checks each positive delta against current remaining quantity. Settlement
  rechecks against live state and checks the cumulative accepted quantity
  before writing it, because another receipt may have settled since submission.
- **Submitted receipts do not reserve quantity.** Submission stores the
  supplier's assertion, but it does not change `accepted_quantity`. Multiple
  submitted receipts may therefore be individually valid against the same
  remaining quantity. Settlement is authoritative; a stale receipt fails
  without partial line updates or payment.

Enforcement: `create_po`, `submit_receipt`, `accept_receipt_and_settle`,
`calculate_receipt_value`, and `get_remaining_line_quantity`.

Verification: `line_count_limit_is_enforced_at_and_above_boundary`,
`submitted_receipts_do_not_reserve_quantities_and_preflight_is_current_state_only`,
`stale_receipt_is_revalidated_against_current_accepted_quantity`,
`stale_multi_line_receipt_fails_without_partial_line_settlement`, and
`exact_remaining_quantity_settles_and_further_positive_delta_is_rejected`.

## Identifier uniqueness

PO IDs and receipt IDs are single-use while their persistent records are
available to the contract. `create_po` rejects an existing `Header(po_id)`;
`submit_receipt` rejects an existing `Receipt(po_id, receipt_id)`. Rejecting a
receipt changes its status but does not delete its record or free its ID.
Receipt IDs are scoped to a PO, so a matching receipt ID may be used for a
different PO. The storage layer has a bounded TTL policy; sufficiently inactive
records may be archived and require normal ledger restoration before use. This
reference therefore does not promise that records remain continuously live
forever.

Enforcement: `create_po`, `submit_receipt`, and `reject_receipt`; identifiers
are represented by the PO-scoped `DataKey::Header`, `DataKey::Receipt`, and
`DataKey::ReceiptLine` keys.

Verification: `duplicate_po_id_does_not_overwrite_header_or_lines`,
`duplicate_receipt_id_preserves_original_receipt`,
`rejected_receipt_id_remains_consumed`, and `receipt_ids_are_scoped_per_po`.

## Per-PO accounting isolation

`funded_value`, `paid_value`, and `refunded_value` live on each PO header, and
line/receipt records are keyed with their owning PO ID. Funding or settling one
PO does not update another PO's accounting or accepted quantities. The SAC
balance itself belongs to the contract and is shared, not held in physically
separate token subaccounts; an unrelated balance can affect the aggregate token
balance but cannot increase any PO's recorded paid value.

Enforcement: `DataKey` scoping, `fund_po`, `accept_receipt_and_settle`,
`calculate_accepted_value`, and `cancel_po`.

Verification: `multiple_pos_keep_funding_accounting_independent`,
`settlement_keeps_shared_token_po_accounting_isolated`,
`unrelated_preexisting_balance_does_not_change_per_po_paid_accounting`, and
`cancellation_state_and_conservation_are_isolated_per_po_with_shared_token`.

## Invocation atomicity and TTL renewal

Lifecycle methods renew the contract and relevant PO/receipt TTLs as they
access or mutate state. Settlement updates accepted quantities, PO and receipt
state, and TTLs before the outgoing SAC transfer; cancellation similarly writes
the cancellation/refund state before its outgoing refund transfer. These
operations rely on Soroban invocation atomicity: if the token call fails, the
invocation's contract writes and TTL bumps roll back along with token effects.
Funding instead records funded state only after its incoming transfer succeeds.

Enforcement: `extend_contract_ttl`, `extend_po_ttl`, `extend_receipt_ttl`,
`fund_po`, `accept_receipt_and_settle`, and `cancel_po`.

Verification: `failed_sac_outgoing_authorization_rolls_back_product_settlement`
and `failed_final_supplier_transfer_rolls_back_closeout_and_all_settlement_writes`
assert unchanged PO/receipt/line state, balances, and relevant TTL values after
failed settlement transfers. `failed_refund_transfer_rolls_back_mutual_cancellation`
checks refund rollback; `insufficient_buyer_balance_cannot_leave_false_funded_state`
checks failed funding does not create false funded accounting.

## Keeping the reference current

When changing contract accounting or lifecycle code, update this reference and
the corresponding assertions in `contracts/po-settlement/src/test.rs`. See
[`docs/MATH-SAFETY.md`](MATH-SAFETY.md),
[`docs/CANCELLATION.md`](CANCELLATION.md),
[`docs/STORAGE-TTL.md`](STORAGE-TTL.md), and
[`docs/DATA-MODEL.md`](DATA-MODEL.md) for the detailed arithmetic, cancellation,
TTL, and storage specifications.
