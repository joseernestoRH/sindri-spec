# Feature Specification: daily limit

**Feature**: 001-daily-limit
**Created**: 2026-12-21
**Status**: READY
**Input**: Limit how much an account can transfer per day

## Scope

**In scope**: counting transfers of one day per account and rejecting those over the limit.

**Out of scope**: storage, several currencies, a different limit per customer.

## User Scenarios & Testing

### User Story 1 - Stop transfers over the limit (Priority: P1)

As the bank, I want to stop transfers over the daily limit to reduce the loss in case of fraud.

**Why this priority**: it is the whole purpose of the feature.

**Independent test**: reserve amounts until the limit is reached.

**Acceptance scenarios**:

1. **Given** a limit of 1000 and 600 used, **When** 400 is reserved, **Then** it is accepted
2. **Given** a limit of 1000 and 600 used, **When** 401 is reserved, **Then** it is rejected and the total stays at 600

### Edge Cases

- Amounts of zero or less, very large amounts, and simultaneous transfers of one account.

## Requirements

### Functional Requirements

- **FR-001**: The system MUST reject a transfer that takes the daily total of the account over the limit
- **FR-002**: The system MUST reject amounts of zero or less
- **FR-003**: The system MUST NOT count rejected transfers in the total

### Non-Functional Requirements

- **NFR-001**: The limit MUST hold with 200 simultaneous transfers of the same account

## Testing Strategy

Unit tests. The rule is pure logic and has no external dependencies.

## Success Criteria

- **SC-001**: No account transfers more than its limit in a day

## Assumptions

- The caller creates a new tracker each day.
